"""What exactly is being checked and measured.

A state of the code is identified by the content of its product files, not by a commit id. So a check
that passed before a commit still counts after it, a documentation commit never invalidates it, and an
environment branch with the same content is already proven.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile

from .config import command
from .core import Repo, git, matcher, say, sdd_docs

DOCS = ["docs/**", "**/*.md", "**/*.mdx", "**/*.rst", "**/*.adoc"]


def usable(path):
    """A new file worth looking at before it is committed: readable, and not a dump or a video that would bloat git's store."""
    try:
        return os.path.islink(str(path)) or os.path.getsize(str(path)) <= 5_000_000 and os.access(str(path), os.R_OK)
    except OSError:
        return False


def snapshot(repo):
    """Tree id of the working tree as it is now: committed, uncommitted and new files (ignored files left out)."""
    fd, index = tempfile.mkstemp(prefix="sdd-index-")
    os.close(fd)
    try:
        real = repo.gitdir / "index"
        if real.is_file():
            shutil.copy2(str(real), index)  # with its time: git needs it to notice an edit made in the same second
        else:
            os.unlink(index)
        env = dict(os.environ, GIT_INDEX_FILE=index)
        git(["add", "-u"], repo.top, env=env)
        new = [n for n in repo.git("ls-files", "--others", "--exclude-standard", "-z").split("\0") if n and not n.endswith("/") and usable(repo.top / n)]
        if new:
            git(["update-index", "--add", "-z", "--stdin"], repo.top, env=env, stdin="\0".join(new) + "\0")
        return git(["write-tree"], repo.top, env=env)
    finally:
        if os.path.exists(index):
            os.unlink(index)


def tree_of(repo, ref=None):
    return snapshot(repo) if ref is None else repo.git("rev-parse", f"{ref}^{{tree}}")


def fingerprint(repo, ref=None, ignore=()):
    """Identifies the product files of a state (working tree when ref is None) plus the check command."""
    skip = matcher(sdd_docs(repo.cfg) + list(ignore))
    out = repo.git("ls-tree", "-r", "-z", "--full-tree", tree_of(repo, ref))
    h = hashlib.sha256()
    for entry in out.split("\0"):
        if entry and not skip(entry.split("\t", 1)[1]):
            h.update(entry.encode("utf-8", "surrogateescape") + b"\n")
    h.update(b"\0" + command(repo.cfg, "check").encode("utf-8"))
    return h.hexdigest()[:20]


def classify(cfg):
    """A function: path -> process | docs | generated | tests | product."""
    process, docs = matcher(sdd_docs(cfg)), matcher(DOCS)
    generated, tests = matcher(cfg["size"].get("exclude")), matcher(cfg["tests"])

    def kind(path):
        return ("process" if process(path) else "generated" if generated(path) else "tests" if tests(path)
                else "docs" if docs(path) else "product")
    return kind


def numstat(repo, base, ref=None):
    """[(path, added, removed, kind)] between the merge base and a state."""
    kind = classify(repo.cfg)
    out = repo.git("diff", "--numstat", "-z", "--no-renames", base, tree_of(repo, ref))
    rows = []
    for row in out.split("\0"):
        if row:
            a, d, path = row.split("\t", 2)
            rows.append((path, int(a) if a.isdigit() else 0, int(d) if d.isdigit() else 0, kind(path)))
    return rows


def size(repo, base=None, ref=None):
    base = base or repo.merge_base(ref or "HEAD")
    rows = numstat(repo, base, ref)
    out = {"files": 0, "lines": 0, "tests": 0, "docs": 0, "generated": 0}
    for _, a, d, kind in rows:
        if kind == "product":
            out["files"] += 1
            out["lines"] += a + d
        elif kind == "process":
            out["docs"] += a + d
        else:
            out[kind] += a + d
    return out


def fits(cfg, measured, route):
    """Name of the smallest size that holds this change, and whether `route` is big enough."""
    order = ["XS", "S", "M", "L"]
    for name in order:
        cap = cfg["size"][name]
        if cap.get("files") is None or (measured["files"] <= cap["files"] and measured["lines"] <= cap["lines"]):
            return name, order.index(route) >= order.index(name)
    return "L", route == "L"


HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def changed_lines(repo, base, ref=None):
    """{path: {"old": path or None, "new": path or None, "removed": [(line, text)], "added": [(line, text)]}}"""
    out = repo.git("diff", "-U0", "--no-color", "--no-ext-diff", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/",
                   base, tree_of(repo, ref))
    files, cur, old_no, new_no, in_hunk = {}, None, 0, 0, False
    for line in out.split("\n"):
        if line.startswith("diff --git "):
            cur, in_hunk = {"old": None, "new": None, "removed": [], "added": []}, False
        elif cur is None:
            continue
        elif not in_hunk and line.startswith("--- "):
            cur["old"] = None if line[4:] == "/dev/null" else unquote(line[4:])[2:]
        elif not in_hunk and line.startswith("+++ "):
            cur["new"] = None if line[4:] == "/dev/null" else unquote(line[4:])[2:]
            files[cur["new"] or cur["old"]] = cur
        elif line.startswith("@@"):
            m = HUNK.match(line)
            old_no, new_no, in_hunk = int(m.group(1)), int(m.group(3)), True
        elif in_hunk and line.startswith("-"):
            cur["removed"].append((old_no, line[1:]))
            old_no += 1
        elif in_hunk and line.startswith("+"):
            cur["added"].append((new_no, line[1:]))
            new_no += 1
    return files


def unquote(path):
    path = path.rstrip("\t")
    return path[1:-1].replace('\\"', '"') if len(path) > 1 and path[0] == path[-1] == '"' else path


def show(repo, ref, path):
    """A file's text in a commit or tree, or None."""
    text = repo.git("show", f"{ref}:{path}", check=False)
    return text[1:] if text and text.startswith("\ufeff") else text


def cmd_size(a):
    repo = Repo()
    from . import task
    t = task.current(repo, a.name, required=False)
    m = size(repo)
    say(f"product: {m['files']} files, {m['lines']} changed lines  (tests {m['tests']}, docs {m['docs']}, generated {m['generated']}: not counted)")
    name, ok = fits(repo.cfg, m, t["route"] if t else "L")
    say(f"fits size: {name}")
    if t:
        say(f"route {t['route']}: " + ("within its cap" if ok else f"TOO SMALL, this is a size {name} change now"))
        return 0 if ok else 1
    return 0
