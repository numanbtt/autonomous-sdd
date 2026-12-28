"""Where the process's own documents are kept.

shared mode:  they are committed on the task's branch, so they are reviewed with the code.
private mode: they live in .sdd/, which git is told to ignore on this machine only, and are kept in a small repository
              of their own under ~/.sdd/private. Every worktree gets a copy; saving merges it back.
"""
from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path

from .core import RULE, SddError, git, matcher, only_one, run, say, sdd_docs, sdd_home

LOCAL = matcher([".sdd/batches/**", ".sdd/tmp/**"])


def changed_docs(repo):
    """Process documents with uncommitted changes."""
    mine = matcher(sdd_docs(repo.cfg))
    rows = repo.git("status", "--porcelain", "-z", "--no-renames", "--untracked-files=all").split("\0")
    return [r[3:] for r in rows if len(r) > 3 and mine(r[3:])]


def with_trailer(repo, message, t=None):
    """The commit message for process documents, in the form this project uses."""
    keys = [k["key"] for k in (t or {}).get("tickets", []) if not k.get("dropped")]
    message = repo.cfg["commits"]["docs_message"].replace("{what}", re.sub(r"^docs(?:\([^)]*\))?:\s*", "", message)).replace("{ticket}", keys[0] if keys else "").strip()
    extra = []
    if keys and not any(k in message for k in keys):
        extra.append("Refs " + ", ".join(keys))
    trailer = repo.cfg["commits"].get("trailer") or ""
    if trailer and trailer not in message:
        extra.append(trailer)
    return message + ("\n\n" + "\n".join(extra) if extra else "")


def save(repo, message, t=None):
    """Commit the process documents (and nothing else). Returns one line about what happened."""
    if repo.cfg["docs_mode"] == "private":
        return sync(repo, message)
    files = changed_docs(repo)
    if not files:
        return "nothing to save"
    git(["add", "-A", "--", *files], repo.top)
    git(["commit", "--quiet", "-m", with_trailer(repo, message, t), "--", *files], repo.top)
    git(["reset", "--quiet", "--", *files], repo.top, check=False)      # a commit hook that formats leaves the older text staged
    return f"saved {len(files)} document(s): {repo.git('log', '-1', '--format=%h %s')}"


# ------------------------------------------------------------------ private mode

def home(repo):
    url = repo.git("remote", "get-url", repo.cfg["repo"]["remote"], check=False) or str(repo.main)
    url = re.sub(r"^\w+://(?:[^@/]*@)?|^[^@/\s]+@|\.git$", "", url)
    name = re.sub(r"[^A-Za-z0-9.]+", "-", url).strip("-").lower()
    return sdd_home() / "private" / (name if len(name) < 90 else name[:80] + hashlib.sha256(name.encode()).hexdigest()[:8])


def files_in(root):
    root = Path(root)
    base = root / ".sdd"
    return {p.relative_to(root).as_posix() for p in base.rglob("*") if p.is_file() and not LOCAL(p.relative_to(root).as_posix())} if base.is_dir() else set()


def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(str(src), str(dst))


def same(a, b):
    return a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes()


def checkout(repo):
    """Give this worktree its copy of the private documents."""
    if repo.cfg["docs_mode"] != "private":
        return
    root, base = home(repo), repo.gitdir / "sdd-base"
    for rel in files_in(root):
        copy(root / rel, repo.top / rel)
        copy(root / rel, base / rel)


def sync(repo, message):
    """Merge this worktree's copy with the kept one, file by file, and record the result."""
    root = home(repo)
    root.mkdir(parents=True, exist_ok=True)
    if not (root / ".git").exists():
        git(["init", "--quiet"], root)
    with only_one(root / ".git" / "sdd.lock"):              # other tasks save here too
        return merge_home(repo, root, message)


def merge_home(repo, root, message):
    base, changed = repo.gitdir / "sdd-base", 0
    before = files_in(base)
    gone = [rel for rel in before if not (repo.top / rel).exists() and (root / rel).exists()]
    core = {".sdd/config.json"} | {repo.cfg["paths"][k] for k in ("prd", "architecture", "gitrules", "precedent")}
    if core & set(gone):                 # nobody deletes these on purpose: it was `git clean`, or a folder deleted by hand
        for rel in gone:
            copy(root / rel, repo.top / rel)
        say(f"{len(gone)} private document(s) were missing here and have been brought back")
    for rel in sorted(files_in(repo.top) | files_in(root) | files_in(base)):
        mine, kept, was = repo.top / rel, root / rel, base / rel
        if same(mine, kept) or (not mine.exists() and not kept.exists()):
            pass
        elif not kept.exists() and was.exists() and same(mine, was):
            mine.unlink()                                       # removed elsewhere, untouched here
        elif not mine.exists() and was.exists() and same(kept, was):
            kept.unlink()                                       # removed here, untouched elsewhere
            changed += 1
        elif not mine.exists() or same(mine, was):
            copy(kept, mine)
        elif not kept.exists() or same(kept, was):
            copy(mine, kept)
            changed += 1
        else:
            empty = base / ".empty"
            empty.parent.mkdir(parents=True, exist_ok=True)
            empty.touch()
            r = run(["git", "merge-file", "-p", str(mine), str(was if was.exists() else empty), str(kept)], cwd=repo.top)
            if r.returncode != 0:
                raise SddError(f"{rel} was changed here and by another task in the same place", RULE, f"compare it with {kept}, put the combined text in {mine}, copy that over {kept}, then save again")
            for p in (mine, kept):
                p.write_text(r.stdout, encoding="utf-8")
            changed += 1
        if mine.exists():
            copy(mine, was)
        elif was.exists():
            was.unlink()
    git(["add", "-A"], root)
    if git(["status", "--porcelain"], root):
        who = [] if git(["config", "user.email"], root, check=False) else ["-c", "user.name=sdd", "-c", "user.email=sdd@localhost"]
        git([*who, "commit", "--quiet", "-m", message], root)
    return f"saved {changed} document(s) privately in {root}" if changed else "nothing to save"


def ignore_locally(repo, patterns):
    """Tell git on this machine to ignore paths, without touching a tracked file."""
    path = repo.common / "info" / "exclude"
    path.parent.mkdir(exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    add = [p for p in patterns if p not in text.split("\n")]
    if add:
        path.write_text(text + ("" if not text or text.endswith("\n") else "\n") + "\n".join(add) + "\n", encoding="utf-8")
    return add


def empty_home(repo):
    return not files_in(home(repo))


