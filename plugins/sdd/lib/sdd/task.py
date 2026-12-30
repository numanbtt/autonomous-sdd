"""A task: its state, its worktree, and the rules for moving from one step to the next.

State lives in docs/features/<name>/task.json, written only by these commands. task.md next to it is for people: the
top part is generated from the state, the rest is prose written by the steps. Everything a later session needs is in
that folder, so a task survives a closed terminal.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from . import config, store
from .core import (PLUGIN_ROOT, RULE, Repo, SddError, dump_json, exclusive, fetch, git, load_json, natural, now, parse_json, read, run, say, slug, today, write)

STATE, NOTES = "task.json", "task.md"
BEGIN, END = "<!-- sdd:state (generated; change it with `sdd` commands) -->", "<!-- sdd:end -->"
STEPS = ("spec", "design", "tests", "develop", "review", "finish")
AC = re.compile(r"^\s*-\s*\[( |x|X)\]\s*(AC\d+)\b(?:\s*\(([^)]*)\))?\s*(?:[—–:-]+\s*)?(.*)$", re.M)
OPEN_MARK = "‹"  # templates mark what to fill with ‹...›; one left over means a section was never written


# ------------------------------------------------------------------ finding and storing

def folder(repo, name):
    return repo.path("features") / name


def load(repo, name):
    p = folder(repo, name) / STATE
    if not p.is_file():
        raise SddError(f"no task named {name!r} in this checkout", hint="sdd task list shows every open task and its folder")
    return with_prs(repo, load_json(p))


def with_prs(repo, t):
    """Pull request links are known only after the last push, so they are kept beside the repository, not in it."""
    t["prs"] = load_json(repo.state / "prs" / f"{t['name']}.json", default=[])
    return t


def here(repo):
    """The task whose branch is checked out here, or None."""
    branch, root = repo.branch(), repo.path("features")
    if branch and root.is_dir():
        guess = root / repo.top.name / STATE
        for p in ([guess] if guess.is_file() else []) + sorted(root.glob("*/" + STATE)):
            t = load_json(p)
            if t.get("branch") == branch:
                return with_prs(repo, t)
    return None


def current(repo, name=None, required=True):
    if name:
        t = load(repo, name)
        if required and t["branch"] != repo.branch():
            raise SddError(f"task {name} works on branch {t['branch']}, but this folder has {repo.branch() or 'no branch'}",
                           hint=f"go to {t['worktree']} first")
        return t
    t = here(repo) if config.exists(repo) else None
    if not t and required:
        raise SddError("this folder is not a task's worktree", hint="sdd task list shows where each task lives")
    return t


def save_prs(repo, t):
    dump_json(repo.state / "prs" / f"{t['name']}.json", t["prs"])


def save(repo, t):
    t["updated"] = now()
    d = folder(repo, t["name"])
    dump_json(d / STATE, {k: v for k, v in t.items() if k != "prs"})
    if t["prs"]:
        save_prs(repo, t)
    notes = d / NOTES
    text = read(notes, default="") or read(PLUGIN_ROOT / "templates" / "task.md").replace("‹title›", t["title"])
    head = BEGIN + "\n" + summary(t) + "\n" + END
    if BEGIN in text and END in text:
        text = text[:text.index(BEGIN)] + head + text[text.index(END) + len(END):]
    else:
        text = re.sub(r"\A(# .*\n)", lambda m: m.group(1) + "\n" + head + "\n", text, count=1)
    write(notes, text)


def cell(text):
    return re.sub(r"\s+", " ", str(text)).replace("|", "\\|").strip() or " "


def summary(t):
    """The generated top of task.md."""
    mark = {"done": "✓", "todo": "○", "skipped": "–"}
    first = next((s for s in t["order"] if t["steps"][s] == "todo"), None)
    steps = " · ".join(f"{'●' if s == first else mark[t['steps'][s]]} {s}" for s in t["order"])
    rows = [("Status", t["status"]), ("Steps", steps),
            ("Type · size · route", f"{t['type']} · {t['size']} · {t['route']}" + (f" ({t['override']})" if t.get("override") else "")),
            ("Risk", ", ".join(t["risk"]) or "none"), ("Reviews", ", ".join(t["reviews"]) or "none"),
            ("Branch", f"`{t['branch']}` from `{t['base']}`"), ("Mode", t["mode"] + (f", batch {t['batch']}" if t.get("batch") else ""))]
    if t["approved"]:
        rows.append(("Approved by a person", "; ".join(t["approved"])))
    if t["tickets"]:
        rows.insert(0, ("Ticket", "; ".join(f"[{k['key']}]({k['url']}) {k['title']}" if k.get("url") else f"{k['key']} {k['title']}" for k in t["tickets"])))
    out = ["| | |", "|---|---|"] + [f"| {k} | {cell(v)} |" for k, v in rows]
    if t["decisions"]:
        out += ["", "### Decisions made without a person", "", "| # | Step | Question | Decision | Basis | Confidence | Blocking | If wrong, change |", "|---|---|---|---|---|---|---|---|"]
        out += ["| " + " | ".join(cell(x) for x in (d["id"], d["step"], d["question"], d["decision"] + (f" — settled by a person: {d['settled']}" if d.get("settled") else ""), d["basis"], d["confidence"],
                                                   f"replaced by {d['replaced_by']}" if d.get("replaced_by") else "resolved" if d.get("resolved") else "**yes**" if d["blocking"] else "no", d["if_wrong"])) + " |" for d in t["decisions"]]
    if t["findings"]:
        out += ["", "### Review findings", "", "| # | Review | Severity | Where | Finding | Outcome |", "|---|---|---|---|---|---|"]
        out += ["| " + " | ".join(cell(x) for x in (f["id"], f["review"], f["severity"], f"{f['file']}:{f['line']}", f["title"], f["state"] + (f": {f['note']}" if f.get("note") else ""))) + " |" for f in t["findings"]]
    if t["log"]:
        out += ["", "### Route changes", ""] + [f"- {e['at'][:10]} {e['step']}: {e['what']}" for e in t["log"]]
    return "\n".join(out)


# ------------------------------------------------------------------ acceptance criteria

def criteria_file(repo, t):
    spec = folder(repo, t["name"]) / "spec.md"
    return spec if spec.is_file() else folder(repo, t["name"]) / NOTES


def criteria(repo, t):
    """[{id, ticket, text, done}] from spec.md, or from task.md on small routes."""
    text = re.sub(r"<!--.*?-->", "", read(criteria_file(repo, t), default=""), flags=re.S)
    return [{"id": m.group(2), "ticket": (m.group(3) or "").strip(), "text": m.group(4).strip(), "done": m.group(1) != " "}
            for m in AC.finditer(text) if OPEN_MARK not in m.group(0)]


# ------------------------------------------------------------------ creating

def branch_name(cfg, kind, name, tickets):
    pattern = cfg["repo"]["branch_pattern"]
    ticket = re.sub(r"[^A-Za-z0-9-]", "", tickets[0]["key"].split("#")[-1]) if tickets else ""
    out = pattern.replace("{type}", cfg["commits"]["types"].get(kind, kind)).replace("{date}", today()).replace("{name}", name).replace("{ticket}", ticket)
    return re.sub(r"/{2,}", "/", re.sub(r"(?<=/)[-_]+|[-_]+(?=/|$)", "", out)).strip("/")


def new_state(cfg, name, title, kind, size, risk, tickets, mode, override=None, why=""):
    route, steps, reviews, verify = config.route(cfg, size, risk, kind, override)
    return {"name": name, "title": title, "type": kind, "size": size, "risk": risk, "route": route, "override": override, "reviews": reviews,
            "verify_app": verify, "mode": mode, "batch": None, "status": "open", "created": today(), "updated": now(),
            "predicted": {"size": size, "risk": risk}, "why": why, "tickets": tickets, "branch": "", "base": "", "worktree": "",
            "order": list(STEPS), "steps": {s: "todo" if s in steps else "skipped" for s in STEPS}, "notes": {},
            "decisions": [], "findings": [], "review_log": [], "ac": {}, "approved": [], "log": [], "prs": [], "rounds": {"spec": 0, "design": 0}}


def create(repo, a):
    """New branch and worktree from the freshly fetched base, with the task folder in it."""
    if repo.linked:
        raise SddError("this folder is already a worktree", hint=f"start new tasks from {repo.main}")
    if a.base and not config.exists(repo):      # stacked on a branch that isn't merged yet, such as the setup
        text = git(["show", f"{a.base}:{config.CONFIG}"], repo.top, check=False)
        if text:
            repo._cfg = config.normalise(config.merge(config.defaults(), parse_json(text, config.CONFIG)))
    cfg, base = repo.cfg, a.base
    remote = cfg["repo"]["remote"]
    base = base or f"{remote}/{cfg['repo']['base_branch']}"
    if base.startswith(remote + "/") and not a.offline:
        wrong = fetch(repo.top, remote, base[len(remote) + 1:])
        if wrong:
            raise SddError(f"could not fetch {base}: {wrong}", RULE, "check the network and the git sign-in (sdd doctor), or add --offline to use the last fetched state")
    if cfg["docs_mode"] == "shared" and git(["cat-file", "-e", f"{base}:{config.CONFIG}"], repo.top, check=False) is None:
        raise SddError(f"{base} has no {config.CONFIG}", RULE, "merge the setup pull request first, or stack on it with --base <setup branch>")
    tickets = [ticket_ref(repo, k) for k in a.ticket or []]
    name = re.sub(r"[^a-z0-9]+", "-", a.name.lower()).strip("-") if a.name else slug(a.title, 5)
    taken = {p.name for p, _ in repo.worktrees()} | {p.name for p in (repo.path("features")).glob("*")}
    stem, n = name, 2
    while name in taken or git(["branch", "--list", branch_name(cfg, a.type, name, tickets)], repo.top):
        name, n = f"{stem}-{n}", n + 1
    risk = [x for x in config.FLAGS if x in (a.risk or "").split(",")]
    t = new_state(cfg, name, a.title, a.type, a.size, risk, tickets, a.mode, "lite" if a.lite else "full" if a.full else None, a.why or "")
    t.update(branch=branch_name(cfg, a.type, name, tickets), base=base, worktree=f"{cfg['repo']['worktrees_dir']}/{name}", batch=a.batch)
    path = repo.main / t["worktree"]
    if os.name == "nt":
        git(["config", "core.longpaths", "true"], repo.top)       # a worktree's path is about 60 characters longer
    try:
        git(["worktree", "add", "--quiet", "--no-track", "-b", t["branch"], str(path), base], repo.top)
        git(["config", f"branch.{t['branch']}.sddTask", name], repo.top)       # the guard knows it as a task even if the state gets lost
        copy_local_files(repo, path)
        wt = Repo(path)
        wt._cfg = cfg                      # in private mode the config arrives only with the next line
        store.checkout(wt)
        save(wt, t)
    except BaseException:
        git(["worktree", "remove", "--force", str(path)], repo.top, check=False)
        git(["branch", "-D", t["branch"]], repo.top, check=False)
        raise
    return t, path


def ticket_ref(repo, key):
    """A fetched ticket's reference, or just the key when it was never fetched."""
    from .trackers import canonical, path_of
    key = canonical(repo, key)
    p = path_of(repo, key)
    if p.is_file():
        d = load_json(p)
        return {k: d.get(k, "") for k in ("key", "id", "url", "title", "type", "state")}
    return {"key": key, "id": re.sub(r"\D", "", key) or key, "url": "", "title": "", "type": "", "state": ""}


def copy_local_files(repo, path):
    """Files git doesn't track but a worktree needs: local settings, and whatever .worktreeinclude names."""
    wanted = [".claude/settings.local.json"]
    if repo.main not in Path(path).resolve().parents:
        wanted.append("CLAUDE.local.md")      # a worktree inside the main checkout finds it by itself
    include = repo.main / ".worktreeinclude"
    if include.is_file():
        wanted += [p for p in git(["ls-files", "-z", "--others", "--ignored", f"--exclude-from={include}"], repo.main).split("\0")
                   if p and git(["check-ignore", "-q", p], repo.main, check=False) is not None]
    for rel in wanted:
        src, dst = repo.main / rel, Path(path) / rel
        if src.is_file() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src), str(dst))


def every(repo):
    """[(state, worktree path)] of all tasks in all worktrees of this clone, each once."""
    out = {}
    for path, branch in repo.worktrees():
        try:
            wt = Repo(path)
            t = here(wt) if config.exists(wt) else None
        except (SddError, OSError):      # a folder somebody deleted by hand, or a broken file in it
            continue
        if t:
            out[t["name"]] = (t, path)
    return [out[k] for k in sorted(out)]


# ------------------------------------------------------------------ route changes

def reroute(repo, t, step, what, size=None, risk=()):
    """The task turned out bigger or riskier: recompute its route. What is done stays done."""
    from .tree import numstat
    t["risk"] = [f for f in config.FLAGS if f in set(t["risk"]) | set(risk)]
    if size:
        t["size"] = config.bigger(t["size"], size)
    before, had = t["route"], list(t["reviews"])
    t["route"], steps, t["reviews"], t["verify_app"] = config.route(repo.cfg, t["size"], t["risk"], t["type"], t.get("override") if t.get("override") != "lite" else None)
    built = t["steps"]["develop"] == "done" or any(r[3] == "product" for r in numstat(repo, repo.merge_base()))
    for s in STEPS:
        if s in steps and t["steps"][s] == "skipped" and not t["notes"].get(s) and not (built and s in ("spec", "design")):
            t["steps"][s] = "todo"  # nobody writes a plan for code that already exists, but tests and reviews still count
    if t["steps"]["tests"] == "todo" and t["steps"]["develop"] == "done":
        t["steps"]["develop"] = "todo"  # tests written now may show that the code isn't finished
    if set(t["reviews"]) - set(had) and t["steps"]["review"] == "done":
        t["steps"]["review"] = "todo"
    more = [f"route {before} → {t['route']}"] if before != t["route"] else []
    more += [f"added review: {natural(sorted(set(t['reviews']) - set(had)))}"] if set(t["reviews"]) - set(had) else []
    t["log"].append({"at": now(), "step": step, "what": what + (f" ({'; '.join(more)})" if more else "")})


def add_decision(t, step, question, decision, basis, confidence, blocking, if_wrong):
    d = {"id": len(t["decisions"]) + 1, "step": step, "question": question, "decision": decision, "basis": basis or "no source",
         "confidence": confidence, "blocking": bool(blocking), "if_wrong": if_wrong or "", "resolved": False}
    t["decisions"].append(d)
    return d


def open_decisions(t):
    """What a person still has to look at: neither resolved by one nor replaced by a later decision."""
    return [d for d in t["decisions"] if not d.get("resolved") and not d.get("replaced_by")]


def blocking(t):
    return [d for d in open_decisions(t) if d["blocking"]]


# ------------------------------------------------------------------ step rules

def alone(what):
    """A session nobody is watching can't act for a person."""
    if os.environ.get("SDD_UNATTENDED"):
        raise SddError(f"this session runs without a person, so it can't {what}", RULE, "sdd task block --why \"...\" says what a person has to decide")


def require(ok, message, hint=""):
    if not ok:
        raise SddError(message, RULE, hint)


def filled(path):
    """A document exists and none of its ‹...› blanks are left."""
    require(path.is_file(), f"{path.name} does not exist", f"sdd template {path.stem} prints the template")
    text = re.sub(r"<!--.*?-->", "", read(path), flags=re.S)
    left = re.findall(r"‹[^›]*›?", text)
    require(not left, f"{path.name} still has {len(left)} blank(s): " + "; ".join(left[:4]))
    require("[NEEDS CLARIFICATION" not in text, f"{path.name} still has [NEEDS CLARIFICATION] questions")
    return text


def section(text, title):
    m = re.search(r"^##+\s*(?:\d+\.\s*)?" + re.escape(title) + r"\b[^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S | re.I)
    return m.group(1) if m else ""


def clean_product(repo):
    """No uncommitted product or test files: what is judged is what will be pushed."""
    from .tree import classify
    kind = classify(repo.cfg)
    rows = repo.git("status", "--porcelain", "-z", "--untracked-files=all").split("\0")
    dirty = [r[3:] for r in rows if len(r) > 3 and kind(r[3:]) != "process"]
    require(not dirty, "uncommitted changes: " + ", ".join(dirty[:6]), "commit them (or remove what doesn't belong) first")


def verify(repo, t, step):
    """Raise unless this step is really finished."""
    from . import check, deltas, review, risk
    from .tree import fits, numstat, size
    d = folder(repo, t["name"])
    if step == "spec":
        filled(d / "spec.md")
        acs = criteria(repo, t)
        require(acs, "spec.md has no acceptance criteria", "write them as: - [ ] AC1 — Given ..., when ..., then ...")
        ids = [a["id"] for a in acs]
        require(len(set(ids)) == len(ids), "two acceptance criteria share a number")
        if len(t["tickets"]) > 1:
            for k in t["tickets"]:
                require(k.get("dropped") or any(k["key"] in a["ticket"] for a in acs), f"no acceptance criterion is tagged with {k['key']}", f"write: - [ ] AC3 ({k['key']}) — ...")
        deltas.check(repo, t)
    elif step == "design":
        text = filled(d / "design.md")
        tests = section(text, "Tests") or section(text, "Test strategy")
        missing = [a["id"] for a in criteria(repo, t) if not re.search(rf"\b{a['id']}\b", tests)]
        require(not missing, f"design.md doesn't say how {natural(missing)} will be tested")
        require(re.search(r"^\s*- \[[ x]\] T\d+", text, re.M), "design.md has no task checklist", "write tasks as: - [ ] T1 — ...")
        require(section(text, "Impact").strip(), "design.md has no impact section: who uses what this changes?")
    elif step == "tests":
        clean_product(repo)
        if not t["notes"].get("tests"):
            changed = [r for r in numstat(repo, repo.merge_base()) if r[3] == "tests"]
            require(changed, "no test file was added or changed", "if there is really nothing to test: sdd step skip tests --why \"...\"")
    elif step == "develop":
        for f in ("design.md", NOTES):
            left = re.findall(r"^\s*- \[ \] (T\d+)", read(d / f, default=""), re.M)
            require(not left, f"{f}: {natural(left)} not ticked")
        clean_product(repo)
        require(numstat(repo, repo.merge_base()), "nothing changed compared with the base branch")
        require(check.is_green(repo), "the check has not passed on this code", "run: sdd check")
        flags, _, _ = risk.scan(repo)
        extra = [f for f in config.FLAGS if f in flags - set(t["risk"])]
        require(not extra, f"the change touches {natural(extra)}, which this task didn't plan for", "run: sdd risk, then sdd task escalate --risk ... --why ...")
        m = size(repo)
        fit, ok = fits(repo.cfg, m, t["route"])
        require(ok, f"{m['files']} files and {m['lines']} product lines are a size {fit} change, over route {t['route']}", f"run: sdd task escalate --size {fit} --why \"...\"")
    elif step == "review":
        todo = review.missing(repo, t)
        require(not todo, "review is not finished: " + "; ".join(todo))
        clean_product(repo)
        require(check.is_green(repo), "the check has not passed on the reviewed code", "run: sdd check")
    elif step == "finish":
        for s in t["order"]:
            require(s == "finish" or t["steps"][s] != "todo", f"step {s} is not done")
        applied, open_deltas = (deltas.parse(read(deltas.delta_file(repo, t))) if deltas.delta_file(repo, t) else (True, []))
        require(applied or not open_deltas, "the requirement deltas are not applied", "run: sdd deltas apply")
        unproven = [a["id"] for a in criteria(repo, t) if a["id"] not in t["ac"]]
        require(not unproven, f"nothing recorded for {natural(unproven)}", "sdd ac prove AC1 --by <test file: name>, or sdd ac open AC1 --why <what a person must check>")
        from . import pr
        pr.parts(repo, t)              # a person can read it
        require((repo.top / ".sdd" / "learnings").is_dir() and any((repo.top / ".sdd" / "learnings").glob(f"*-{t['name']}.json")), "no learnings entry", "run: sdd learn --note \"...\"")


def finish_step(repo, t, step):
    require(step in t["steps"], f"unknown step {step}; steps are {', '.join(STEPS)}")
    require(t["steps"][step] != "skipped", f"this task's route has no {step} step")
    earlier = [s for s in t["order"][:t["order"].index(step)] if t["steps"][s] == "todo"]
    require(not earlier, f"{natural(earlier)} {'comes' if len(earlier) == 1 else 'come'} first", "stop here and say so: whoever runs this task continues with `sdd next`")
    verify(repo, t, step)
    t["steps"][step] = "done"
    if step == "finish":
        t["status"] = "finished"
    if step in ("spec", "design") and t["rounds"].get(step, 0) == 0 and t["mode"] == "manual":
        t["rounds"][step] = 1
    if t["status"] in ("open", "blocked"):
        t["status"] = "in progress"


# ------------------------------------------------------------------ commands

@exclusive
def cmd_task(a):
    repo = Repo()
    if a.action == "new":
        t, path = create(repo, a)
        say(f"task {t['name']}: {t['type']}, size {t['size']}, route {t['route']}, risk {', '.join(t['risk']) or 'none'}")
        say("steps: " + " → ".join(s for s in t["order"] if t["steps"][s] == "todo") + (f"  (reviews: {', '.join(t['reviews'])})" if t["reviews"] else ""))
        say(f"branch: {t['branch']} from {t['base']}")
        say(f"worktree: {path}")
        say(f"notes: {t['worktree']}/{repo.cfg['paths']['features']}/{t['name']}/task.md")
        say("Move the session there now (EnterWorktree with that path), then run: sdd next")
        return 0
    if a.action == "list":
        rows = [(t, p) for t, p in every(repo) if a.all or t["status"] not in ("done", "abandoned")]
        for t, p in rows:
            step = next((s for s in t["order"] if t["steps"][s] == "todo"), "complete")
            say(f"{t['name']}: {t['type']} {t['route']}, {t['status']}, next: {step}, {len(blocking(t))} blocking decision(s)\n    {p}")
        if not rows:
            say("no open tasks")
        return 0
    t = current(repo, a.name)
    if a.action == "show":
        say(summary(t))
        for p in t["prs"]:
            say(f"pull request into {p['target']}: {p['url']}" + (" (draft)" if p.get("draft") else ""))
        return 0
    if a.action == "escalate":
        risk = [r for r in (a.risk or "").split(",") if r]
        bad = [r for r in risk if r not in config.FLAGS]
        require(not bad, f"unknown risk flag {natural(bad)}; use {', '.join(config.FLAGS)}")
        require(a.why, "say what was found: --why \"...\"")
        step = next((s for s in t["order"] if t["steps"][s] == "todo"), "finish")
        reroute(repo, t, step, a.why, a.size, risk)
        left = [s for s in t["order"] if t["steps"][s] == "todo"]
        say(f"route {t['route']}, reviews {', '.join(t['reviews']) or 'none'}, still to do: " + ", ".join(left))
        if left and t["order"].index(left[0]) < t["order"].index(step):
            say(f"{left[0]} now comes before {step}. Commit what builds and stop here; whoever runs this task continues with `sdd next`.")
    elif a.action == "approve":
        alone("approve something")
        require(a.why, "name what was approved: --why \"money: ...\"")
        t["approved"].append(a.why)
        if t["status"] == "blocked":
            t["status"] = "in progress"
        say(f"recorded: a person approved {a.why!r}")
    elif a.action == "block":
        require(a.why, "say what blocks it: --why \"...\"")
        t["status"] = "blocked"
        t["log"].append({"at": now(), "step": "blocked", "what": a.why})
        say("task marked as blocked")
    elif a.action == "drop-ticket":
        k = next((k for k in t["tickets"] if a.ticket and k["key"] in a.ticket), None)
        require(k and a.why, "usage: sdd task drop-ticket --ticket KEY --why \"...\"")
        k["dropped"] = a.why
        say(f"{k['key']} will be listed as not delivered: {a.why}")
    elif a.action == "abandon":
        t["status"] = "abandoned"
        say(f"abandoned. Remove its worktree from the main checkout: git worktree remove {t['worktree']}")
    save(repo, t)
    return 0


@exclusive
def cmd_step(a):
    repo = Repo()
    t = current(repo, a.name)
    if a.action == "skip":
        require(a.why, "say why: --why \"...\"")
        require(a.step in ("tests",), f"{a.step} can't be skipped by hand", "a step that isn't needed is a routing question: sdd task escalate, or --lite when the task is created")
        t["steps"][a.step], t["notes"][a.step] = "skipped", a.why
    elif a.action == "redo":
        t["steps"][a.step] = "todo"
        if a.step in t["rounds"]:
            t["rounds"][a.step] += 1
    else:
        finish_step(repo, t, a.step)
    save(repo, t)
    store.save(repo, f"{a.step} of {t['name']}" + ("" if a.action == "done" else f": {'not needed' if a.action == 'skip' else 'another round'}"), t)
    left = [s for s in t["order"] if t["steps"][s] == "todo"]
    say(f"{a.step}: {t['steps'][a.step]}. " + (f"Next: {left[0]}" if left else "All steps done. Next: sdd pr open"))
    return 0


@exclusive
def cmd_decide(a):
    repo = Repo()
    t = current(repo, a.name)
    if a.resolve:
        alone("settle a decision")
        d = next((d for d in t["decisions"] if d["id"] == a.resolve), None)
        require(d, f"no decision number {a.resolve}")
        d["resolved"], d["settled"] = True, a.decision or "kept as it was"
        say(f"decision {a.resolve} resolved")
    else:
        for field, most in (("question", 200), ("decision", 320)):
            text = getattr(a, field)
            require(text, f"--{field} is required")
            require(len(text) <= most, f"--{field} has {len(text)} characters; {most} is the most a person takes in at a glance", "put the background into --basis or the spec")
        step = a.step or next((s for s in t["order"] if t["steps"][s] == "todo"), "finish")
        block = a.blocking or a.confidence == "low" or not a.basis
        if block:
            from .pr import IDS
            found = sorted(set(IDS.findall(a.question + " " + a.decision)))
            require(not found, f"a person has to answer this without opening a file, and it speaks of {', '.join(found)}", "say it in words; ids and files belong in --basis and --if-wrong")
        old = next((d for d in t["decisions"] if d["id"] == a.replaces), None)
        require(old or not a.replaces, f"no decision number {a.replaces}")
        block = block or bool(old and old["blocking"] and not old.get("resolved"))        # what a person had to confirm still needs one
        d = add_decision(t, step, a.question, a.decision, a.basis, a.confidence, block, a.if_wrong)
        if old:
            old["replaced_by"] = d["id"]
        say(f"decision {d['id']} recorded" + (" as BLOCKING: the pull request stays a draft until a person resolves it" if d["blocking"] else ""))
    save(repo, t)
    return 0


def proof(repo, t, by, ids):
    """Raise unless `by` names a test that exists: `path: name`."""
    from .review import changed_since
    from .tree import classify
    m = re.match(r"\s*(.+?\.\w+)\s*:{1,2}\s*(\S.*?)\s*$", by)
    path, name = (m.group(1), m.group(2)) if m else (by.strip(), "")
    require((repo.top / path).is_file(), f"{path} is not a file in this worktree", "write --by \"<test file>: <name of the test>\"")
    require(classify(repo.cfg)(path) == "tests", f"{path} is not a test file", "if no test can prove it: sdd ac open AC1 --why \"<what a person must check>\"")
    text, last = read(repo.top / path), re.split(r"\s*(?:>|›|::)\s*|(?<=\w)\.(?=\w)", name)[-1].strip("\"'`")
    require(name and (name in text or last and last in text), f"{path} has no test named {name!r}", "copy the name exactly as it stands in the file")
    for i in ids:
        said = next((r for r in reversed(t["review_log"]) if i in (r.get("ac") or {})), None)
        if said and said["ac"][i].get("covered") is False and not changed_since(repo, t, said["head"], tests=True):
            require(False, f"the {said['kind']} review found that no test proves {i} ({said['ac'][i].get('by', '')[:120]}), and no test has changed since", "add one, or sdd ac open " + i + " --why \"...\"")


@exclusive
def cmd_ac(a):
    repo = Repo()
    t = current(repo, a.name)
    acs = criteria(repo, t)
    if a.action == "list":
        for c in acs:
            r = t["ac"].get(c["id"])
            say(f"{c['id']}{' (' + c['ticket'] + ')' if c['ticket'] else ''}: {c['text']}\n    " + (f"{r['status']}: {r['note']}" if r else "nothing recorded"))
        return 0
    ids = [c["id"] for c in acs]
    require(a.ids and all(i in ids for i in a.ids), f"known criteria: {', '.join(ids) or 'none'}")
    if a.action == "prove":
        require(a.by, "name the test: --by \"tests/orders.test.ts: exports csv\"")
        proof(repo, t, a.by, a.ids)
        for i in a.ids:
            t["ac"][i] = {"status": "proven", "note": a.by}
        f = criteria_file(repo, t)
        write(f, re.sub(r"^(\s*-\s*)\[ \](\s*(?:" + "|".join(a.ids) + r")\b)", r"\1[x]\2", read(f), flags=re.M))
    else:
        require(a.why, "say what a person must check: --why \"...\"")
        for i in a.ids:
            t["ac"][i] = {"status": "for a person", "note": a.why}
    save(repo, t)
    say(f"{natural(a.ids)}: {t['ac'][a.ids[0]]['status']}")
    return 0


@exclusive
def cmd_save(a):
    repo = Repo()
    t = current(repo, a.name, required=False)
    say(store.save(repo, a.message, t))
    return 0
