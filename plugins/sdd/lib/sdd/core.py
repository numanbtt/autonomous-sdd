"""Shared helpers: errors, running programs, git, files, and the repository context.

Exit codes used by every `sdd` command:
  0   done, or the rule says yes
  1   the rule says no (check red, gate closed, invalid content); the output says what to fix
  2   usage or configuration problem
  10  something optional is unavailable; the caller has a documented fallback
"""
from __future__ import annotations

import datetime
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from functools import wraps
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
RULE, USAGE, UNAVAILABLE = 1, 2, 10


class SddError(Exception):
    """A problem to show the caller. `code` is the exit code, `hint` the next action."""

    def __init__(self, message, code=USAGE, hint=""):
        super().__init__(message)
        self.code, self.hint = code, hint


def say(text=""):
    sys.stdout.write(str(text) + "\n")


def today():
    return os.environ.get("SDD_TODAY") or datetime.date.today().isoformat()


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def sdd_home():
    """Per-user folder for things that must outlive a clone: private-mode docs, tools, sign-ins."""
    return Path(os.environ.get("SDD_HOME") or Path.home() / ".sdd")


# ------------------------------------------------------------------ programs

def which(name):
    """Full path of a program, never one that sits in the current directory (Windows looks there first)."""
    found = shutil.which(name)
    if found and Path(found).resolve().parent == Path.cwd().resolve():
        return None
    return found


def decode(data, utf8=False):
    """Program output as text. Some Windows tools write the code page of the system instead of UTF-8; git never does."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("mbcs" if os.name == "nt" and not utf8 else "utf-8", "replace")
    return text.replace("\r\n", "\n")


def program(name):
    """How to start a program. `az` is a batch file on Windows, which would mangle quotes, % and umlauts in our texts, so
    its own Python is started directly when it stands where Microsoft's installer puts it."""
    exe = name if os.path.isabs(str(name)) else which(name)
    if exe and os.name == "nt" and Path(exe).name.lower() == "az.cmd" and (Path(exe).parent.parent / "python.exe").is_file():
        return [str(Path(exe).parent.parent / "python.exe"), "-X", "utf8", "-IBm", "azure.cli"]
    return [exe] if exe else None


def run(cmd, cwd=None, env=None, stdin=None, timeout=None, shell=False):
    """Run a program and capture its output as text. A missing program is an SddError, not a crash."""
    utf8 = not shell and str(cmd[0]) == "git"
    if not shell:
        start = program(cmd[0])
        if not start:
            raise SddError(f"`{cmd[0]}` is not installed or not on PATH", UNAVAILABLE)
        cmd = [*start, *map(str, cmd[1:])]
    try:
        kw = {"input": stdin.encode("utf-8")} if stdin is not None else {"stdin": subprocess.DEVNULL}
        r = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env, shell=shell, timeout=timeout,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
        return subprocess.CompletedProcess(cmd, r.returncode, decode(r.stdout, utf8), decode(r.stderr, utf8))
    except subprocess.TimeoutExpired:
        name = cmd if shell else Path(str(cmd[0])).name
        raise SddError(f"timed out after {timeout:.0f}s: {name}", RULE) from None


def git(args, cwd=None, check=True, env=None, stdin=None):
    """Output of a git command without the trailing newline; None when it fails and check is False."""
    r = run(["git", "-c", "core.quotepath=off", *args], cwd=cwd, env=env, stdin=stdin)
    if r.returncode != 0:
        if not check:
            return None
        raise SddError(f"git {' '.join(map(str, args))} failed: {(r.stderr or r.stdout).strip()}", RULE)
    return r.stdout.rstrip("\n")


def git_ok(args, cwd=None):
    return run(["git", *args], cwd=cwd).returncode == 0


def fetch(folder, remote, branch, timeout=300):
    """Bring one branch of the server up to date here. Returns '' or what went wrong. Never asks for a password."""
    spec, env = f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}", dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    for turn in range(6):
        try:
            r = run(["git", "fetch", "--quiet", remote, spec], cwd=folder, env=env, timeout=timeout)
        except SddError as e:
            return str(e)
        if r.returncode == 0:
            return ""
        if not re.search(r"cannot lock ref|unable to update local ref|\.lock", r.stderr):
            break
        time.sleep(0.15 * (turn + 1))            # another task is fetching the same branch
    return r.stderr.strip()


# ------------------------------------------------------------------ files

def read(path, default=None):
    try:
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
            return fh.read()
    except OSError:
        if default is None:
            raise SddError(f"cannot read {path}") from None
        return default


def write(path, text):
    """Write a text file in one step, so a reader never sees half of it. Follows links instead of replacing them."""
    path = Path(os.path.realpath(str(path)))
    if "\ufffd" in text and path.is_file() and b"\xef\xbf\xbd" not in path.read_bytes():
        raise SddError(f"{path} is not UTF-8, and writing it back would destroy characters", RULE, "convert it to UTF-8 first, in a commit of its own")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".sdd-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        if path.exists():
            shutil.copymode(str(path), tmp)
        else:
            os.chmod(tmp, 0o644)
        for wait in (0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 0):
            try:
                os.replace(tmp, str(path))
                break
            except PermissionError:              # Windows: somebody is reading it, such as a virus scanner
                if not wait:
                    raise
                time.sleep(wait)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def strip_jsonc(text):
    """JSON with // and /* */ comments and trailing commas -> plain JSON. Strings are left alone."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
        elif c == ",":
            j = i + 1
            while True:  # a comma followed only by space or comments and then a closer is dropped
                while j < n and text[j].isspace():
                    j += 1
                if text.startswith("//", j):
                    j = text.find("\n", j) if "\n" in text[j:] else n
                elif text.startswith("/*", j):
                    j = text.find("*/", j) + 2 if "*/" in text[j:] else n
                else:
                    break
            if j < n and text[j] in "]}":
                i += 1
            else:
                out.append(c)
                i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def load_json(path, default=None):
    text = read(path, default="")
    if not text.strip():
        if default is not None:
            return default
        raise SddError(f"{path} is missing or empty")
    return parse_json(text, path)


def parse_json(text, name):
    try:
        return json.loads(strip_jsonc(text))
    except ValueError as e:
        raise SddError(f"{name} is not valid JSON: {e}") from None


def dump_json(path, data):
    write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------ globs (always with / separators)

def glob_regex(pattern):
    """** crosses folders, * and ? do not; {a,b} alternatives; no leading slash needed."""
    i, out = 0, []
    pattern = pattern.lstrip("/")
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "{" and "}" in pattern[i:]:
            end = pattern.index("}", i)
            out.append("(?:" + "|".join(glob_regex(a).pattern[4:-3] for a in pattern[i + 1:end].split(",")) + ")")
            i = end + 1
        elif c == "[" and "]" in pattern[i + 1:]:
            end = pattern.index("]", i + 1)
            out.append(pattern[i:end + 1])
            i = end + 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile(r"(?s:" + "".join(out) + r")\Z")


def matcher(patterns):
    """A test for `does this path match any of the patterns`."""
    regs = [glob_regex(p) for p in patterns or []]
    return lambda path: any(r.match(path) for r in regs)


def slug(text, words=4):
    """`Add CSV export to the orders list` -> `add-csv-export-orders` (no filler words)."""
    skip = {"a", "an", "the", "to", "of", "for", "in", "on", "and", "or", "is", "are", "with", "from", "when", "that", "by"}
    parts = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in skip]
    return "-".join(parts[:words]) or "task"


# ------------------------------------------------------------------ the repository we are in

class Repo:
    """Where we are: this checkout, the main checkout, the shared git folder, and the config."""

    def __init__(self, start=None):
        start = Path(start or os.getcwd())
        r = run(["git", "rev-parse", "--show-toplevel", "--absolute-git-dir", "--git-common-dir"], cwd=start)
        if r.returncode != 0 and "not a git repository" not in r.stderr:
            raise SddError(f"git refuses to work here: {r.stderr.strip()}")          # for example a folder that belongs to another user
        if r.returncode != 0:
            raise SddError("not inside a git repository", hint="run this from the project folder; `git init` first if it has no repository")
        top, gitdir, common = r.stdout.rstrip("\n").split("\n")
        self.top = Path(os.path.realpath(top))
        self.gitdir = Path(os.path.realpath(gitdir))
        self.common = Path(os.path.realpath(common if os.path.isabs(common) else os.path.join(str(start), common)))
        self.linked = self.gitdir != self.common
        if not self.linked:
            self.main = self.top
        elif self.common.name == ".git" and not (self.common / "modules").is_dir():
            self.main = self.common.parent
        else:
            first = git(["worktree", "list", "--porcelain"], start).split("\n", 1)[0]
            self.main = Path(os.path.realpath(first[len("worktree "):]))
        self._cfg = None

    @property
    def cfg(self):
        if self._cfg is None:
            from .config import load
            self._cfg = load(self)
        return self._cfg

    @property
    def state(self):
        """Untracked shared state (green stamps, tickets): one folder for every worktree of this clone."""
        d = self.common / "sdd"
        d.mkdir(exist_ok=True)
        return d

    def git(self, *args, **kw):
        return git(list(args), kw.pop("cwd", self.top), **kw)

    def branch(self):
        return self.git("branch", "--show-current")

    def path(self, key):
        """A project document's path (config `paths`), inside this checkout."""
        return self.top / self.cfg["paths"][key]

    def base_ref(self):
        r = self.cfg["repo"]
        return f"{r['remote']}/{r['base_branch']}"

    def merge_base(self, ref="HEAD", base=None):
        base = base or self.base_ref()
        mb = self.git("merge-base", base, ref, check=False)
        if not mb:
            raise SddError(f"no common commit with {base}", hint=f"run: git fetch {self.cfg['repo']['remote']} {self.cfg['repo']['base_branch']}")
        return mb

    def worktrees(self):
        """[(path, branch or '')] of every checkout of this repository."""
        out, path = [], None
        for line in self.git("worktree", "list", "--porcelain").split("\n"):
            if line.startswith("worktree "):
                path = Path(os.path.realpath(line[9:]))
                out.append([path, ""])
            elif line.startswith("branch ") and out:
                out[-1][1] = line[len("branch refs/heads/"):]
        return [tuple(x) for x in out]


@contextmanager
def only_one(path):
    """Wait until no other sdd command holds this lock file. Agents work side by side and often finish together."""
    path, end = str(path), time.monotonic() + 60
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):
            try:
                if time.time() - os.stat(path).st_mtime > 120:   # left behind by a killed process
                    os.unlink(path)
                    continue
            except OSError:
                continue
            if time.monotonic() > end:
                raise SddError(f"another sdd command is still working here; if none is, delete {path}", RULE)
            time.sleep(0.05)
    try:
        yield
    finally:
        if os.path.exists(path):
            os.unlink(path)


def exclusive(func):
    """A command that reads the task, changes it and writes it back."""
    @wraps(func)
    def run_alone(a):
        with only_one(Repo().gitdir / "sdd-state.lock"):
            return func(a)
    return run_alone


def sdd_docs(cfg):
    """Patterns of the files the process itself writes. They never count as product code."""
    p = cfg["paths"]
    out = [".sdd/**", "CLAUDE.md"]
    for key, value in p.items():
        out.append(value.rstrip("/") + ("" if re.search(r"\.\w+$", value) else "/**"))
    return out


def natural(items):
    """a, b and c"""
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else "none"


def match_any(name, patterns):
    return any(fnmatch.fnmatch(name, p) for p in patterns)
