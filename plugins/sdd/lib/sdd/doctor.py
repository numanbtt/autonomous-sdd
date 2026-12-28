"""Is this machine, and this repository, ready? One line per thing, with the fix next to every problem."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from . import config, hosts
from .accounts import INSTALL, call
from .core import PLUGIN_ROOT, Repo, SddError, run, say, which


def look(name, test):
    """(ok, name, text). ok is True, False (blocks work) or None (worth knowing)."""
    try:
        return test()
    except SddError as e:
        return False, name, str(e) + (f"\n      fix: {e.hint}" if e.hint else "")


def git_version():
    r = run(["git", "--version"])
    m = re.search(r"(\d+)\.(\d+)", r.stdout)
    ok = bool(m) and (int(m.group(1)), int(m.group(2))) >= (2, 20)
    return ok, "git", r.stdout.strip() + ("" if ok else "; 2.20 or newer is needed")


def identity(repo):
    name = os.environ.get("GIT_AUTHOR_NAME") or repo.git("config", "user.name", check=False)
    mail = os.environ.get("GIT_AUTHOR_EMAIL") or repo.git("config", "user.email", check=False)
    return bool(name and mail), "git identity", f"{name} <{mail}>" if name and mail else "not set\n      fix: git config --global user.name \"...\" and user.email"


def remote(repo, cfg):
    name = cfg["repo"]["remote"]
    r = run(["git", "ls-remote", "--heads", name, cfg["repo"]["base_branch"]], cwd=repo.top, env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never"), timeout=60)
    if r.returncode != 0:
        fix = "gh auth setup-git" if cfg["host"]["kind"] == "github" else "sign in once with a plain `git fetch` in your own terminal"
        return False, "git access", f"git cannot reach {name} without asking for a password: {r.stderr.strip()[-200:]}\n      fix: {fix}"
    return bool(r.stdout.strip()), "git access", f"{name}/{cfg['repo']['base_branch']} is reachable" if r.stdout.strip() else f"{name} has no branch {cfg['repo']['base_branch']}"


def host(repo):
    h = hosts.for_repo(repo)
    if h.needs and not which(h.needs):
        return False, "code host", f"{h.needs} is not installed\n      fix: {INSTALL[h.needs]}"
    return True, "code host", f"{repo.cfg['host']['kind']} as {h.account()}"


def protection(repo):
    """Only the server can hold everybody back, so say whether it does."""
    open_ = []
    try:
        for b in sorted(config.protected(repo.cfg)):
            state = hosts.for_repo(repo).protected(b)
            if state is None:
                return None, "branch protection", "can't be read here; make sure the server demands a pull request and an approval"
            open_ += [] if state else [b]
    except SddError as e:
        return None, "branch protection", f"can't be read: {str(e)[:160]}"
    return (None, "branch protection", f"{', '.join(open_)} can be changed without a pull request on the server: switch protection on there") if open_ else (True, "branch protection", "on")


def git_bash():
    """Git for Windows brings a bash that isn't on PATH by itself."""
    given = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    core = run(["git", "--exec-path"]).stdout.strip()
    for p in ([Path(given)] if given else []) + ([Path(core).parents[2] / "bin" / "bash.exe"] if core and len(Path(core).parents) > 2 else []):
        if p.is_file():
            return True, "Git Bash", str(p)
    return None, "Git Bash", "not found: Claude Code then uses PowerShell, and the instructions here are written for bash"


def tracker(repo):
    kind = repo.cfg["tracker"]["kind"]
    if kind == "none":
        return None, "tickets", "no tracker configured: requests are given as text"
    if kind == "azure-boards":
        t = repo.cfg["tracker"]
        call(repo, "az", ["boards", "iteration", "project", "list", "--org", t["org_url"], "--project", t["project"], "--detect", "false", "-o", "none"], f"reading Azure Boards of {t['project']}")
    if kind == "jira" and not (os.environ.get("JIRA_TOKEN") or os.environ.get("JIRA_EMAIL") and os.environ.get("JIRA_API_TOKEN")):
        return None, "tickets", "Jira: no JIRA_EMAIL + JIRA_API_TOKEN (or JIRA_TOKEN) in the environment; a connected Jira tool can be used instead"
    return True, "tickets", kind


def cmd_doctor(a):
    rows = [(True, "sdd", f"{PLUGIN_ROOT}"), (True, "python", sys.version.split()[0]), look("git", git_version)]
    if os.name == "nt":
        rows.append(look("Git Bash", git_bash))
    rows.append((True, "claude", run(["claude", "--version"]).stdout.strip()) if which("claude") else (None, "claude", "not on PATH: only batch mode needs it"))
    try:
        repo = Repo()
        rows.append(look("git identity", lambda: identity(repo)))
        ref, text = ("", "") if config.exists(repo) else config.on_base(repo)
        if text is not None:
            if ref:
                rows.append((None, "config", f"read from {ref}: this checkout doesn't have it yet (git pull)"))
            err, _ = config.problems(repo.cfg)
            rows.append((not err, "config", "valid" if not err else "; ".join(err)))
            if not err and not a.offline:
                rows += [look("git access", lambda: remote(repo, repo.cfg)), look("code host", lambda: host(repo)), protection(repo), look("tickets", lambda: tracker(repo))]
        else:
            rows.append((None, "config", "this checkout is not set up for SDD: run /sdd:setup"))
    except SddError as e:
        rows.append((False, "repository", f"{e}" + (f"\n      fix: {e.hint}" if e.hint else "")))
    for ok, name, text in rows:
        say(f"  {'ok ' if ok else '-- ' if ok is None else 'NO '} {name}: {text}")
    bad = [name for ok, name, _ in rows if ok is False]
    say("doctor: " + ("ready" if not bad else f"fix first: {', '.join(bad)}"))
    return 1 if bad else 0
