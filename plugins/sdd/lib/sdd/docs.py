"""Checks on the project documents, and the templates and step instructions the plugin carries."""
from __future__ import annotations

import re

from . import config
from .core import PLUGIN_ROOT, RULE, Repo, SddError, read, say
from .deltas import ID, cells

PROJECT_DOCS = ("architecture", "prd", "gitrules", "precedent")
CITE = re.compile(r"`([\w@+()\[\]. -]*(?:/[\w@+()\[\]. -]+)*\.[A-Za-z]\w{0,9}):(\d+)(?:[-–](\d+))?`")
ANCHOR = re.compile(r"`([^`#\s][^`#\n]*)#([^`\n]+)`")
CONFIRM = re.compile(r"\[TO CONFIRM:\s*([^\]]+)\]")


def resolve(path, files, by_name):
    """A cited path, given in full or as an unambiguous ending."""
    if path in files:
        return path
    hits = [f for f in by_name.get(path.rsplit("/", 1)[-1], []) if f.endswith("/" + path) or f == path]
    return hits[0] if len(hits) == 1 else None


def named(text, name):
    """Does this name stand in the file? `Type.member` also counts when both parts do."""
    name = re.sub(r"\(\)$", "", name.replace("\\|", "|").strip())
    return name in text or ("." in name and " " not in name and all(part in text for part in name.split(".") if part))


def examine(repo, rel, files, by_name, cache):
    """Problems in one document: blanks, broken citations, broken tables, repeated ids."""
    text = read(repo.top / rel)
    bare = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    out = [f"{rel}: blank left: {b}" for b in re.findall(r"‹[^›\n]*›?", bare)[:10]]
    for i, line in enumerate(bare.split("\n"), 1):
        for m in CITE.finditer(line):
            target = resolve(m.group(1).strip(), files, by_name)
            if target is None:
                out.append(f"{rel}:{i}: cites {m.group(1)}, which is not a (single) file in this repository")
                continue
            if target not in cache:
                cache[target] = read(repo.top / target, default="")
            lines = cache[target].count("\n") + 1
            if int(m.group(3) or m.group(2)) > lines:
                out.append(f"{rel}:{i}: cites {target}:{m.group(2)}, but it has {lines} lines")
        for m in ANCHOR.finditer(line):
            path, name = m.group(1).strip(), m.group(2)
            target = resolve(path, files, by_name)
            if target is None:
                if re.search(r"/.*\.[A-Za-z]\w{0,9}$", path):
                    out.append(f"{rel}:{i}: cites {path}, which is not a (single) file in this repository")
                continue
            if target not in cache:
                cache[target] = read(repo.top / target, default="")
            if not target.endswith(".md") and not named(cache[target], name):
                out.append(f"{rel}:{i}: cites {name!r} in {target}, but that name isn't there any more")
    width, seen, fence = None, {}, False
    lines = bare.split("\n")
    for i, line in enumerate(lines, 1):
        if line.lstrip().startswith("```"):
            fence = not fence
        if fence or not line.lstrip().startswith("|"):
            width = None
            continue
        try:
            row = cells(line)
        except SddError:
            out.append(f"{rel}:{i}: table row doesn't end with |")
            continue
        if width is None:
            width = len(row)
        elif len(row) != width:
            out.append(f"{rel}:{i}: row has {len(row)} cells, its table has {width} (write a pipe inside a cell as \\|)")
        if re.fullmatch(ID, row[0]):
            if row[0] in seen:
                out.append(f"{rel}:{i}: {row[0]} already defined on line {seen[row[0]]}")
            seen[row[0]] = i
    return out


def cmd_docs(a):
    repo = Repo()
    cfg = repo.cfg
    paths = {k: cfg["paths"][k] for k in PROJECT_DOCS}
    if a.action == "missing":
        gone = [f"{k}: {p}" for k, p in paths.items() if not (repo.top / p).is_file()]
        if cfg["docs_mode"] == "shared" and "## SDD workflow" not in read(repo.top / "CLAUDE.md", default=""):
            gone.append("claude: CLAUDE.md has no SDD workflow section")
        for g in gone:
            say(g)
        if not gone:
            say("every project document exists")
        return 0
    todo = a.files or [p for p in [*paths.values(), "CLAUDE.md"] if (repo.top / p).is_file()]
    if a.action == "questions":
        n = 0
        for rel in todo:
            for i, line in enumerate(read(repo.top / rel).split("\n"), 1):
                for q in CONFIRM.findall(line):
                    n += 1
                    say(f"{n}. {q.strip()}  ({rel}:{i})")
        say(f"{n} open question(s)" if n else "no open questions")
        return 0
    files = set(config.tracked(repo)) | set(x for x in repo.git("ls-files", "-z", "--others", "--exclude-standard").split("\0") if x)
    by_name = {}
    for f in files:
        by_name.setdefault(f.rsplit("/", 1)[-1], []).append(f)
    problems, cache = [], {}
    for rel in todo:
        problems += examine(repo, rel, files, by_name, cache)
    for p in problems[:80]:
        say(p)
    if len(problems) > 80:
        say(f"... and {len(problems) - 80} more")
    say(f"documents: {len(todo)} checked, " + (f"{len(problems)} problem(s)" if problems else "no problems"))
    return RULE if problems else 0


# ------------------------------------------------------------------ templates and instructions

def cmd_template(a):
    path = PLUGIN_ROOT / "templates" / f"{a.template}.md"
    if not path.is_file():
        raise SddError(f"no template {a.template!r}; there are: " + ", ".join(sorted(p.stem for p in path.parent.glob("*.md"))))
    say(read(path).rstrip("\n"))
    return 0


def instructions(topic, name="", mode="manual"):
    """The text of a step's skill (or one of its references), ready to follow for one task."""
    root = PLUGIN_ROOT / "skills"
    skill, _, ref = topic.partition("/")
    path = root / skill / ("references/" + ref + ".md" if ref else "SKILL.md")
    if not path.is_file():
        known = sorted(p.parent.name for p in root.glob("*/SKILL.md")) + sorted(f"{p.parent.parent.name}/{p.stem}" for p in root.glob("*/references/*.md"))
        raise SddError(f"no instructions for {topic!r}; there are: {', '.join(known)}")
    text = re.sub(r"\A---\n.*?\n---\n", "", read(path).replace("\r\n", "\n"), flags=re.S)
    text = text.replace("$ARGUMENTS", name or "(the task in this folder)").replace("$0", name or "(the task in this folder)")
    if mode == "autopilot" and skill in ("spec", "design", "develop", "review", "finish"):
        text += "\n\n---\n\n" + read(root / "autopilot" / "references" / "unattended.md")
    return text.strip()


def cmd_guide(a):
    from . import task
    t = None
    try:
        t = task.current(Repo(), a.name, required=False)
    except SddError:
        pass
    say(instructions(a.topic, t["name"] if t else a.name or "", t["mode"] if t else "manual"))
    return 0
