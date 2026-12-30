"""Reviews that can't be waved through.

`brief` hands a reviewer the exact change plus a ledger: every place where existing code was removed or changed, every new
early exit in an existing function, and every test that lost lines. `submit` refuses a review that leaves an entry
unanswered. The pull request waits until each required review covers the code that will ship.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections import Counter

from .core import RULE, Repo, SddError, exclusive, natural, now, read, say
from .lang import enclosing, for_path
from .risk import trivial
from .tree import changed_lines, classify, numstat, show

SEVERITY = ("critical", "high", "medium", "low")
VERDICTS = ("kept", "moved", "intended", "broken")
EXIT = re.compile(r"\b(?:return|throw|raise|continue|break|exit|abort|redirect|panic)\b")
SKIPPED = re.compile(r"(?:\b(?:it|test|describe|context)\.(?:skip|todo)\b|\bx(?:it|describe|test)\s*\(|\bt\.Skip|@(?:pytest\.mark\.)?skip|@Disabled|@Ignore|\[Ignore|Skip\s*=\s*\"|markTestSkipped|\bpending\b\s*[('\"])")
FOLLOW_UP_LINES = 20   # more than this after a review always needs another look
SMALL_FIX = 5          # a fix this small for a minor finding doesn't


# ------------------------------------------------------------------ what a review covers

def own_patch(repo, ref="HEAD", base=None):
    """{product file: hash of the lines this task removed and added}. Merging the base branch leaves it unchanged."""
    kind = classify(repo.cfg)
    out = {}
    for path, c in changed_lines(repo, base or repo.merge_base(ref), ref).items():
        if kind(path) == "product":
            body = "\n".join(["-" + t for _, t in c["removed"]] + ["+" + t for _, t in c["added"]])
            out[path] = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
    return out


def uncovered(repo, t):
    """(files, product lines) that some required review has not seen in their present form."""
    log, now_, files, lines = t["review_log"], own_patch(repo), set(), 0
    for kind in t["reviews"] or ["followup"]:
        seen = next((r for r in reversed(log) if r["kind"] in (kind, "followup")), None)
        if not seen:
            continue
        mine = {p for p in set(now_) | set(seen["patch"]) if now_.get(p) != seen["patch"].get(p)}
        if mine:
            rows = {p: a + d for p, a, d, k in numstat(repo, seen["head"], "HEAD") if p in mine and k == "product"}
            files |= mine
            lines = max(lines, sum(rows.values()) or 1)
    return sorted(files), lines


def missing(repo, t):
    """What still has to happen before this task's review counts as done."""
    todo = []
    done = {r["kind"] for r in t["review_log"]}
    todo += [f"the {k} review has not run" for k in t["reviews"] if k not in done]
    todo += [f"{f['id']} ({f['severity']}) has no outcome yet: {f['title']}" for f in t["findings"] if f["state"] == "open" and f["severity"] != "low"]
    if t["reviews"] and not todo:
        files, lines = uncovered(repo, t)
        again = any(r["kind"] == "followup" for r in t["review_log"])
        if lines > (0 if t["risk"] else FOLLOW_UP_LINES if again else SMALL_FIX):       # where it is sensitive, every line is seen
            todo.append(f"{lines} product line(s) changed after the review ({', '.join(files[:4])}): a followup review must look at them")
        elif unconfirmed(t):
            todo.append(f"nobody has confirmed yet that {natural(unconfirmed(t))} is fixed: a followup review must look at it")
    return todo


def unconfirmed(t):
    """Serious findings somebody says are fixed, and no reviewer has looked since."""
    return [f["id"] for f in t["findings"] if f["state"] == "fixed" and f["severity"] in ("critical", "high")
            and not any(r["kind"] == "followup" for r in t["review_log"][f.get("looked", 0):])]


def changed_since(repo, t, commit, tests=False):
    """Did anything change that could have fixed a finding? The state file and its generated page don't count."""
    if tests:
        return any(r[3] == "tests" for r in numstat(repo, commit, "HEAD"))
    own = {f"{repo.cfg['paths']['features']}/{t['name']}/{f}" for f in ("task.json", "task.md")}
    names = repo.git("diff", "--name-only", "-z", commit, "HEAD").split("\0") + repo.git("diff", "--name-only", "-z", "HEAD").split("\0")
    return any(n and n not in own for n in names)


# ------------------------------------------------------------------ the ledger

def ledger(repo, base, ref="HEAD", only=None):
    """[{id, kind, file, line, function, was: [text], now: [text], more}]"""
    kind = classify(repo.cfg)
    changes = {p: c for p, c in changed_lines(repo, base, ref).items() if (only is None or p in only) and kind(p) in ("product", "tests")}
    entries, places, news = [], {}, {}
    for p, c in changes.items():                 # where each added line stands now: {text: [(file, function)]}
        lang = for_path(p)
        news[p] = lang.functions(show(repo, ref, c["new"]) or "") if lang and c["new"] else []
        for n, t in c["added"]:
            if not trivial(t):
                places.setdefault(t.strip(), []).append((p, (enclosing(news[p], n) or ("",))[0]))

    def add(what, path, line, function, was, now_):
        entries.append({"kind": what, "file": path, "line": line, "function": function or "", "was": was[:8], "now": now_[:8], "more": max(0, len(was) - 8)})
    for path, c in sorted(changes.items()):
        is_test = kind(path) == "tests"
        old_src = show(repo, base, c["old"]) if c["old"] else None
        if c["new"] is None:
            n = len([1 for _, x in c["removed"] if not trivial(x)])
            if n:
                add("test" if is_test else "removed", path, 1, "", [f"(whole file deleted, {n} lines)"], [])
            continue
        lang = for_path(path)
        old_fns = lang.functions(old_src) if lang and old_src else []
        new_fns = news[path]
        groups, order = {}, []
        for n, text in c["removed"]:
            key = text.strip()
            if trivial(text):
                continue
            fn = enclosing(old_fns, n)
            k = fn[0] if fn else ""
            spots = places.get(key, [])
            home = next((x for x in spots if x == (path, k)), None) or next((x for x in spots if k and x[1] == k), None)
            if home:                              # still in the same function, here or in another file: moved or re-indented
                spots.remove(home)
                continue
            if spots:
                key += f"      (the same line was added in {spots[0][0]}{' ' + spots[0][1] + '()' if spots[0][1] else ''}: does it still run where it did?)"
            if k not in groups:
                groups[k] = (n, [])
                order.append(k)
            groups[k][1].append(key)
        for k in order:
            line, was = groups[k]
            near = [x.strip() for n, x in c["added"] if not trivial(x) and ((enclosing(new_fns, n) or ("",))[0] == k)]
            add("test" if is_test else "removed", path, line, k, was, near)
        old_names = {f[0] for f in old_fns}
        for n, text in c["added"]:
            if is_test and SKIPPED.search(text):
                add("test", path, n, (enclosing(new_fns, n) or ("",))[0], [], [text.strip()])
            fn = enclosing(new_fns, n)
            if not is_test and fn and fn[0] in old_names and EXIT.search(text) and fn[0] not in groups and n < fn[2] - 1:
                add("exit", path, n, fn[0], [], [text.strip()])
    if len(entries) > 60:                    # a very large change: one entry per file keeps the ledger answerable
        merged = {}
        for e in entries:
            m = merged.setdefault((e["file"], e["kind"]), dict(e, function="", was=[], now=[], more=0))
            m["was"] = (m["was"] + e["was"])[:12]
            m["more"] += len(e["was"]) + e["more"]
        entries = list(merged.values())
    prefix = {"removed": "R", "exit": "E", "test": "T"}
    count = Counter()
    for e in entries:
        count[e["kind"]] += 1
        e["id"] = f"{prefix[e['kind']]}{count[e['kind']]}"
    return entries


def carries_ledger(t, kind):
    return kind in ("regression", "followup") or (kind == "code" and "regression" not in t["reviews"])


def scope(repo, t, kind):
    """(from commit, files or None) a review of this kind has to look at."""
    base = repo.merge_base()
    if kind == "followup":
        if not t["review_log"]:
            raise SddError("a followup review needs an earlier review", RULE)
        files = set(uncovered(repo, t)[0])
        heads = [next((r["head"] for r in reversed(t["review_log"]) if r["kind"] in (k, "followup")), base) for k in t["reviews"]] or [t["review_log"][-1]["head"]]
        oldest = max(heads, key=lambda h: int(repo.git("rev-list", "--count", f"{h}..HEAD", check=False) or 0))        # from the last state every review has seen
        return oldest, files
    return base, None


# ------------------------------------------------------------------ the brief

QUESTIONS = {
    "code": "Does the change do what the acceptance criteria ask, correctly, the way this codebase does things?",
    "regression": "What did the code do before that it no longer does, and is every such change intended?",
    "security": "Can this change be abused, leak data, or widen who may do what?",
    "followup": "Were the findings really fixed, and did the fixes break anything?",
}


def brief(repo, t, kind):
    from . import risk, task
    if kind not in QUESTIONS:
        raise SddError(f"unknown review {kind}; use {', '.join(QUESTIONS)}")
    task.clean_product(repo)
    start, only = scope(repo, t, kind)
    d = repo.cfg["paths"]["features"] + "/" + t["name"]
    rows = [r for r in numstat(repo, start, "HEAD") if only is None or r[0] in only or r[3] == "tests"]
    out = [f"REVIEW {kind} of task {t['name']}: {t['title']}", QUESTIONS[kind], "",
           f"Range: {start[:10]}..HEAD   see a file's change with: git diff {start[:10]} HEAD -- <file>"]
    for k in ("product", "tests", "generated"):
        files = [f"{p} (+{a} -{r})" for p, a, r, kk in rows if kk == k]
        if files:
            out.append(f"{k}: " + ", ".join(files))
    docs = [f"{d}/{f}" for f in ("spec.md", "design.md", "task.md") if (repo.top / d / f).is_file()]
    out += [f"Read first: {', '.join(docs)}; the rows of {repo.cfg['paths']['precedent']} that fit this change", ""]
    acs = task.criteria(repo, t)
    if acs:
        out.append("Acceptance criteria:")
        out += [f"  {a['id']}: {a['text']}" for a in acs]
    _, found, unsure = risk.scan(repo, repo.merge_base(), "HEAD")
    if t["risk"]:
        out.append(f"Risk: {', '.join(t['risk'])}")
        out += ["  " + line for line in found[:15]]
    if unsure:
        out.append("The risk scan can't decide these; please judge them, and report a finding if one matters:")
        out += ["  " + line for line in unsure[:15]]
    if kind == "followup":
        out.append("Findings to confirm:")
        out += [f"  {f['id']} {f['severity']} {f['file']}:{f['line']} {f['title']} → {f['state']}: {f.get('note', '')}" for f in t["findings"]] or ["  none"]
    if carries_ledger(t, kind):
        entries = ledger(repo, start, "HEAD", only)
        out += ["", f"LEDGER: {len(entries)} place(s) where existing behaviour could have changed. Answer every one."]
        names = {"removed": "code removed or changed", "exit": "new early exit: which inputs now skip the rest?", "test": "existing test weakened or skipped?"}
        for e in entries:
            out.append(f"{e['id']} {e['file']}:{e['line']} {e['function'] + '()' if e['function'] else '(outside functions)'}: {names[e['kind']]}")
            out += [f"    - {x[:180]}" for x in e["was"]] + ([f"    - ... {e['more']} more"] if e["more"] else [])
            out += [f"    + {x[:180]}" for x in e["now"]]
    out += ["", "Submit with:  sdd review submit --kind " + kind + " <<'JSON'", "{", '  "summary": "two sentences: what you checked and the result",',
            '  "findings": [{"severity": "critical|high|medium|low", "file": "path", "line": 1, "title": "what is wrong", "why": "input or state → wrong result", "fix": "what to do"}],']
    if kind == "code" and acs:
        out.append('  "ac": {"AC1": {"covered": true, "by": "test file: name, or why no test can cover it"}},')
    if carries_ledger(t, kind):
        out.append('  "ledger": {"R1": {"verdict": "kept|moved|intended|broken", "note": "one plain sentence: where the old behaviour lives now, or what is different now and which criterion asks for it"}},')
    if kind == "security":
        out.append('  "checked": ["what you looked at and found in order"],')
    out += ["}", "JSON"] + (["(PowerShell:  @' <the JSON> '@ | sdd review submit --kind " + kind + "   with @' and '@ on lines of their own)"] if os.name == "nt" else []) + ["`broken` needs a finding too. Notes of `intended` are printed in the pull request, so write them for its reader. An empty findings list is a good answer when it is true."]
    return "\n".join(out)


# ------------------------------------------------------------------ submitting

def submit(repo, t, kind, data):
    from . import task
    task.clean_product(repo)
    start, only = scope(repo, t, kind)
    err = []
    if not isinstance(data, dict):
        raise SddError("the review must be one JSON object", RULE)
    if len(str(data.get("summary", "")).strip()) < 20:
        err.append("summary: say in two sentences what was checked and the result")
    findings = data.get("findings")
    if not isinstance(findings, list):
        err.append("findings: must be a list, [] when there are none")
        findings = []
    for i, f in enumerate(findings):
        where = f"findings[{i}]"
        if f.get("severity") not in SEVERITY:
            err.append(f"{where}: severity must be one of {', '.join(SEVERITY)}")
        for key in ("title", "why", "fix"):
            if not str(f.get(key, "")).strip():
                err.append(f"{where}: {key} is empty")
        text = read(repo.top / str(f.get("file", "")), default="") if f.get("file") else ""
        if not text and not show(repo, start, str(f.get("file", ""))):
            err.append(f"{where}: {f.get('file')!r} is not a file of this repository")
        try:
            f["line"] = int(f.get("line") or 0)
        except (TypeError, ValueError):
            err.append(f"{where}: line must be a number")
    if kind == "code":
        answers = data.get("ac") or {}
        left = [a["id"] for a in task.criteria(repo, t) if not isinstance(answers.get(a["id"]), dict) or not str(answers[a["id"]].get("by", "")).strip()]
        if left:
            err.append(f"ac: no answer for {natural(left)}")
    entries = ledger(repo, start, "HEAD", only) if carries_ledger(t, kind) else []
    answers = data.get("ledger") or {}
    left = [e["id"] for e in entries if e["id"] not in answers]
    if left:
        err.append(f"ledger: no answer for {natural(left)}")
    for e in entries:
        x = answers.get(e["id"])
        if not isinstance(x, dict):
            continue
        if x.get("verdict") not in VERDICTS:
            err.append(f"ledger {e['id']}: verdict must be one of {', '.join(VERDICTS)}")
        elif len(str(x.get("note", "")).strip()) < 8:
            err.append(f"ledger {e['id']}: the note must say where the behaviour went or why the change is intended")
        elif x["verdict"] == "broken" and not any(f.get("file") == e["file"] and f.get("severity") in ("critical", "high", "medium") for f in findings):
            err.append(f"ledger {e['id']}: verdict broken needs a finding in {e['file']}")
    if kind == "security" and not data.get("checked"):
        err.append("checked: list what was looked at, so an empty result means something")
    if err:
        raise SddError("review not accepted:\n" + "\n".join("  - " + e for e in err), RULE, "fix these points and submit the whole JSON again")
    round_ = sum(1 for r in t["review_log"] if r["kind"] == kind) + 1
    n = len(t["findings"])
    for f in findings:
        n += 1
        t["findings"].append({"id": f"F{n}", "review": kind, "severity": f["severity"], "file": f["file"], "line": f["line"], "title": f["title"].strip(),
                              "why": f["why"].strip(), "fix": f["fix"].strip(), "state": "noted" if f["severity"] == "low" else "open", "note": "", "seen": repo.git("rev-parse", "HEAD")})
    by_id = {e["id"]: e for e in entries}
    t["review_log"].append({
        "kind": kind, "round": round_, "at": now(), "base": start, "head": repo.git("rev-parse", "HEAD"), "patch": own_patch(repo),
        "summary": data["summary"].strip(), "counts": {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITY},
        "ledger": [{"file": by_id[k]["file"], "function": by_id[k]["function"], "kind": by_id[k]["kind"], "was": by_id[k]["was"][:3], "verdict": v["verdict"], "note": v["note"].strip()}
                   for k, v in answers.items() if k in by_id],
        "ac": data.get("ac") or {}, "checked": data.get("checked") or []})
    return findings


@exclusive
def cmd_review(a):
    repo = Repo()
    from . import task
    t = task.current(repo, a.name)
    if a.action == "brief":
        say(brief(repo, t, a.kind or "code"))
        return 0
    if a.action == "status":
        todo = missing(repo, t)
        for r in t["review_log"]:
            say(f"{r['kind']} (round {r['round']}): " + ", ".join(f"{v} {k}" for k, v in r["counts"].items() if v) if any(r["counts"].values()) else f"{r['kind']} (round {r['round']}): no findings")
        for x in todo:
            say("to do: " + x)
        say("review: " + ("not finished" if todo else "complete"))
        return RULE if todo else 0
    if a.action == "submit":
        text = read(a.file) if a.file else sys.stdin.read()
        m = re.search(r"\{.*\}", text, re.S)
        try:
            data = json.loads(m.group(0) if m else text)
        except ValueError as e:
            raise SddError(f"that is not valid JSON: {e}", RULE) from None
        found = submit(repo, t, a.kind or "code", data)
        task.save(repo, t)
        say(f"{a.kind or 'code'} review recorded: " + (f"{len(found)} finding(s): " + ", ".join(f["severity"] for f in found) if found else "no findings"))
        return 0
    if a.action == "resolve":
        if not a.ids or not a.outcome:
            raise SddError("usage: sdd review resolve F1 [F2 ...] --as fixed|rejected|deferred --note \"...\"")
        for fid in a.ids:
            f = next((f for f in t["findings"] if f["id"] == fid), None)
            if not f:
                raise SddError(f"no finding {fid}", RULE)
            serious = f["severity"] in ("critical", "high")
            if serious and a.outcome == "deferred":
                raise SddError(f"{fid} is {f['severity']}: fix it, or reject it with the evidence that it is wrong", RULE)
            if len((a.note or "").strip()) < (10 if a.outcome == "fixed" else 15):
                raise SddError(f"{fid}: say {'what you did' if a.outcome == 'fixed' else 'why'} in --note", RULE)
            if a.outcome == "fixed" and f.get("seen") and not changed_since(repo, t, f["seen"]):
                raise SddError(f"{fid} can't be fixed: nothing has changed since it was reported", RULE, "fix it and commit, or reject it with the evidence that it is wrong")
            f["state"], f["note"], f["looked"] = a.outcome, (a.note or "").strip(), len(t["review_log"])
            if serious and a.outcome == "rejected":
                task.add_decision(t, "review", f"A reviewer sees a serious problem: {f['title']} (`{f['file']}`). I think that is wrong. Do you agree?", f"It stays as it is: {f['note']}", "review", "medium", True, f"{f['file']}: {f['fix']}")
        task.save(repo, t)
        say(f"{natural(a.ids)}: {a.outcome}")
        return 0
    raise SddError("use: sdd review brief|submit|resolve|status")
