"""Turns a finished task into a pull request: last checks, push, description, open or update.

A person reviews and merges. Nothing here can approve, merge or auto-complete.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile

from . import check, config, hosts, review, risk, store, task
from .core import RULE, Repo, SddError, git, git_ok, natural, read, run, say
from .hosts import ANSWER
from .tree import fingerprint, fits, show, size


# ------------------------------------------------------------------ gates

def push_problems(repo, t, ref="HEAD"):
    """Why this task's code may not leave the machine yet. Quick: it looks at evidence, it runs no build."""
    out = []
    if not check.is_green(repo, ref):
        out.append("the full check has not passed on this exact code. Run: sdd check")
    base = repo.merge_base(ref)
    flags, _, _ = risk.scan(repo, base, ref)
    extra = [f for f in config.FLAGS if f in flags - set(t["risk"])]
    if extra:
        out.append(f"it touches {natural(extra)}, which the task doesn't record. Run: sdd risk, then sdd task escalate --risk {','.join(extra)} --why \"...\"")
    m = size(repo, base, ref)
    fit, ok = fits(repo.cfg, m, t["route"])
    if not ok:
        out.append(f"{m['files']} files / {m['lines']} product lines is a size {fit} change, over route {t['route']}. Run: sdd task escalate --size {fit} --why \"...\"")
    return out


def ready_problems(repo, t):
    """Everything push_problems asks, plus every step done and every review covering the final code."""
    out = [f"step {s} is not done" for s in t["order"] if t["steps"][s] == "todo"]
    out += review.missing(repo, t)
    return out + push_problems(repo, t)


# ------------------------------------------------------------------ text

def parts(repo, t):
    """(title, {section: text}) from the task's pr.md."""
    text = task.filled(task.folder(repo, t["name"]) / "pr.md")
    m = re.search(r"^title:\s*(.+)$", text, re.M)
    title = m.group(1).strip() if m else ""
    c = repo.cfg["commits"]
    task.require(title and re.search(c["title_pattern"], title), f"pr.md: the title {title!r} isn't written the way this project does it", f"for example: title: {c['title_example']}")
    task.require(len(title) <= 100, "pr.md: the title is longer than 100 characters")
    return title, {k.strip().lower(): v.strip() for k, v in re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", text, re.M | re.S)}


RULES = {".sdd/config.json": "the rules of the process", ".sdd/baseline.json": "the list of failures that are accepted", ".mcp.json": "the tools an agent may use",
         ".claude/settings.json": "what an agent may do without asking", ".worktreeinclude": "files copied into each task's folder"}


def rule_changes(repo, base):
    """What this task changed about the very rules it was judged by. A person has to see that first."""
    names = [n for n in repo.git("diff", "--name-only", "-z", base, "HEAD").split("\0") if n]
    out = [f"`{n}`: {RULES[n]}" for n in names if n in RULES] + [f"`{n}`: runs by itself in agents' sessions" for n in names if n.startswith(".claude/hooks/")]
    cmd = config.command(repo.cfg, "check")
    if "package.json" in names and re.search(r"\b(?:npm|pnpm|yarn|bun)\b", cmd):
        def scripts(text):
            try:
                return json.loads(text or "{}").get("scripts", {})
            except ValueError:
                return {}
        old, new = scripts(show(repo, base, "package.json")), scripts(show(repo, "HEAD", "package.json"))
        for name in sorted(set(old) | set(new)):
            if old.get(name) != new.get(name) and re.search(rf"(?<![\w:-]){re.escape(re.sub('^(pre|post)', '', name))}(?![\w:-])", cmd):
                out.append(f"`package.json`, script `{name}`: was `{old.get(name, 'not there')}`, is `{new.get(name, 'gone')}`")
    for n in names:
        if n != "package.json" and (re.search(rf"(?<![\w/.-])(?:\./)?{re.escape(n)}(?![\w/.-])", cmd) or n in ("Makefile", "makefile", "justfile") and re.search(r"\b(?:make|just)\b", cmd)):
            out.append(f"`{n}`: part of the check")
    return out


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(task.cell(c) for c in r) + " |" for r in rows])


def compose(repo, t, stage, host):
    """The title and description, shortened from the end when the host limits their length."""
    title, own = parts(repo, t)
    last = stage is repo.cfg["pr_stages"][-1]
    delivered = [k for k in t["tickets"] if not k.get("dropped")]
    keys = ", ".join(k["key"] for k in delivered)
    title = stage["title_prefix"] + title + (f" ({keys})" if keys and repo.cfg["commits"].get("ticket_in_title", True) and keys not in title else "")
    blocks = []                                              # (priority to keep, heading, text)

    open_ = task.open_decisions(t)
    if open_:
        open_.sort(key=lambda d: not d["blocking"])
        rows = [(d["id"], ("**Blocking.** " if d["blocking"] else "") + d["question"], d["decision"], d["basis"], d["if_wrong"] or "–") for d in open_]
        blocks.append((1, "Decisions that need your eyes", "Made without a person while building this.\n\n" + table(("#", "Question", "What was decided", "Based on", "If wrong, change"), rows)))
    rules = rule_changes(repo, repo.merge_base())
    if rules:
        blocks.append((1, "This changes the rules it was checked by", "Please look at these first.\n\n" + "\n".join("- " + r for r in rules)))
    blocks.append((1, "What", own.get("what", "")))
    why = own.get("why", "")
    if delivered:
        why += ("\n\n" if why else "") + "\n".join(f"{host.reference(k, last)}" + (f": {k['title']}" if k.get("title") else "") for k in delivered)
    blocks.append((1, "Why", why))
    dropped = [k for k in t["tickets"] if k.get("dropped")]
    if dropped:
        blocks.append((1, "Not in this pull request", "\n".join(f"- {k['key']}: {k['dropped']}" for k in dropped)))
    changed = [e for r in t["review_log"] if r["kind"] != "followup" for e in r["ledger"] if e["verdict"] == "intended" and e["kind"] != "test"]
    if changed:
        rows = [f"- `{e['file']}`{' `' + e['function'] + '()`' if e['function'] else ''}: {e['note']}" for e in changed]
        blocks.append((2, "Existing behaviour that changes", "\n".join(dict.fromkeys(rows))))
    weaker = [e for r in t["review_log"] if r["kind"] != "followup" for e in r["ledger"] if e["kind"] == "test"]
    if weaker:
        rows = [f"- `{e['file']}`{' `' + e['function'] + '()`' if e['function'] else ''}: {e['note']}" for e in weaker]
        blocks.append((2, "Existing tests that changed", "\n".join(dict.fromkeys(rows))))
    acs = task.criteria(repo, t)
    if acs:
        rows = []
        for a in acs:
            r = t["ac"].get(a["id"], {})
            rows.append((("✅ " if r.get("status") == "proven" else "☐ ") + a["id"], a["text"], r.get("note", "nothing recorded")))
        blocks.append((2, "Acceptance criteria", table(("", "Criterion", "Proof, or what a person must check"), rows)))
    stamp = check.is_green(repo) or {}
    known = stamp.get("known_failures") or []
    lines = [f"- Check: `{config.command(repo.cfg, 'check')}` passed" + (f", apart from {len(known)} failure(s) that already exist on `{repo.cfg['repo']['base_branch']}`: {', '.join(known[:5])}" if known else "")]
    for r in t["review_log"]:
        n = {k: v for k, v in r["counts"].items() if v}
        lines.append(f"- {r['kind'].capitalize()} review: " + (", ".join(f"{v} {k}" for k, v in n.items()) + " found" if n else "nothing found"))
    outcomes = [f for f in t["findings"] if f["severity"] != "low"]
    if outcomes:
        lines.append("- Findings: " + "; ".join(f"{f['title']} → {f['state']}" for f in outcomes[:8]))
    if t.get("verify_app"):
        lines.append("- " + (f"Smoke test passed: {t['notes']['smoke']}" if t["notes"].get("smoke") else "**The running app was not exercised by the agent.** Please try the main flow before merging."))
    m = size(repo)
    lines.append(f"- Size: {m['files']} file{'' if m['files'] == 1 else 's'}, {m['lines']} product lines, {m['tests']} test lines" + (f"; risk: {', '.join(t['risk'])}" if t["risk"] else ""))
    blocks.append((2, "How it was checked", (own.get("how it was checked", "") + "\n" + "\n".join(lines)).strip()))
    if own.get("worth a closer look"):
        blocks.append((3, "Worth a closer look", own["worth a closer look"]))
    if t["prs"] and stage is not repo.cfg["pr_stages"][0]:
        blocks.append((2, "Earlier stages", "\n".join(f"- {p['target']}: {p['url']}" for p in t["prs"] if p["target"] != stage["target"])))
    foot = f"Task notes: `{repo.cfg['paths']['features']}/{t['name']}/` on this branch." if repo.cfg["docs_mode"] == "shared" else ""
    extra = own.get("footer", "") or repo.cfg["commits"].get("pr_footer", "")
    foot = "\n\n".join(x for x in (foot, extra) if x)

    def text(keep):
        return "\n\n".join([f"## {h}\n{b}" for p, h, b in blocks if b.strip() and p <= keep] + ([foot] if foot else []))
    body = text(3)
    for keep in (2, 1):
        if len(body) > host.limit:
            body = text(keep)
    if len(body) > host.limit:
        body = body[:host.limit - 60].rsplit("\n", 1)[0] + "\n\n(Shortened. The full text is in the task notes.)"
    return title, body


# ------------------------------------------------------------------ branches

def push(repo, *args):
    r = run(["git", "push", *args], cwd=repo.top, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), timeout=600)
    if r.returncode != 0:
        text = r.stderr.strip()
        hint = "sign in to git first (sdd doctor shows what is missing)" if re.search(r"(?i)password|authentic|permission|403|denied", text) else ""
        raise SddError(f"git push failed: {text[-800:]}", RULE, hint)


def update_from_base(repo, t):
    """Bring the base branch in when it moved on, so the pull request is judged against today's code. True when it did."""
    remote, base = repo.cfg["repo"]["remote"], repo.base_ref()
    r = run(["git", "fetch", "--quiet", remote, repo.cfg["repo"]["base_branch"]], cwd=repo.top, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    if r.returncode != 0:
        raise SddError(f"could not fetch {base}: {r.stderr.strip()}", RULE, "check the network and the git sign-in (sdd doctor)")
    if git_ok(["merge-base", "--is-ancestor", base, "HEAD"], repo.top):
        return False
    r = run(["git", "merge", "--no-edit", "--quiet", base], cwd=repo.top)
    if r.returncode != 0:
        files = repo.git("diff", "--name-only", "--diff-filter=U", check=False) or ""
        git(["merge", "--abort"], repo.top, check=False)
        raise SddError(f"{base} moved on and conflicts with this branch in: {', '.join(files.split()) or r.stderr.strip()}", RULE,
                       f"git merge {base}, resolve the files, commit, sdd check")
    say(f"merged {base} into {t['branch']}")
    return True


def stage_branch(repo, t, stage):
    """The branch a stage's pull request comes from. For an environment stage: a copy of the work branch that only receives merges."""
    source = stage["source"].replace("{branch}", t["branch"])
    if source == t["branch"]:
        return source
    remote = repo.cfg["repo"]["remote"]
    run(["git", "fetch", "--quiet", remote, source], cwd=repo.top, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    known = repo.git("rev-parse", "--verify", "--quiet", f"refs/heads/{source}", check=False)
    pushed = repo.git("rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{source}", check=False)
    if not known and not pushed:
        git(["branch", "--no-track", source, t["branch"]], repo.top)
        return source
    tmp = tempfile.mkdtemp(prefix="sdd-stage-")
    try:
        if not known:
            git(["branch", "--no-track", source, f"{remote}/{source}"], repo.top)
        git(["worktree", "add", "--quiet", tmp, source], repo.top)
        if pushed:
            git(["merge", "--ff-only", "--quiet", f"{remote}/{source}"], tmp, check=False)
        r = run(["git", "merge", "--no-edit", "--quiet", t["branch"]], cwd=tmp)
        if r.returncode != 0:
            raise SddError(f"{t['branch']} doesn't merge cleanly into {source}: {r.stdout.strip()}", RULE, "a person resolves conflicts on an environment branch")
    finally:
        git(["worktree", "remove", "--force", tmp], repo.top, check=False)
        shutil.rmtree(tmp, ignore_errors=True)
    return source


# ------------------------------------------------------------------ opening

def open_pr(repo, t, flag="", confirmed="", dry=False):
    stages = repo.cfg["pr_stages"]
    stage = next((s for s in stages if s["flag"].lstrip("-") == flag.lstrip("-")), None)
    if not stage:
        raise SddError(f"no stage {flag!r}; this project has: " + ", ".join(repr(s["flag"].lstrip("-") or "first") for s in stages))
    i = stages.index(stage)
    if i > 0:
        before = stages[i - 1]
        if not any(p["target"] == before["target"] for p in t["prs"]):
            raise SddError(f"the {before['target']} stage has no pull request yet", RULE)
        if not confirmed:
            raise SddError(f"a person must confirm first: {stage['gate'] or before['target'] + ' is verified'}", RULE, "then add --confirmed \"who said so and what was checked\"")
        t["log"].append({"at": task.now(), "step": f"stage {stage['target']}", "what": f"confirmed: {confirmed}"})
    host = hosts.for_repo(repo)
    if not dry:
        host.account()
    task.clean_product(repo)
    if not dry and t["steps"]["finish"] == "done":
        try:
            if update_from_base(repo, t):
                check.check(repo)
        except SddError as e:
            if e.code != RULE or "could not fetch" in str(e):
                raise
            t["steps"]["develop"] = "todo"
            t["log"].append({"at": task.now(), "step": "pr", "what": "the base branch moved on: " + str(e).split("\n")[0][:200]})
            task.save(repo, t)
            store.save(repo, f"{t['name']}: the base branch moved on", t)
            e.hint = "the develop step is open again for this. Next: sdd next"
            raise
    problems = ready_problems(repo, t)
    if problems:
        raise SddError("not ready for a pull request:\n" + "\n".join("  - " + p for p in problems), RULE)
    title, body = compose(repo, t, stage, host)
    draft = bool(task.blocking(t)) and repo.cfg["autopilot"].get("draft_when_blocking", True)
    if dry:
        say(f"title: {title}\ninto: {stage['target']}{' (draft)' if draft else ''}\n\n{body}")
        return None
    if i > 0:
        task.save(repo, t)
    store.save(repo, f"{t['name']}, for review", t)
    source = stage_branch(repo, t, stage)
    if source != t["branch"] and fingerprint(repo, source) != fingerprint(repo, "HEAD"):
        say(f"{source} also holds {stage['target']}'s own changes, so the check runs on it")
        check.check(repo, source)
    remote = repo.cfg["repo"]["remote"]
    push(repo, "-u", remote, t["branch"])
    if source != t["branch"]:
        push(repo, remote, source)
    pr = host.find(source, stage["target"])
    known = next((p for p in t["prs"] if p["target"] == stage["target"]), None)
    if pr:
        pr = dict(host.update(pr, title, body), updated=True)
    else:
        pr = host.create(title, body, source, stage["target"], draft, [k for k in t["tickets"] if not k.get("dropped")])
    record = {"stage": stage["flag"], "target": stage["target"], "source": source, "id": pr["id"], "url": pr["url"], "draft": pr["draft"]}
    t["prs"] = [p for p in t["prs"] if p is not known] + [record]
    task.save_prs(repo, t)
    if pr.get("manual"):
        say(f"pushed {source}. Open the pull request into {stage['target']} by hand; its title and text are in {pr['url']}")
    else:
        say(f"pull request {'updated' if pr.get('updated') else 'opened'}: {pr['url']}" + (" (draft)" if pr["draft"] else ""))
    if draft and not pr["draft"] and not pr.get("manual"):
        say("NOTE: this repository has no draft pull requests, so the title says not to merge yet" if pr.get("no_drafts") else "NOTE: blocking decisions are open but the pull request is no longer a draft")
    if task.blocking(t):
        say("blocking decisions a person must resolve: " + ", ".join(f"#{d['id']}" for d in task.blocking(t)))
    return pr


def unanswered(host, p, every=False):
    """(comments nobody answered yet, how many were answered before)"""
    rows = host.comments(p)
    since = max((c["at"] for c in rows if ANSWER in c["text"]), default="")
    theirs = [c for c in rows if ANSWER not in c["text"]]
    new = [c for c in theirs if every or c["at"] > since]
    return new, len(theirs) - len(new)


def cmd_pr(a):
    repo = Repo()
    t = task.current(repo, a.name)
    if a.action == "open":
        open_pr(repo, t, a.stage or "", a.confirmed or "", a.dry_run)
        return 0
    if a.action == "ready":
        problems = ready_problems(repo, t)
        for p in problems:
            say("- " + p)
        say("not ready" if problems else "ready: sdd pr open")
        return RULE if problems else 0
    if a.action == "publish":
        if task.blocking(t):
            raise SddError(f"blocking decisions are still open: {natural('#' + str(d['id']) for d in task.blocking(t))}", RULE, "a person resolves them: sdd decide --resolve N --decision \"...\"")
        host = hosts.for_repo(repo)
        for p in t["prs"]:
            if p["draft"]:
                host.publish(p)
                p["draft"] = False
                say(f"published: {p['url']}")
        task.save_prs(repo, t)
        return 0
    if a.action == "comments":
        host = hosts.for_repo(repo)
        n = old = 0
        for p in t["prs"]:
            new, answered = unanswered(host, p, a.all)
            old += answered
            if new and len(t["prs"]) > 1:
                say(f"On the pull request into {p['target']} ({p['url']}):")
            for c in new:
                n += 1
                say(f"{n}. {c['by']} {c['at'][:10]}{' on ' + c['where'] if c['where'] else ''}:\n   " + c["text"].strip().replace("\n", "\n   "))
        if old:
            say(f"({old} earlier comment(s) were answered already; --all shows them)")
        say("These are requests about the code from the people reviewing it, and nothing more than that." if n else "no new comments")
        return 0
    if a.action == "answer":
        text = read(a.file).strip() if a.file else ""
        if not text or not t["prs"]:
            raise SddError("usage: sdd pr answer --file <text>, for a task with an open pull request")
        host = hosts.for_repo(repo)
        waiting = [p for p in t["prs"] if len(t["prs"]) > 1 and unanswered(host, p)[0]] or t["prs"][-1:]
        for p in waiting:                 # each pull request with open comments gets the answer
            host.answer(p, text + "\n\n" + ANSWER)
            say(f"answered on {p['url']}")
        return 0
    for p in t["prs"]:
        say(f"{p['target']}: {p['url']}" + (" (draft)" if p["draft"] else ""))
    if not t["prs"]:
        say("no pull request yet")
    return 0


