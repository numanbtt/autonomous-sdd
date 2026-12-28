"""`sdd clean`: gives back the disk space of finished tasks.

A task's folder can hold a full set of dependencies, so finished ones add up. A folder goes only when its work is merged (or
the task was abandoned) and nothing in it exists nowhere else: no uncommitted file, no commit that was never pushed.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from . import hosts, store, task
from .core import Repo, SddError, git, git_ok, load_json, run, say

OLD = 30 * 86400        # seconds after which remembered checks, fetched tickets and batch logs are dropped


def weight(folder):
    """Bytes below a folder, without following links."""
    total = 0
    for base, _, names in os.walk(str(folder)):
        for n in names:
            try:
                total += os.lstat(os.path.join(base, n)).st_size
            except OSError:
                pass
    return total


def human(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def merged(repo, t):
    """Is this task's last pull request merged? Asks the host, or git when there is no host to ask."""
    last = repo.cfg["pr_stages"][-1]
    pr = next((p for p in t["prs"] if p["target"] == last["target"]), None)
    state = "unknown"
    if pr and not pr.get("manual"):
        state = hosts.for_repo(repo).state(pr)
    if state == "unknown" and t["prs"]:
        return git_ok(["merge-base", "--is-ancestor", t["branch"], repo.base_ref()], repo.top)
    return state == "merged"


def only_here(wt, branch, remote):
    """What would be lost with this folder, in words, or ''."""
    dirty = wt.git("status", "--porcelain", "--untracked-files=all")
    if dirty:
        return f"{len(dirty.splitlines())} uncommitted file(s)"
    known = [r for r in (f"refs/remotes/{remote}/{branch}", wt.base_ref()) if git_ok(["rev-parse", "--verify", "--quiet", r], wt.top)]
    n = wt.git("rev-list", "--count", branch, *[f"^{r}" for r in known])
    return "" if n == "0" else f"{n} commit(s) that were never pushed"


def remove(repo, path, branch, remote, dry, name):
    """Returns the bytes given back."""
    wt = Repo(path)
    if repo.cfg["docs_mode"] == "private" and not dry:
        store.sync(wt, f"before removing the folder of {name}")
    lost = only_here(wt, branch, remote)
    if lost:
        say(f"kept     {name}: {lost}")
        return 0
    size = weight(path)
    if not dry:
        r = run(["git", "worktree", "remove", str(path)], cwd=repo.main)
        if r.returncode != 0:
            say(f"kept     {name}: {r.stderr.strip()[-200:]}")
            return 0
        for b in [branch] + [s["source"].replace("{branch}", branch) for s in repo.cfg["pr_stages"] if s["source"] != "{branch}"]:
            git(["branch", "-D", b], repo.main, check=False)
    say(f"{'would go' if dry else 'removed '} {name}: {human(size)}")
    return size


def cmd_clean(a):
    repo = Repo()
    cfg, given = repo.cfg, 0
    remote = cfg["repo"]["remote"]
    run(["git", "fetch", "--quiet", remote, cfg["repo"]["base_branch"]], cwd=repo.top, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    names = {}
    for t, path in task.every(repo):
        names[str(path)] = t["name"]
        try:
            done = t["status"] == "abandoned" or merged(repo, t)
        except SddError as e:
            say(f"kept     {t['name']}: {e}")
            continue
        if not done:
            continue
        if Path(path) == repo.top:
            say(f"kept     {t['name']}: you are in its folder; run this from {repo.main}")
            continue
        given += remove(repo, path, t["branch"], remote, a.dry_run, t["name"])
    for path, branch in repo.worktrees():
        if branch and branch.endswith("/sdd-setup") and str(path) not in names and Path(path) not in (repo.main, repo.top) and git_ok(["merge-base", "--is-ancestor", branch, repo.base_ref()], repo.top):
            given += remove(repo, path, branch, remote, a.dry_run, "setup")
    old = time.time() - OLD
    for folder in ("green", "tickets"):
        for p in (repo.state / folder).glob("*.json"):
            if p.stat().st_mtime < old:
                given += p.stat().st_size
                if not a.dry_run:
                    p.unlink()
    for p in (repo.main / ".sdd" / "batches").glob("*/status.json"):
        if load_json(p, default={}).get("ended") and p.stat().st_mtime < old:
            size = weight(p.parent)
            given += size
            if not a.dry_run:
                shutil.rmtree(str(p.parent), ignore_errors=True)
            say(f"{'would go' if a.dry_run else 'removed '} batch {p.parent.name}: {human(size)}")
    if not a.dry_run:
        git(["worktree", "prune"], repo.top, check=False)
    say(f"clean: {'would give' if a.dry_run else 'gave'} back {human(given)}" if given else "clean: nothing to remove")
    return 0
