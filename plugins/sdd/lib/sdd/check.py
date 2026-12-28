"""Runs the project's checks, remembers what passed, and knows which failures were there before us."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter

from .config import command
from .core import RULE, SddError, Repo, dump_json, git, load_json, matcher, now, only_one, read, say
from .tree import fingerprint, tree_of

BASELINE = ".sdd/baseline.json"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

# One failing test or compile error per match; group 1 identifies it.
FAILURES = [re.compile(p, re.M) for p in (
    r"^(?:FAILED|ERROR)\s+([\w./\\-]+(?:::[^\s]+)?)",                      # pytest
    r"^(?:FAIL|ERROR): (\w+ \([\w.]+\))",                                  # unittest
    r"^\s*(?:Failed|X)\s+(\S.*?)\s+\[[^\[\]\n]*\d+ ?m?s\]\s*$",            # dotnet test
    r"^\s*failed (\S.*?) \((?:\d+m )?(?:\d+s ?)?[\d.,]*(?:ms|s)?\)\s*$",    # dotnet test, terminal logger
    r"^\s*●\s+(.+? › .+?)\s*$",                                            # jest
    r"^\s*(?:FAIL|×|✗)\s+(\S+\.\w+ > .+?)(?:\s+\d+m?s)?\s*$",              # vitest
    r"^\s*✖\s+(?!failing tests)(.+?)\s+\([\d.]+m?s\)\s*$",                 # node:test
    r"^not ok \d+ -? ?(.+?)\s*$",                                          # TAP
    r"^\s+\d+\)\s+(\S.+?):?\s*$",                                          # mocha
    r"^\s*--- FAIL: (\S+)",                                                # go
    r"^(.+? > .+?) FAILED\s*$",                                            # gradle
    r"^\[ERROR\]\s+([\w.$]+\.[\w$]+(?::\d+)?)\b",                          # maven
    r"^\d+\) ([\w\\]+::\w+)",                                              # phpunit
    r"^rspec (\./\S+)",                                                    # rspec
    r"^test (\S+) \.\.\. FAILED",                                          # cargo
    r"^(\S.*?\(\d+,\d+\): error \w+\d+)",                                  # tsc, csc, msbuild
    r"^(\S+?:\d+:\d+: error\b[^\n]{0,80})",                                # clang, eslint --format unix
)]
TOTALS = [re.compile(p, re.M) for p in (
    r"Failed:\s+(\d+)", r"^Tests:\s+(\d+) failed", r"\b(\d+) failed\b", r"^\s*Tests\s+(\d+) failed", r"^(?:#|ℹ) fail (\d+)",
    r"^\s+(\d+) failing\b", r"FAILED \((?:failures=(\d+))", r"Failures:\s*(\d+)", r"(\d+) failures?\b", r"\bfailed: (\d+),",
)]
PER_PROJECT = re.compile(r"^\s*(?:Passed|Failed)!\s+- Failed:\s+(\d+)", re.M)   # one line per test project, so these add up


def failures(output):
    """(ids of what failed, highest total the tool itself reported)"""
    text = ANSI.sub("", output).replace("\r\n", "\n")
    found = Counter()
    for rx in FAILURES:
        for m in rx.finditer(text):
            found[re.sub(r"\s+", " ", re.sub(r"\(\d+,\d+\)|:\d+:\d+", "", m.group(1))).strip()] += 1
    total = max([int(g) for rx in TOTALS for m in rx.finditer(text) for g in m.groups() if g] + [sum(int(m.group(1)) for m in PER_PROJECT.finditer(text))])
    ids, printed = set(found), sum(found.values())
    if total > len(ids) and printed % total == 0 and all(n % (printed // total) == 0 for n in found.values()):
        # Cases of one data-driven test can share a name; tell them apart by counting. Some tools print each failure twice.
        ids = {name if k == 0 else f"{name} (#{k + 1})" for name, n in found.items() for k in range(n * total // printed)}
    return ids, total


SUSPECT = re.compile(r"(?i)\b(?:error|fatal|panic|exception|undefined|unresolved|cannot find|not found|build failed|segmentation fault|traceback|fail)\b")


def suspects(output):
    """Lines that look like trouble, with numbers and paths blanked. Against a red baseline, a new one means the
    run broke in a way the failure list can't show (a compile error, a crashed runner), so it counts as red."""
    out = set()
    for line in ANSI.sub("", output).replace("\r", "\n").split("\n"):
        if SUSPECT.search(line):
            line = re.sub(r"(?:[A-Za-z]:)?[\w.@~+-]*(?:[\\/][\w.@~+-]+)+", lambda m: re.split(r"[\\/]", m.group(0))[-1], line)
            out.add(re.sub(r"\s+", " ", re.sub(r"0x[0-9a-fA-F]+|\d+", "#", line)).strip()[:200])
    return out


def execute(cmd, cwd, log, timeout):
    """Run a shell command with its output in a file. Returns the exit code, or None on timeout.
    Whatever the command left running (build servers, watchers) is ended with it."""
    env = dict(os.environ, CI="true", NO_COLOR="1", FORCE_COLOR="0", DOTNET_CLI_TELEMETRY_OPTOUT="1")
    if os.name == "nt":
        env.update(MSBUILDDISABLENODEREUSE="1", UseSharedCompilation="false")   # no process groups to end them by
    with open(log, "wb") as fh:
        kw = {} if os.name == "nt" else {"start_new_session": True}
        proc = subprocess.Popen(cmd, cwd=str(cwd), shell=True, env=env, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT, **kw)
        try:
            code = proc.wait(timeout)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            return None
        except BaseException:
            kill_tree(proc)
            raise
        if os.name != "nt":
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
        return code


def kill_tree(proc):
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(5)
        except (ProcessLookupError, PermissionError):
            pass
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def tail(path, lines=60):
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = ANSI.sub("", fh.read())
    rows = [r for r in text.replace("\r", "\n").split("\n") if r.strip()]
    return "\n".join(rows[-lines:]), text


# ------------------------------------------------------------------ dependencies of a fresh worktree

MANIFESTS = matcher(["**/package.json", "**/package-lock.json", "**/yarn.lock", "**/pnpm-lock.yaml", "**/requirements*.txt", "**/pyproject.toml",
                     "**/poetry.lock", "**/uv.lock", "**/Pipfile.lock", "**/composer.lock", "**/Gemfile.lock", "**/go.sum", "**/pom.xml",
                     "**/build.gradle*", "**/packages.lock.json", "**/Cargo.lock"])


def prepare(repo, top=None, force=False):
    """Install dependencies when this worktree has none yet or a manifest changed. Returns a note or ''."""
    cmd = command(repo.cfg, "setup")
    top = top or repo.top
    modules = os.path.isfile(os.path.join(str(top), ".gitmodules"))
    if not (cmd or modules) or not (force or os.path.realpath(str(top)) != str(repo.main)):
        return ""  # the main checkout belongs to the developer; never reinstall there unasked
    gitdir = git(["rev-parse", "--absolute-git-dir"], top)
    h = hashlib.sha256(cmd.encode())
    for p in sorted(x for x in git(["ls-files", "-z"], top).split("\0") if x and MANIFESTS(x)):
        try:
            with open(os.path.join(str(top), p), "rb") as fh:
                h.update(p.encode() + b"\0" + hashlib.sha256(fh.read()).digest())
        except OSError:
            continue
    stamp = os.path.join(gitdir, "sdd-prepared")
    if not force and read(stamp, default="") == h.hexdigest():
        return ""
    log = os.path.join(gitdir, "sdd-setup.log")
    if modules:                    # a new worktree starts with empty submodule folders
        git(["submodule", "update", "--init", "--recursive", "--quiet"], top, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    rc = 0 if not cmd else execute(cmd, top, log, repo.cfg["commands"]["timeout_min"] * 60)
    if rc != 0:
        raise SddError(f"installing dependencies failed ({cmd}):\n{tail(log, 40)[0]}", RULE)
    with open(stamp, "w") as fh:
        fh.write(h.hexdigest())
    return "submodules checked out" if not cmd else f"dependencies installed ({cmd})"


# ------------------------------------------------------------------ the check

def stamp_path(repo, print_):
    return repo.state / "green" / f"{print_}.json"


def is_green(repo, ref=None):
    """The stamp of a state whose check passed, or None."""
    p = stamp_path(repo, fingerprint(repo, ref))
    return load_json(p) if p.is_file() else None


def baseline(top):
    data = load_json(os.path.join(str(top), BASELINE), default={"failures": []})
    return set(data.get("failures", [])), set(data.get("noise", []))


def check(repo, ref=None, force=False):
    """Run the full check on the working tree, or on a commit in a temporary worktree. Returns the stamp, raises when red."""
    cmd = command(repo.cfg, "check")
    if not cmd:
        raise SddError("commands.check is empty in .sdd/config.json", hint="set it: sdd config set 'commands.check=\"npm test\"'")
    fp = fingerprint(repo, ref)
    stamp = stamp_path(repo, fp)
    if stamp.is_file() and not force:
        say(f"check skipped: this exact code already passed on {load_json(stamp)['at']}")
        return load_json(stamp)
    top, temp, before = repo.top, None, tree_of(repo, ref)
    if ref is not None and fingerprint(repo) != fp:
        temp = tempfile.mkdtemp(prefix="sdd-check-")
        git(["worktree", "add", "--quiet", "--detach", temp, ref], repo.top)
        top = temp
    try:
        note = prepare(repo, top)
        if note:
            say(note)
        log = str(repo.gitdir / "sdd-check.log")
        t0 = time.time()
        rc = execute(cmd, top, log, repo.cfg["commands"]["timeout_min"] * 60)
        took = time.time() - t0
        short, full = tail(log)
        if rc is None:
            raise SddError(f"check timed out after {repo.cfg['commands']['timeout_min']} min\n{short}", RULE)
        known = []
        if rc == 0:
            ids, total = failures(full)
            if ids and total:
                raise SddError(f"check RED: the command ended with success, but {total} test(s) failed: {', '.join(sorted(ids)[:6])}", RULE,
                               "something in commands.check hides the failure (a pipe, `|| true`, `;`); see sdd config check")
        if rc != 0:
            ids, total = failures(full)
            before, noise = baseline(top)
            new = sorted(ids - before)
            if before and ids and not new:
                new = sorted(suspects(full) - noise)
            if not ids or new or total > len(ids):
                lines = [f"check RED (exit {rc}, {took:.0f}s): {cmd}"]
                if before and ids & before:
                    lines.append(f"{len(ids & before)} known failure(s) were there before this work; new ones:")
                lines += [f"  failed: {i}" for i in new[:40]]
                raise SddError("\n".join(lines) + f"\n--- end of output (full log: {log})\n{short}", RULE)
            known = sorted(ids)
        data = {"at": now(), "seconds": round(took), "command": cmd, "known_failures": known}
        if fingerprint(repo, ref) != fp:
            names = repo.git("diff", "--name-only", before, tree_of(repo, ref)).split("\n")
            raise SddError(f"files changed while the check was running: {', '.join(names[:6])}", RULE, "if the check writes them as reports, add them to .gitignore; if they are generated code, commit them; then run it again")
        dump_json(stamp, data)
        say(f"check GREEN in {took:.0f}s" + (f" apart from {len(known)} failure(s) recorded on the base branch" if known else ""))
        return data
    finally:
        if temp:
            git(["worktree", "remove", "--force", temp], repo.top, check=False)
            shutil.rmtree(temp, ignore_errors=True)


def record_baseline(repo):
    """Remember exactly what fails without us, so later work is judged on new failures only. Runs on the untouched base:
    right here during setup, in a temporary folder when this one already holds changes."""
    ours = [".gitignore", ".gitattributes", ".claude/settings.json"]  # setup itself changes these
    base = repo.merge_base()
    clean = fingerprint(repo, ignore=ours) == fingerprint(repo, base, ours)
    top, temp = repo.top, None
    if not clean:
        temp = tempfile.mkdtemp(prefix="sdd-check-")
        git(["worktree", "add", "--quiet", "--detach", temp, base], repo.top)
        top = temp
        say("this folder holds changes, so the untouched base branch is checked in a temporary one")
    try:
        note = prepare(repo, top)
        if note:
            say(note)
        log = str(repo.gitdir / "sdd-check.log")
        rc = execute(command(repo.cfg, "check"), top, log, repo.cfg["commands"]["timeout_min"] * 60)
        short, full = tail(log)
    finally:
        if temp:
            git(["worktree", "remove", "--force", temp], repo.top, check=False)
            shutil.rmtree(temp, ignore_errors=True)
    if rc == 0:
        if (repo.top / BASELINE).is_file():
            os.unlink(str(repo.top / BASELINE))
        if clean:
            dump_json(stamp_path(repo, fingerprint(repo)), {"at": now(), "seconds": 0, "command": command(repo.cfg, "check"), "known_failures": []})
        say("check GREEN on the base branch: no baseline needed" + ("" if clean else ", so what fails here comes from the changes here"))
        return 0
    ids, total = failures(full)
    if rc is None or not ids or total > len(ids):
        say(f"the check is red on the base branch and its failures can't be told apart (found {len(ids)}, the tool reports {total}).")
        say("Choose a check command that passes there, or fix the base first. Last output:\n" + short)
        return RULE
    dump_json(repo.top / BASELINE, {"recorded": now(), "base": base, "failures": sorted(ids), "noise": sorted(suspects(full))[:1000]})
    say(f"baseline recorded in {BASELINE}: {len(ids)} failure(s) that exist without us")
    for i in sorted(ids):
        say(f"  {i}")
    return 0


def cmd_check(a):
    repo = Repo()
    if a.baseline:
        return record_baseline(repo)
    if a.status:
        s = is_green(repo, a.ref)
        say(f"green since {s['at']}" if s else "not proven: run `sdd check`")
        return 0 if s else RULE
    check(repo, a.ref, a.force)
    return 0


def fill(repo, cmd, words):
    """Put a test's name or file into the command as data: quotes, brackets and backticks in it mean nothing to the shell."""
    if len(words) == 1 and " " in words[0] and (repo.top / words[0].split()[0]).exists():
        words = shlex.split(words[0])                       # "tests/a.test.ts -t cancel" given as one word
    if os.name == "nt" and any(re.search(r'["%^&|<>]', w) for w in words):
        raise SddError("this name has characters the Windows shell would act on; use a part of it without them")
    whole = subprocess.list2cmdline(words) if os.name == "nt" else " ".join(shlex.quote(w) for w in words)
    if "{}" not in cmd:
        return f"{cmd} {whole}"
    before = cmd[:cmd.index("{}")]
    if before.count('"') % 2:
        inside = " ".join(words) if os.name == "nt" else re.sub(r'(["\\\\$`])', r"\\\1", " ".join(words))
    elif before.count("'") % 2 and os.name != "nt":
        inside = " ".join(words).replace("'", "'\\''")
    else:
        inside = whole
    return cmd.replace("{}", inside)


def cmd_run(a):
    """One configured command with short output: build, test, test_one, smoke, setup."""
    repo = Repo()
    cmd = command(repo.cfg, a.key)
    if not cmd:
        raise SddError(f"commands.{a.key} is not configured", hint="set it in .sdd/config.json, or run the tool directly")
    if a.key == "setup":
        say(prepare(repo, force=True))
        return 0
    if a.filter:
        cmd = fill(repo, cmd, a.filter)
    elif "{}" in cmd:
        raise SddError(f"commands.{a.key} needs a filter: sdd run {a.key} <test name or file>")
    note = prepare(repo)
    if note:
        say(note)
    log = str(repo.gitdir / f"sdd-{a.key}.log")
    rc = execute(cmd, repo.top, log, repo.cfg["commands"]["timeout_min"] * 60)
    short, full = tail(log, 12 if rc == 0 else 60)
    ids, _ = failures(full)
    say(short)
    for i in sorted(ids)[:30]:
        say(f"failed: {i}")
    say(f"{a.key}: " + ("ok" if rc == 0 else "timed out" if rc is None else f"exit {rc}"))
    if a.key == "smoke" and rc == 0:
        from . import task
        with only_one(repo.gitdir / "sdd-state.lock"):
            t = task.current(repo, required=False)
            if t:
                t["notes"]["smoke"] = f"`{cmd}`"
                task.save(repo, t)
    return 0 if rc == 0 else RULE
