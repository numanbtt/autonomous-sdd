"""What each finished task teaches: predicted against actual, what review found, and what it cost.

Time and tokens are read from Claude Code's own session files on this machine, never estimated. `sdd stats` turns the
entries into the tables and signals that /sdd:calibrate works from.
"""
from __future__ import annotations

import json
import os
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from . import task
from .core import Repo, dump_json, load_json, say, today
from .tree import fits, size

IDLE_CAP = 300  # seconds; a longer gap between two lines counts as this much, so a lunch break isn't work
STARTS = ("<command-name>/sdd:task<", "<command-name>/sdd:autopilot<", "<command-name>/task<", "<command-name>/autopilot<")


def stamp(text):
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def measure(worktree, projects=None):
    """Active minutes and tokens of every session (and subagent) that worked in this folder, or None."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    projects = Path(projects) if projects else base
    here = os.path.normcase(os.path.realpath(str(worktree)))
    try:
        since = os.path.getctime(here) - 86400
    except OSError:
        return None

    def inside(cwd):
        c = os.path.normcase(os.path.realpath(cwd)) if cwd else ""
        return c == here or c.startswith(here + os.sep)
    times, usage, sessions, models = [], {}, set(), set()
    for path in projects.rglob("*.jsonl") if projects.is_dir() else []:
        try:
            if path.stat().st_mtime < since:
                continue
            with open(path, encoding="utf-8", errors="replace") as fh:
                raw = fh.readlines()
        except OSError:
            continue
        lines = []
        for r in raw:
            try:
                lines.append(json.loads(r))
            except ValueError:
                lines.append({})
        idx = [i for i, d in enumerate(lines) if inside(d.get("cwd"))]
        if not idx:
            continue
        start = next((i for i in range(idx[0], -1, -1) if any(m in raw[i] for m in STARTS)), idx[0])  # include sizing, done before the worktree existed
        for i in sorted(set(range(start, idx[0])) | set(idx)):
            d = lines[i]
            ts = stamp(d.get("timestamp"))
            if not ts:
                continue
            times.append(ts)
            sessions.add(d.get("sessionId"))
            m = d.get("message") if isinstance(d.get("message"), dict) else {}
            if d.get("type") == "assistant" and isinstance(m.get("usage"), dict):
                usage[d.get("requestId") or m.get("id") or (str(path), i)] = m["usage"]  # the last line of a streamed reply has the final counts
                if m.get("model") and not m["model"].startswith("<"):
                    models.add(m["model"])
    if not times:
        return None
    times.sort()
    total = lambda key: sum(u.get(key) or 0 for u in usage.values())  # noqa: E731
    return {"active_minutes": round(sum(min((b - a).total_seconds(), IDLE_CAP) for a, b in zip(times, times[1:])) / 60),
            "wall_minutes": round((times[-1] - times[0]).total_seconds() / 60),
            "output_tokens": total("output_tokens"), "new_input_tokens": total("input_tokens") + total("cache_creation_input_tokens"),
            "cached_input_tokens": total("cache_read_input_tokens"), "requests": len(usage), "sessions": len(sessions), "models": sorted(models)}


def entry(repo, t, note):
    m = size(repo)
    fit, _ = fits(repo.cfg, m, "L")
    return {"task": t["name"], "date": today(), "type": t["type"], "mode": t["mode"], "tickets": [k["key"] for k in t["tickets"] if not k.get("dropped")],
            "predicted": t["predicted"], "actual": {"size": fit, "risk": t["risk"], "files": m["files"], "lines": m["lines"], "test_lines": m["tests"]},
            "route": t["route"], "changed_route": [e["what"] for e in t["log"] if "route" in e["what"] or "review" in e["what"]],
            "reviews": [{"kind": r["kind"], "round": r["round"], **r["counts"], "ledger": len(r["ledger"]), "broken": sum(1 for e in r["ledger"] if e["verdict"] == "broken")} for r in t["review_log"]],
            "findings": [{"severity": f["severity"], "title": f["title"], "outcome": f["state"]} for f in t["findings"]],
            "decisions": {"total": len(t["decisions"]), "blocking": sum(1 for d in t["decisions"] if d["blocking"])}, "revisions": t["rounds"],
            "note": note}


def folder(repo):
    return repo.top / ".sdd" / "learnings"


def cmd_learn(a):
    repo = Repo()
    t = task.current(repo, a.name)
    old = next(iter(sorted(folder(repo).glob(f"*-{t['name']}.json"))), None)
    path = old or folder(repo) / f"{today()}-{t['name']}.json"
    e = entry(repo, t, a.note or (load_json(old).get("note", "") if old else ""))
    dump_json(path, e)
    m = measure(repo.top)
    if m:                                # time and tokens are nobody's business but ours: kept beside the repository, not in it
        dump_json(repo.state / "measured" / f"{t['name']}.json", m)
    say(f"learnings: predicted {e['predicted']['size']}, actual {e['actual']['size']}" + (f"; {m['active_minutes']} active minutes, {m['output_tokens']:,} output tokens" if m else "; no session files here to measure"))
    n = len(list(folder(repo).glob("*.json")))
    if n % 5 == 0:
        say(f"{n} tasks recorded: /sdd:calibrate is due")
    return 0


def cmd_stats(a):
    repo = Repo()
    rows = [load_json(p) for p in sorted(folder(repo).glob("*.json"))]
    for r in rows:
        r["measured"] = load_json(repo.state / "measured" / f"{r['task']}.json", default={}) or r.get("measured")
    if not rows:
        say("no learnings yet")
        return 0
    order = ["XS", "S", "M", "L"]
    groups = defaultdict(list)
    for r in rows:
        groups[(order.index(r["route"]), r["mode"])].append(r)

    def med(items, key):
        v = [r["measured"][key] for r in items if r.get("measured")]
        return f"{statistics.median(v):,.0f}" if v else "–"
    say("| Route | Mode | Tasks | Active min | Output tokens | Critical+high found | Route changed | Blocking decisions |")
    say("|---|---|---|---|---|---|---|---|")
    for (i, mode), items in sorted(groups.items()):
        serious = sum(1 for r in items for f in r["findings"] if f["severity"] in ("critical", "high"))
        say(f"| {order[i]} | {mode} | {len(items)} | {med(items, 'active_minutes')} | {med(items, 'output_tokens')} | {serious} | {sum(1 for r in items if r['changed_route'])} | {sum(r['decisions']['blocking'] for r in items)} |")
    say("\nmedians; fewer than 3 tasks in a row prove nothing yet\n\nSignals:")
    found = False

    def signal(text):
        nonlocal found
        found = True
        say("- " + text)
    under = [r for r in rows if order.index(r["predicted"]["size"]) < order.index(r["actual"]["size"])]
    if len(under) >= 3:
        signal(f"size guessed too small in {len(under)} of {len(rows)}: {', '.join(r['task'] for r in under)} → add signals to the bigger size, or tighten a cap")
    surprise = defaultdict(list)
    for r in rows:
        for f in set(r["actual"]["risk"]) - set(r["predicted"]["risk"]):
            surprise[f].append(r["task"])
    for f, names in surprise.items():
        if len(names) >= 3:
            signal(f"risk {f} was only found while building in {', '.join(names)} → add its paths or words to risk_paths.{f}")
    for route in ("S", "M"):
        got = [r for r in rows if r["route"] == route]
        serious = [r for r in got if any(f["severity"] in ("critical", "high") and f["outcome"] == "fixed" for f in r["findings"])]
        if len(serious) >= 3:
            signal(f"review caught serious problems in {len(serious)} of {len(got)} {route} tasks → that review earns its place; consider the regression review on {route}")
        if len(got) >= 6 and not any(r["findings"] for r in got):
            signal(f"{len(got)} {route} tasks and not one finding → plant a known bug in a scratch branch and check that the reviewers see it before trusting the silence")
    for step in ("spec", "design"):
        many = [r["task"] for r in rows if r["revisions"].get(step, 0) > 2]
        if len(many) >= 3:
            signal(f"{step} needed more than two rounds in {', '.join(many)} → its template misses something people keep asking for")
    titles = defaultdict(set)
    for r in rows:
        for f in r["findings"]:
            if f["outcome"] == "fixed":
                titles[" ".join(sorted(set(w for w in f["title"].lower().split() if len(w) > 4))[:4])].add(r["task"])
    for words_, names in titles.items():
        if len(names) >= 2 and words_:
            signal(f"similar finding in {', '.join(sorted(names))} ({words_}) → make it a rule in CLAUDE.md or a Don't copy entry")
    if not found:
        say("- none")
    for r in rows:
        if r.get("note"):
            say(f"  note, {r['task']}: {r['note']}")
    return 0
