"""`sdd next`: what a task needs now.

The order of the steps, what may run side by side and when to stop are decided here, not by whoever is orchestrating. An
orchestrator only has to do what this prints and call it again.
"""
from __future__ import annotations

from . import check, review, task
from .core import Repo, natural, say

RUNNER, TESTS = "sdd:step-runner", "sdd:test-author"
REVIEWERS = {"code": "sdd:code-reviewer", "regression": "sdd:regression-reviewer", "security": "sdd:security-reviewer", "followup": "sdd:code-reviewer"}
KIND_OF_WORK = {"spec": "plan", "design": "plan", "tests": "tests", "develop": "code", "fix": "code", "finish": "finish"}


def agent(repo, t, who, work, prompt):
    model = repo.cfg["models"].get(work) or ""
    where = f"Task {t['name']}. Work only in {repo.top} (branch {t['branch']}). "
    return {"agent": who, "model": model, "prompt": where + prompt}


def runner(repo, t, step, extra=""):
    return agent(repo, t, RUNNER, KIND_OF_WORK[step], f"Run `sdd guide {'review/fix' if step == 'fix' else step}` there and follow it to the end. {extra}".strip())


def upcoming(repo, t):
    """{state, step, agents, then}: agents run side by side in one message; `then` is what to do when they are back."""
    if t["status"] == "blocked":
        why = next((e["what"] for e in reversed(t["log"]) if e["step"] == "blocked"), "see task.md")
        return {"state": "blocked", "step": "", "agents": [], "then": f"This task waits for a person: {why}"}
    step = next((s for s in t["order"] if t["steps"][s] == "todo"), None)
    if step is None:
        if review.missing(repo, t):            # code changed after everything was done: reviewers' comments, answered decisions
            return reviewing(repo, t, "review")
        if not check.is_green(repo):
            return {"state": "check", "step": "", "agents": [], "then": "The code changed since the last full check. Run: sdd check. When it is green: sdd next. When it stays red: sdd step redo develop, then sdd next"}
        if not t["prs"]:
            return {"state": "open-pr", "step": "", "agents": [], "then": "Every step is done. Open the pull request yourself, in this conversation: sdd pr open"}
        stages = repo.cfg["pr_stages"]
        left = [s for s in stages if not any(p["target"] == s["target"] for p in t["prs"])]
        if left:
            s = left[0]
            return {"state": "stage", "step": "", "agents": [], "then": f"Next stage: {s['target']}. A person confirms first: {s['gate'] or 'the previous stage is verified'}. Then: sdd pr open --stage {s['flag'].lstrip('-')} --confirmed \"...\""}
        return {"state": "done", "step": "", "agents": [], "then": "The pull request is open. After review comments: fix, `sdd check`, then `sdd pr open` again updates it."}
    if t["steps"]["spec"] == "skipped" and t["route"] != "XS" and step in ("tests", "develop") and not task.criteria(repo, t):
        notes = f"{repo.cfg['paths']['features']}/{t['name']}/task.md"
        return {"state": "criteria", "step": step, "agents": [], "then": f"This route has no spec, so write the acceptance criteria in {notes} yourself: the Brief, Why this route, Scope notes, "
                "3 to 6 testable criteria, and the requirement deltas (`sdd guide task` says how). Then: sdd deltas check, sdd save -m \"open task " + t["name"] + "\", sdd next"}
    if step == "tests":
        return {"state": "run", "step": step, "agents": [agent(repo, t, TESTS, "tests", tests_brief(repo, t))],
                "then": "When it is back, commit its files with git (`test(<scope>): ...`), then run: sdd step done tests, then sdd next. "
                        "If it reports that nothing can be tested: sdd step skip tests --why \"<its reason>\""}
    if step == "review":
        return reviewing(repo, t, step)
    return {"state": "run", "step": step, "agents": [runner(repo, t, step)], "then": "When it is back, run: sdd next"}


def reviewing(repo, t, step):
    """Which reviewers, which fixes, or another look."""
    done = {r["kind"] for r in t["review_log"]}
    waiting = [k for k in t["reviews"] if k not in done]
    if waiting:
        agents = [agent(repo, t, REVIEWERS[k], "review", f"Run `sdd review brief --kind {k}` there, do that review, and submit it as the brief says.") for k in waiting]
        return {"state": "run", "step": step, "agents": agents, "then": "When all are back, run: sdd next"}
    if any(f["state"] == "open" for f in t["findings"]):
        return {"state": "run", "step": step, "agents": [runner(repo, t, "fix")], "then": "When it is back, run: sdd next"}
    if review.missing(repo, t):
        a = agent(repo, t, REVIEWERS["followup"], "review", "Code changed after the review. Run `sdd review brief --kind followup` there, do that review, and submit it as the brief says.")
        return {"state": "run", "step": step, "agents": [a], "then": "When it is back, run: sdd next"}
    return {"state": "close", "step": step, "agents": [], "then": "Every review is in and every finding has an outcome. Run: sdd step done review, then sdd next"}


def tests_brief(repo, t):
    """The test author has no shell, so everything it needs is in its prompt."""
    d = f"{repo.cfg['paths']['features']}/{t['name']}"
    docs = [f for f in ("spec.md", "design.md", "task.md") if (repo.top / d / f).is_file()]
    acs = "\n".join(f"  {a['id']}: {a['text']}" for a in task.criteria(repo, t))
    kind = {"bug": "This is a bug: the first test must reproduce it and fail on today's code for that reason.",
            "refactor": "This is a refactor: the tests pin down today's behaviour and must pass on today's code as well."}.get(t["type"], "The code does not exist yet: the tests define how it is called.")
    return (f"Write the tests for these acceptance criteria before the code is written.\n{acs}\n{kind}\n"
            f"Read {natural(d + '/' + f for f in docs)}, the Tests section of {repo.cfg['paths']['precedent']}, and one existing test for its style. "
            "Do not read the implementation beyond the signatures you need to call.")


def cmd_next(a):
    repo = Repo()
    t = task.current(repo, a.name)
    n = upcoming(repo, t)
    say(f"task {t['name']} · route {t['route']} · {t['mode']} · " + (f"step {n['step']}" if n["step"] else n["state"]))
    if n["agents"] and t["mode"] == "manual" and not a.agents:
        say(f"Run: /sdd:{'develop' if n['step'] == 'tests' else n['step']}")
        return 0
    if n["agents"]:
        many = len(n["agents"])
        say("Launch this agent:" if many == 1 else f"Launch these {many} agents in ONE message, so they run side by side:")
        for x in n["agents"]:
            say(f"\n  agent type: {x['agent']}" + (f"\n  model: {x['model']}" if x["model"] else "") + "\n  prompt: " + x["prompt"].replace("\n", "\n    "))
        say()
    say(n["then"])
    return 0
