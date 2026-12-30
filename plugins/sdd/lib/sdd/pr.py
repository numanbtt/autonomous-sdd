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
from .core import RULE, Repo, SddError, fetch, git, git_ok, load_json, matcher, natural, read, run, say
from .hosts import ANSWER, NOT_YET
from .tree import fingerprint, fits, show, size, tree_of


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
    need = set(config.route(repo.cfg, t["size"], t["risk"], t["type"], t.get("override"))[2]) - {r["kind"] for r in t["review_log"]} - set(t["reviews"])
    out += [f"the {k} review is missing, and this size and risk need it" for k in sorted(need)]
    out += review.missing(repo, t)
    return out + push_problems(repo, t)


# ------------------------------------------------------------------ text

SEEN = ("in short", "what i need from you", "try it", "what behaves differently", "look closely at", "after merging")
IDS = re.compile(r"\b(?:AC\d+|N?FR-[A-Z]+(?:-\+?\d+)?|D-[A-Z]+-\d+)\b|\b(?:spec|design|task)\.md\b")       # words only this process knows


def words(text):
    return len(re.findall(r"[^\s|*#>`-][^\s|]*", re.sub(r"\|[-:| ]+\|", " ", text)))


def unreadable(own):
    """What would make a person give up on this text: one line for each problem."""
    out, short = [], own.get("in short", "")
    for key, ask in (("in short", "what is different now, and for whom?"), ("what i need from you", "what kind of look does this need?"), ("try it", "how can somebody see it work?")):
        if not own.get(key):
            out.append(f"\"{key.capitalize()}\" is missing: {ask}")
    if words(short) > 70:
        out.append(f"\"In short\" has {words(short)} words; 70 is the most somebody reads before deciding whether to go on")
    if re.match(r"(?i)\W*(?:this (?:pr|pull request|merge request|change|commit|branch|task)|adds?|implements?|introduces?|updates?|refactors?|fixes)\b", short):
        out.append("\"In short\" starts with the code. Start with the people: who can do what now, or what no longer goes wrong for them")
    for key in SEEN[:3]:
        found = sorted(set(IDS.findall(own.get(key, ""))))
        if found:
            out.append(f"\"{key.capitalize()}\" speaks of {', '.join(found[:4])}, which means nothing to somebody who hasn't read the spec. Say it in words")
    if len(re.findall(r"^\s*[-*] ", own.get("look closely at", ""), re.M)) > 4:
        out.append("\"Look closely at\" names more than four places, so none of them stands out")
    total = sum(words(own.get(k, "")) for k in SEEN)
    if total > 220:
        out.append(f"together these parts have {total} words; 220 is the most, because questions and results are added. Cut what nobody would miss")
    return out


def parts(repo, t):
    """(title, {section: text}) from the task's pr.md, once a person can read it."""
    text = re.sub(r"<!--.*?-->", "", task.filled(task.folder(repo, t["name"]) / "pr.md"), flags=re.S)
    m = re.search(r"^title:\s*(.+)$", text, re.M)
    title = m.group(1).strip() if m else ""
    c = repo.cfg["commits"]
    task.require(title and re.search(c["title_pattern"], title), f"pr.md: the title {title!r} isn't written the way this project does it", f"for example: title: {c['title_example']}")
    task.require(len(title) <= 90, f"pr.md: the title has {len(title)} characters; 90 is the most")
    own = {k.strip().lower(): v.strip() for k, v in re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", text, re.M | re.S)}
    bad = unreadable(own)
    task.require(not bad, "pr.md isn't ready for a reader:\n" + "\n".join("  - " + b for b in bad), "sdd guide pr-description says how, with examples")
    return title, own


OURS = ("<!-- generated text, kept up to date: write above or below it -->", "<!-- end of generated text -->")
RULES = {".sdd/config.json": "the rules of the process", ".sdd/baseline.json": "the list of failures that are accepted", ".mcp.json": "the tools an agent may use",
         ".claude/settings.json": "what an agent may do without asking", ".worktreeinclude": "files copied into each task's folder"}


def rule_changes(repo, base):
    """What this task changed about the very rules it was judged by. A person has to see that first."""
    tree = tree_of(repo)                                    # with what isn't committed yet
    names = [n for n in repo.git("diff", "--name-only", "-z", base, tree).split("\0") if n]
    agents = matcher([".claude/hooks/**", ".claude/agents/**", ".claude/skills/**", ".claude/commands/**", ".husky/**", "lefthook.y*ml", ".pre-commit-config.yaml"])
    out = [f"`{n}`: {RULES[n]}" for n in names if n in RULES] + [f"`{n}`: works by itself in later sessions or commits" for n in names if agents(n)]
    out += [f"`{n}`: what every agent is told" for n in names if n.rsplit("/", 1)[-1] in ("CLAUDE.md", "AGENTS.md")]
    cmd = config.command(repo.cfg, "check")

    def scripts(ref, path):
        try:
            return json.loads(show(repo, ref, path) or "{}").get("scripts", {})
        except ValueError:
            return {}
    for path in [n for n in names if n.rsplit("/", 1)[-1] == "package.json"] if re.search(r"\b(?:npm|pnpm|yarn|bun)\b", cmd) else []:
        old, new = scripts(base, path), scripts(tree, path)
        for name in sorted(set(old) | set(new)):
            if old.get(name) != new.get(name) and re.search(rf"(?<![\w:-]){re.escape(re.sub('^(pre|post)', '', name))}(?![\w:-])", cmd):
                out.append(f"`{path}`, script `{name}`: was `{old.get(name, 'not there')}`, is `{new.get(name, 'gone')}`")
    for n in names:
        if not n.endswith("package.json") and (re.search(rf"(?<![\w/.-])(?:\./)?{re.escape(n)}(?![\w/.-])", cmd) or n in ("Makefile", "makefile", "justfile") and re.search(r"\b(?:make|just)\b", cmd)):
            out.append(f"`{n}`: part of the check")
    return out


def private_rules_changed(repo):
    """In private mode a changed rule shows in no diff, and it applies to every later task."""
    was = repo.gitdir / "sdd-base" / config.CONFIG
    return repo.cfg["docs_mode"] == "private" and was.is_file() and load_json(was) != load_json(repo.top / config.CONFIG)


def code(text):
    """Text from outside, shown as it is: `fixes #45` in a ticket's title must not close #45."""
    return "`" + re.sub(r"\s+", " ", str(text)).replace("`", "'").strip() + "`" if re.search(r"#\d|[<@\[]", str(text)) else re.sub(r"\s+", " ", str(text)).strip()


def wrap(body):
    return f"{OURS[0]}\n{body}\n{OURS[1]}"


def blend(now_, body):
    """Our text in place of our earlier text; everything people wrote around it stays."""
    if OURS[0] in now_ and OURS[1] in now_:
        return now_[:now_.index(OURS[0])] + wrap(body) + now_[now_.index(OURS[1]) + len(OURS[1]):]
    return wrap(body)


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(task.cell(c) for c in r) + " |" for r in rows])


LOOKS = {"code": "correctness", "regression": "lost behaviour", "security": "security"}
AREAS = {"auth": "sign-in and permissions", "money": "money", "pii": "personal data", "data": "stored data", "integration": "other systems", "infra": "deployment and settings"}
COUNT = {1: "One", 2: "Two", 3: "Three"}


def many(n, one, more=""):
    return f"{n} {one if n == 1 else more or one + 's'}"


def confidence(repo, t, last):
    """How sure somebody can be, as a few honest lines. What is missing stands there as plainly as what is there."""
    out, known = [], (check.is_green(repo) or {}).get("known_failures") or []
    out.append("The full check passes" + (f", apart from {many(len(known), 'failure')} that `{repo.cfg['repo']['base_branch']}` has too" if known else "") + ".")
    if t["steps"]["tests"] == "skipped" and t["notes"].get("tests"):
        out.append(f"**There are no new tests:** {t['notes']['tests'].rstrip('.')}.")
    kinds = [k for k in LOOKS if any(r["kind"] == k for r in t["review_log"])]
    real = [f for f in t["findings"] if f["severity"] != "low"]
    if kinds:
        ends = {state: sum(f["state"] == state for f in real) for state in ("fixed", "rejected", "deferred")}
        became = natural([f"{n} {'left for later' if k == 'deferred' else k}" for k, n in ends.items() if n])
        out.append(f"{COUNT[len(kinds)]} independent review{'s' if len(kinds) > 1 else ''} ({natural([LOOKS[k] for k in kinds])}) found " + (f"{many(len(real), 'problem')}: {became}." if real else "nothing that had to change."))
    else:
        out.append("Nobody has reviewed this yet: a change this small comes straight to you.")
    if t.get("override") == "lite":
        out.append("**The shortest route was chosen by hand**, so there was no plan and only the reviews that sensitive code demands.")
    if any(e["kind"] == "test" for r in t["review_log"] if r["kind"] != "followup" for e in r["ledger"]):
        out.append("**Existing tests were changed**; the details say which and why.")
    late, n = review.uncovered(repo, t) if t["review_log"] else ([], 0)
    if late:
        out.append(f"**{many(n, 'line')} changed after the last review**, in {', '.join(f'`{p}`' for p in late[:4])}.")
    unsure = risk.scan(repo, repo.merge_base(), "HEAD")[2]
    if unsure:
        out.append("**The scan for sensitive code couldn't decide:** " + "; ".join(u.strip() for u in unsure[:3]))
    if t["approved"]:
        out.append("Approved by a person beforehand: " + "; ".join(t["approved"]))
    out += [f"{e['what'][0].upper()}{e['what'][1:]}" for e in t["log"] if e["step"].startswith("stage ") and last]
    return "\n".join("- " + x for x in out)


def requests(repo, t, own):
    """What the reader has to do: the kind of look, then the questions, then what no test can check."""
    out = [own["what i need from you"]]
    rules = rule_changes(repo, repo.merge_base())
    if rules:
        out.append("**This changes the rules it was checked by. Please look at that first:**\n" + "\n".join("- " + r for r in rules))
    waiting = task.blocking(t)
    if waiting:
        how = "" if repo.cfg["docs_mode"] == "private" else f", or with `/sdd:resume {t['name']}`"
        rows = [f"{i}. **{d['question']}** For now: {d['decision'][0].lower() + d['decision'][1:] if d['decision'][1:2].islower() else d['decision']}" for i, d in enumerate(waiting, 1)]
        out.append(f"**Please decide before this is merged** (here{how}):\n" + "\n".join(rows))
    by_hand = [t["ac"][a["id"]]["note"] for a in task.criteria(repo, t) if t["ac"].get(a["id"], {}).get("status") == "for a person"]
    if t.get("verify_app") and not t["notes"].get("smoke"):
        by_hand.append("Go through the main steps in the running application: nobody has done that yet.")
    if by_hand:
        out.append("**Please check by hand, no test can:**\n" + "\n".join("- [ ] " + x for x in by_hand))
    return "\n\n".join(out)


def details(repo, t, stage):
    """[(summary, text)] for whoever wants to know more. Nobody has to read this."""
    out, acs = [], task.criteria(repo, t)
    if acs:
        rows = [(a["id"], a["text"], ("" if t["ac"].get(a["id"], {}).get("status") == "proven" else "by hand: ") + t["ac"].get(a["id"], {}).get("note", "nothing recorded")) for a in acs]
        proven = sum(t["ac"].get(a["id"], {}).get("status") == "proven" for a in acs)
        out.append((f"What was asked for, and what proves it: {proven} of {len(acs)} by a test", table(("", "Criterion", "Proof"), rows)))
    small = [d for d in task.open_decisions(t) if not d["blocking"]]
    if small:
        out.append((f"{many(len(small), 'smaller decision')} made along the way", table(("Question", "Decided", "Based on", "If wrong, change"), [(d["question"], d["decision"], d["basis"], d["if_wrong"] or "–") for d in small])))
    settled = [d for d in t["decisions"] if d.get("resolved")]
    if settled:
        out.append((f"{many(len(settled), 'question')} a person has settled", "\n".join(f"- {d['question']} → {d['decision']} ({d.get('settled') or 'kept as it was'})" for d in settled)))
    entries = [e for r in t["review_log"] if r["kind"] != "followup" for e in r["ledger"] if e["verdict"] == "intended" or e["kind"] == "test"]
    if entries:
        rows = [f"- `{e['file']}`{' `' + e['function'] + '()`' if e['function'] else ''}: {e['note']}" for e in entries]
        out.append(("Existing code and tests that work differently now", "\n".join(dict.fromkeys(rows))))
    lines = [f"- Check: `{config.command(repo.cfg, 'check')}`"]
    for r in t["review_log"]:
        n = {k: v for k, v in r["counts"].items() if v}
        lines.append(f"- {r['kind'].capitalize()} review: " + (", ".join(f"{v} {k}" for k, v in n.items()) if n else "nothing found"))
    lines += [f"- {f['title']} (`{f['file']}`) → {f['state']}{': ' + f['note'] if f.get('note') else ''}" for f in t["findings"] if f["severity"] != "low"]
    known = (check.is_green(repo) or {}).get("known_failures") or []
    lines += [f"- Fails on `{repo.cfg['repo']['base_branch']}` too: {', '.join(known[:8])}"] if known else []
    out.append(("Checks and reviews", "\n".join(lines)))
    earlier = [f"- {p['target']}: {p['url']}" for p in t["prs"] if p["target"] != stage["target"]]
    if earlier and stage is not repo.cfg["pr_stages"][0]:
        out.append(("Earlier stages", "\n".join(earlier)))
    return out


def compose(repo, t, stage, host, room=0):
    """The title and the description, in the order a reviewer asks: what is different, what do you want from me, how do I
    try it, where can it go wrong, how sure are we. The rest is folded away, or left out where the host allows little text
    (`room`: what people wrote around it)."""
    limit = host.limit - len(wrap("")) - room
    title, own = parts(repo, t)
    last = stage is repo.cfg["pr_stages"][-1]
    delivered = [k for k in t["tickets"] if not k.get("dropped")]
    keys = ", ".join(k["key"] for k in delivered)
    title = stage["title_prefix"] + title + (f" ({keys})" if keys and repo.cfg["commits"].get("ticket_in_title", True) and keys not in title else "")
    m = size(repo)
    facts = [host.reference(k, last) for k in delivered] + [f"{many(m['lines'], 'line')} of code in {many(m['files'], 'file')}" + (f", {many(m['tests'], 'line')} of tests" if m["tests"] else "")]
    facts += ["touches " + natural([AREAS[f] for f in t["risk"]])] if t["risk"] else []
    top = own["in short"] + "\n\n" + " · ".join(facts)
    dropped = [f"- {k['key']} is not in here: {k['dropped']}" for k in t["tickets"] if k.get("dropped")]
    seen = [top + ("\n\n" + "\n".join(dropped) if dropped else ""), "## What I need from you\n" + requests(repo, t, own)]
    seen += [f"## {key[0].upper()}{key[1:]}\n{own[key]}" for key in SEEN[2:] if own.get(key)]
    seen.append("## How sure are we\n" + confidence(repo, t, last))
    where = f"Everything about this change: `{repo.cfg['paths']['features']}/{t['name']}/` on this branch." if repo.cfg["docs_mode"] == "shared" else ""
    foot = "\n\n".join(x for x in (where, own.get("footer", "") or repo.cfg["commits"].get("pr_footer", "")) if x)
    more = details(repo, t, stage)
    fold = (lambda h, b: f"<details>\n<summary>{h}</summary>\n\n{b}\n\n</details>") if host.folds else (lambda h, b: f"### {h}\n{b}")
    while True:                             # details go first when space is short; what a person needs stays
        body = "\n\n".join(seen + [fold(h, b) for h, b in more] + ([foot] if foot else []))
        if len(body) <= limit or not more:
            break
        more.pop()
    if len(body) > limit:
        body = body[:max(200, limit - 60)].rsplit("\n", 1)[0] + "\n\n(Shortened: this host allows little text.)"
    return title, body


# ------------------------------------------------------------------ branches

def push(repo, *args):
    r = run(["git", "push", *args], cwd=repo.top, env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never"), timeout=600)
    if r.returncode != 0:
        text = r.stderr.strip()
        hint = "sign in to git first (sdd doctor shows what is missing)" if re.search(r"(?i)password|authentic|permission|403|denied", text) else ""
        raise SddError(f"git push failed: {text[-800:]}", RULE, hint)


def update_from_base(repo, t):
    """Bring the base branch in when it moved on, so the pull request is judged against today's code. True when it did."""
    remote, base = repo.cfg["repo"]["remote"], repo.base_ref()
    wrong = fetch(repo.top, remote, repo.cfg["repo"]["base_branch"])
    if wrong:
        raise SddError(f"could not fetch {base}: {wrong}", RULE, "check the network and the git sign-in (sdd doctor)")
    if git_ok(["merge-base", "--is-ancestor", base, "HEAD"], repo.top):
        return False
    r = run(["git", "merge", "--ff", "--no-edit", "--quiet", base], cwd=repo.top)
    if r.returncode != 0:
        files = repo.git("diff", "--name-only", "--diff-filter=U", check=False) or ""
        git(["merge", "--abort"], repo.top, check=False)
        raise SddError(f"{base} moved on and conflicts with this branch in: {', '.join(files.split()) or r.stderr.strip()}", RULE,
                       f"git merge --ff {base}, resolve the files, commit, sdd check")
    say(f"merged {base} into {t['branch']}")
    return True


def stage_branch(repo, t, stage):
    """The branch a stage's pull request comes from. For an environment stage: a copy of the work branch that only receives merges."""
    source = stage["source"].replace("{branch}", t["branch"])
    if source == t["branch"]:
        return source
    remote = repo.cfg["repo"]["remote"]
    fetch(repo.top, remote, source)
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
        r = run(["git", "merge", "--ff", "--no-edit", "--quiet", t["branch"]], cwd=tmp)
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
        if confirmed:
            task.alone("confirm a stage")
        if not confirmed:
            raise SddError(f"a person must confirm first: {stage['gate'] or before['target'] + ' is verified'}", RULE, "then add --confirmed \"who said so and what was checked\"")
        t["log"].append({"at": task.now(), "step": f"stage {stage['target']}", "what": f"confirmed: {confirmed}"})
    host = hosts.for_repo(repo)
    if not dry:
        host.account()
    task.clean_product(repo)
    if not dry:                            # what is judged and described below is exactly what will be pushed
        task.save(repo, t)
        store.save(repo, f"{t['name']}, for review", t)
        if private_rules_changed(repo):
            say("NOTE: this task changed .sdd/config.json. Nobody sees that in the pull request, and it applies to every later task here.")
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
        now_title, now_body = host.current(pr)
        theirs = known and known.get("title") and now_title not in (known["title"], NOT_YET + known["title"])
        around = len(blend(now_body, "")) - len(wrap(""))
        body = compose(repo, t, stage, host, around)[1]
        if not theirs and draft and now_title.startswith(NOT_YET):
            title = NOT_YET + title
        pr = dict(host.update(pr, now_title if theirs else title, blend(now_body, body)), updated=True)
        title = now_title if theirs else title
    else:
        pr = host.create(title, wrap(body), source, stage["target"], draft, [k for k in t["tickets"] if not k.get("dropped")])
    record = {"stage": stage["flag"], "target": stage["target"], "source": source, "id": pr["id"], "url": pr["url"], "draft": pr["draft"], "title": title.replace(NOT_YET, "", 1)}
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
    rows = [dict(c, text=c["text"] if ANSWER in c["text"] else re.sub(r"<!--.*?(?:-->|\Z)", "", c["text"], flags=re.S)) for c in host.comments(p)]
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
        task.alone("publish a pull request")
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


