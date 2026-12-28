"""Requirement deltas: how a task changes the product requirements document.

The PRD is the living specification, one table row per requirement or known defect, keyed by its id. A task never
rewrites it by hand. Its spec says what changes, and this merges it:

    ## Requirement deltas
    ### ADDED
    - after FR-ORD-006                 (or `- append`: after the last row with the same prefix)
      | FR-ORD-+1 | <requirement> | <rules> | <evidence path#name, TBD until finish> |
    ### MODIFIED
    - FR-ORD-003
      - before: | FR-ORD-003 | <the row exactly as it is now> |
      - after:  | FR-ORD-003 | <the whole new row> |
    ### REMOVED
    - FR-ORD-005 — reason: <why the behaviour is gone>
      - before: | FR-ORD-005 | <the row as it is now> |
    ### RESOLVED
    - D-ORD-08 — fix: <one line>

`before` rows are compared with the PRD here and on the base branch, so a requirement someone else changed in the
meantime is reported instead of overwritten. `+n` ids get the next free number. Removed rows stay, struck through,
so an id is never reused. A resolved defect is marked in the register and wherever the documents point at it.
"""
from __future__ import annotations

import re

from .core import RULE, Repo, SddError, exclusive, read, say, today, write
from .tree import show

SECTION = "## Requirement deltas"
OPS = ("ADDED", "MODIFIED", "REMOVED", "RESOLVED")
ID = r"[A-Z]+(?:-[A-Z0-9]+)*-\d+"
PLACEHOLDER = re.compile(r"\b([A-Z]+(?:-[A-Z0-9]+)*)-\+(\d+)\b")


def cells(row):
    """Cells of a Markdown table row. An escaped pipe (\\|) or one inside `code` belongs to its cell."""
    row = row.strip()
    if not (row.startswith("|") and row.endswith("|") and len(row) > 1):
        raise SddError(f"not a table row: {row[:80]}", RULE)
    out, cur, i, code = [], [], 1, False
    while i < len(row) - 1:
        c = row[i]
        if c == "\\" and i + 1 < len(row) - 1:
            cur.append(row[i:i + 2])
            i += 2
            continue
        if c == "`":
            code = not code and "`" in row[i + 1:-1]
        if c == "|" and not code:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append("\\|" if c == "|" else c)  # a bare pipe inside code would break the table: escape it on the way out
        i += 1
    out.append("".join(cur).strip())
    return out


def row_text(cs):
    return "| " + " | ".join(cs) + " |"


def find(lines, rid):
    rx = re.compile(r"^\s*\|\s*(?:~~)?" + re.escape(rid) + r"(?:~~)?\s*\|")
    return [i for i, l in enumerate(lines) if rx.match(l)]


def last_with(lines, prefix):
    rx = re.compile(r"^\s*\|\s*" + re.escape(prefix) + r"-\d+\s*\|")
    hits = [i for i, l in enumerate(lines) if rx.match(l)]
    return hits[-1] if hits else None


def header(lines, i):
    """Lower-case column names of the table that holds line i."""
    while i > 0 and lines[i - 1].lstrip().startswith("|"):
        i -= 1
    return [c.lower() for c in cells(lines[i])]


def parse(text):
    """(already applied, [delta])"""
    lines = [l.rstrip("\r") for l in text.split("\n")]
    start = next((i for i, l in enumerate(lines) if l.startswith(SECTION)), None)
    if start is None:
        return False, []
    body = []
    for l in lines[start + 1:]:
        if l.startswith("## "):
            break
        body.append(l)
    body = re.sub(r"<!--.*?-->", "", "\n".join(body), flags=re.S).split("\n")
    if any("[NEEDS CLARIFICATION" in l for l in body):
        raise SddError("the requirement deltas still contain [NEEDS CLARIFICATION]", RULE)
    deltas, op, cur = [], None, None
    for raw in body:
        s = raw.strip()
        m = re.match(r"^###\s+(\w+)", s)
        if m:
            op, cur = m.group(1).upper(), None
            if op not in OPS:
                raise SddError(f"unknown delta heading '### {m.group(1)}': use {', '.join(OPS)}", RULE)
            continue
        if not op or not s:
            continue
        m = re.match(r"^-\s*(before|after)\s*:\s*(\|.*\|)$", s)
        if m and cur is not None:
            cur[m.group(1)] = cells(m.group(2))
        elif s.startswith("|") and cur is not None and op == "ADDED":
            cur["rows"].append(cells(s))
        elif s.startswith("- ") and not raw.startswith((" ", "\t")):
            head = s[2:].strip()
            if op == "ADDED":
                m = re.match(r"^(?:after\s+(" + ID + r")|append)\b", head)
                if not m:
                    raise SddError(f"ADDED needs 'after <id>' or 'append': {head[:60]}", RULE)
                cur = {"op": op, "after": m.group(1), "rows": []}
            else:
                m = re.match(r"^(" + ID + r")\b\s*(?:[—–-]+\s*(?:reason|fix)\s*:\s*(.*))?$", head)
                if not m:
                    raise SddError(f"{op} needs a requirement id first: {head[:60]}", RULE)
                cur = {"op": op, "id": m.group(1), "note": (m.group(2) or "").strip()}
            deltas.append(cur)
    return "(applied" in lines[start], deltas


def validate(deltas, lines, base_lines, final):
    errors, ok = [], []
    for d in deltas:
        op = d["op"]
        if op == "ADDED":
            if not d["rows"]:
                errors.append(f"ADDED after {d['after'] or 'the last row'}: no row under it")
            for r in d["rows"]:
                rid = r[0]
                ph = PLACEHOLDER.fullmatch(rid)
                if not ph and not re.fullmatch(ID, rid):
                    errors.append(f"ADDED: '{rid}' is neither an id nor a placeholder like FR-ORD-+1")
                    continue
                if not ph and find(lines, rid):
                    errors.append(f"ADDED {rid}: already in the PRD")
                    continue
                prefix = ph.group(1) if ph else rid.rsplit("-", 1)[0]
                at = find(lines, d["after"]) if d["after"] else [x for x in [last_with(lines, prefix)] if x is not None]
                if len(at) != 1:
                    errors.append(f"ADDED {rid}: " + (f"row {d['after']} not found once" if d["after"] else f"no {prefix}- row yet; use 'after <id>'"))
                    continue
                width = len(cells(lines[at[0]]))
                if len(r) != width:
                    errors.append(f"ADDED {rid}: {len(r)} columns, the table has {width}")
                elif final and re.search(r"\bTBD\b", " ".join(r)):
                    errors.append(f"ADDED {rid}: still says TBD; put the real path/file.ext#name")
                else:
                    ok.append(f"added {rid}")
            continue
        rid = d["id"]
        at = find(lines, rid)
        if len(at) != 1:
            errors.append(f"{op} {rid}: found {len(at)} rows in the PRD, need exactly one")
            continue
        now_ = cells(lines[at[0]])
        width = len(header(lines, at[0]))
        if len(now_) != width:
            errors.append(f"{op} {rid}: the PRD row has {len(now_)} cells but its table has {width}; write pipes inside a cell as \\|")
            continue
        if op in ("MODIFIED", "REMOVED"):
            if "before" not in d:
                errors.append(f"{op} {rid}: no '- before:' row")
                continue
            if d["before"] != now_:
                errors.append(f"{op} {rid}: stale: the PRD row is not the 'before' row. It now reads:\n    {lines[at[0]].strip()}")
                continue
            if base_lines is not None:
                b = find(base_lines, rid)
                if len(b) != 1 or cells(base_lines[b[0]]) != now_:
                    errors.append(f"{op} {rid}: stale: the row changed on the base branch. Merge the base branch and check whether this change still holds")
                    continue
        if op == "MODIFIED":
            after = d.get("after")
            if not after or after[0] != rid or len(after) != width:
                errors.append(f"MODIFIED {rid}: needs an '- after:' row with the same id and {width} columns")
                continue
            if after == now_:
                errors.append(f"MODIFIED {rid}: 'after' equals 'before'")
                continue
            if final and re.search(r"\bTBD\b", " ".join(after)):
                errors.append(f"MODIFIED {rid}: still says TBD; put the real path/file.ext#name")
                continue
        if op == "REMOVED" and not d["note"]:
            errors.append(f"REMOVED {rid}: say why: '- {rid} — reason: ...'")
            continue
        if op == "RESOLVED" and re.search(r"\[Fixed|\bfixed \d{4}-", lines[at[0]], re.I):
            errors.append(f"RESOLVED {rid}: already marked fixed")
            continue
        ok.append(f"{op.lower()} {rid}")
    return errors, ok


def numbering(text, deltas):
    mapping, last = {}, {}
    for d in deltas:
        for r in d.get("rows", []):
            ph = PLACEHOLDER.fullmatch(r[0])
            if ph and r[0] not in mapping:
                p = ph.group(1)
                if p not in last:
                    nums = re.findall(r"\b" + re.escape(p) + r"-(\d+)\b", text)
                    last[p] = [max(map(int, nums), default=0), max(map(len, nums), default=3)]
                last[p][0] += 1
                mapping[r[0]] = f"{p}-{str(last[p][0]).zfill(last[p][1])}"
    return mapping


def merge(deltas, lines, mapping, name):
    done, resolved = [], []

    def like(i, row):                  # a changed or new row ends its line the way its neighbour does
        return row + ("\r" if lines[i].endswith("\r") else "")

    def real(cs):
        return [PLACEHOLDER.sub(lambda m: mapping.get(m.group(0), m.group(0)), c) for c in cs]
    for d in deltas:
        op = d["op"]
        if op == "ADDED":
            prefix = re.sub(r"-\+?\d+$", "", d["rows"][0][0])
            i = find(lines, d["after"])[0] if d["after"] else last_with(lines, prefix)
            for k, r in enumerate(d["rows"], 1):
                lines.insert(i + k, like(i, row_text(real(r))))
                done.append(f"added {mapping.get(r[0], r[0])}")
            continue
        i = find(lines, d["id"])[0]
        cs, cols = cells(lines[i]), header(lines, i)
        if op == "MODIFIED":
            lines[i] = like(i, row_text(real(d["after"])))
        elif op == "REMOVED":
            new = [cs[0], f"~~{cs[1]}~~ **[Removed {today()} — {name}]** {real([d['note']])[0]}"] + [""] * (len(cs) - 2)
            lines[i] = like(i, row_text(new))
        else:
            if "status" in cols:
                cs[cols.index("status")] = f"fixed {today()} ({name})"
            else:
                col = next((cols.index(c) for c in ("summary", "finding", "defect", "description") if c in cols), 1)
                cs[col] = f"**[Fixed {today()} — {name}]** {cs[col]}"
            lines[i] = like(i, row_text(cs))
            resolved.append(d["id"])
        done.append(f"{op.lower()} {d['id']}")
    return done, resolved


def delta_file(repo, t):
    folder = repo.path("features") / t["name"]
    for f in ("spec.md", "task.md"):
        if (folder / f).is_file() and SECTION in read(folder / f):
            return folder / f
    return None


def base_prd(repo):
    if repo.cfg["docs_mode"] == "private":
        return None
    return show(repo, repo.base_ref(), repo.cfg["paths"]["prd"])


def check(repo, t, final=False):
    """Validate a task's deltas. Returns the list of valid ones; raises with every problem found."""
    f = delta_file(repo, t)
    applied, deltas = parse(read(f)) if f else (False, [])
    if applied or not deltas:
        return []
    prd = repo.path("prd")
    if not prd.is_file():
        raise SddError(f"{repo.cfg['paths']['prd']} is missing, so requirement deltas have nothing to change", RULE, "run /sdd:docs prd")
    base = base_prd(repo)
    errors, ok = validate(deltas, read(prd).split("\n"), base.split("\n") if base else None, final)
    if errors:
        raise SddError("requirement deltas:\n" + "\n".join(f"  error: {e}" for e in errors), RULE)
    return ok


def apply(repo, t):
    f = delta_file(repo, t)
    applied, deltas = parse(read(f)) if f else (False, [])
    if applied or not deltas:
        say("deltas: " + ("already applied" if applied else "none"))
        return []
    check(repo, t, final=True)
    prd = repo.path("prd")
    text = read(prd)
    lines = text.split("\n")
    mapping = numbering(text, deltas)
    done, resolved = merge(deltas, lines, mapping, t["name"])
    write(prd, "\n".join(lines))
    for key in ("prd", "architecture"):
        p = repo.path(key)
        if p.is_file() and resolved:
            before = after = read(p)
            for rid in resolved:
                after = after.replace(f"[Defect {rid}]", f"[Fixed {rid}]")
            if after != before:
                write(p, after)
    def numbered(s):
        return PLACEHOLDER.sub(lambda m: mapping.get(m.group(0), m.group(0)), s)
    write(f, read(f).replace(SECTION, f"{SECTION} (applied {today()})", 1))
    if mapping:                    # the task's own texts and decisions speak of the new requirements too
        from . import task
        for p in f.parent.glob("*.md"):
            write(p, numbered(read(p)))
        for d in t["decisions"]:
            d.update({k: numbered(d[k]) for k in ("question", "decision", "basis", "if_wrong")})
        task.save(repo, t)
    for d in done:
        say(d)
    say(f"deltas: {len(done)} applied to {repo.cfg['paths']['prd']}")
    return done


@exclusive
def cmd_deltas(a):
    repo = Repo()
    from . import task
    t = task.current(repo, a.name)
    if a.action == "apply":
        apply(repo, t)
        return 0
    ok = check(repo, t, a.final)
    for line in ok:
        say("ok " + line)
    say(f"deltas: {len(ok)} valid" if ok else "deltas: none to apply")
    return 0
