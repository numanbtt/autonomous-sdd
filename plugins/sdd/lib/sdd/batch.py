"""Runs several tasks side by side, each as its own headless Claude Code session in its own worktree.

    sdd batch run .sdd/batches/<id>/plan.json      {"batch": "<id>", "groups": [{"name": "<task>", "worktree": "<absolute path>"}]}

`status.json` next to the plan is rewritten every few seconds with each task's step, latest message, decisions and pull
request. What a session achieved is read from the task's state, not from what the session says about itself. Running the
same plan again skips finished tasks and continues the others where they stopped.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import config, task
from .check import kill_tree
from .core import RULE, Repo, SddError, dump_json, load_json, now, say, which

# A child must start as its own session, so what ties a process to the session that launched it is left out.
KEEP = re.compile(r"^CLAUDE_CODE_(?:OAUTH_TOKEN|USE_\w+|GIT_BASH_PATH|SKIP_\w+_AUTH|MAX_OUTPUT_TOKENS|SUBAGENT_MODEL)$|^CLAUDE_CONFIG_DIR$")
DROP = ("CLAUDECODE", "CLAUDE_CODE_", "CLAUDE_AGENT_SDK", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_PREVIEW")
POLL = float(os.environ.get("SDD_POLL") or 5)  # seconds between two looks at the sessions


def child_env():
    env = {k: v for k, v in os.environ.items() if KEEP.match(k) or not k.startswith(DROP)}
    env["SDD_UNATTENDED"] = "1"                          # such a session can't settle decisions or approve anything
    env["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"] = "0"   # otherwise a headless session stops waiting for its agents after ten minutes
    return env


class Tail:
    """The latest message and activity from a session's log, reading only what is new."""

    def __init__(self, path):
        self.path, self.at, self.rest, self.message, self.activity = path, 0, b"", "", ""

    def poll(self):
        try:
            with open(self.path, "rb") as fh:
                fh.seek(self.at)
                chunk = fh.read()
                self.at = fh.tell()
        except OSError:
            return
        lines = (self.rest + chunk).split(b"\n")
        self.rest = lines.pop()
        for raw in lines:
            try:
                ev = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            for c in ((ev.get("message") or {}).get("content") or []) if ev.get("type") == "assistant" else []:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "text" and c.get("text", "").strip() and not ev.get("parent_tool_use_id"):
                    self.message = next(x for x in c["text"].split("\n") if x.strip()).strip()[:160]
                elif c.get("type") == "tool_use":
                    i = c.get("input") or {}
                    what = str(i.get("description") or i.get("command") or i.get("file_path") or "").split("\n")[0]
                    self.activity = f"{c.get('name')}: {what[:100]}".rstrip(": ")


def state(worktree, name):
    try:
        repo = Repo(worktree)
        return task.load(repo, name)
    except SddError:
        return None


def progress(group, name, tail):
    t = state(group["worktree"], name)
    if not t:
        return None
    step = next((s for s in t["order"] if t["steps"][s] == "todo"), "complete")
    changed = step != group["progress"].get("step")
    group["progress"].update(step=step, steps=t["steps"], decisions=len(t["decisions"]), blocking=len(task.blocking(t)), pr=t["prs"][-1]["url"] if t["prs"] else None, updated=now())
    if changed:
        group["progress"]["step_since"] = now()
    if tail:
        tail.poll()
        group["progress"].update(message=tail.message, activity=tail.activity)
    return step if changed else None


def outcome(group, name, code, tail):
    """(state, detail) from what the task's own files say."""
    t = state(group["worktree"], name)
    if t and t["prs"]:
        p = t["prs"][-1]
        dropped = [k["key"] for k in t["tickets"] if k.get("dropped")]
        return "done", p["url"] + (" (draft)" if p["draft"] else "") + (f"; not delivered: {', '.join(dropped)}" if dropped else "")
    if t and t["status"] == "blocked":
        return "blocked", next((e["what"] for e in reversed(t["log"]) if e["step"] == "blocked"), "waits for a person")
    return "failed", f"the session ended (exit {code}) without a pull request. Last message: {tail.message or 'none'}"


def run_plan(a):
    plan_path = Path(a.plan).resolve()
    plan = load_json(plan_path)
    batch, groups = str(plan.get("batch") or ""), plan.get("groups") or []
    if not re.fullmatch(r"[\w.-]+", batch) or not groups:
        raise SddError("the plan needs a batch id and at least one group")
    repo = Repo()
    cfg = config.defaults()["autopilot"]["batch"] if not config.exists(repo) else repo.cfg["autopilot"]["batch"]
    parallel, timeout, mode = a.parallel or cfg["max_parallel"], (a.timeout_min or cfg["timeout_min"]) * 60, a.permission_mode or cfg["permission_mode"]
    claude = os.environ.get("SDD_CLAUDE") or which("claude")
    if not claude:
        raise SddError("the claude command is not on PATH", hint="install Claude Code's command-line version, or set SDD_CLAUDE to its full path")
    status_path = plan_path.parent / "status.json"
    status = load_json(status_path, default={"batch": batch, "groups": {}})
    status.update(batch=batch, parallel=parallel, started=status.get("started") or now(), ended=None)
    queue = []
    for g in groups:
        name = g["name"]
        t = state(g["worktree"], name)
        if not t:
            raise SddError(f"{name}: no task state in {g['worktree']}")
        old = status["groups"].get(name, {})
        if old.get("state") == "done":
            say(f"skip   {name}: already done")
            continue
        sid, n = str(uuid.uuid4()), len(old.get("attempts", [])) + 1
        log = plan_path.parent / f"{name}.{n}.log"
        cmd = [claude, "-p", f"/sdd:autopilot {name} --unattended", "--permission-mode", mode, "--session-id", sid, "-n", f"batch {batch}: {name}", "--output-format", "stream-json", "--verbose"]
        if os.environ.get("SDD_PLUGIN_DIR"):
            cmd += ["--plugin-dir", os.environ["SDD_PLUGIN_DIR"]]
        status["groups"][name] = {"tickets": [k["key"] for k in t["tickets"]], "worktree": g["worktree"], "branch": t["branch"], "state": "queued", "session_id": sid, "log": str(log),
                                  "resume": f'cd "{g["worktree"]}" && claude --resume {sid}', "started": None, "ended": None, "detail": "", "attempts": old.get("attempts", []), "progress": {}}
        progress(status["groups"][name], name, None)
        queue.append((name, cmd, g["worktree"], log))
    if a.dry_run:
        for name, cmd, cwd, _ in queue:
            say(f"[{cwd}] " + subprocess.list2cmdline(cmd))
        return 0
    dump_json(status_path, status)
    for name, *_ in queue:
        say(f"queued {name}: take over with  {status['groups'][name]['resume']}")
    sys.stdout.flush()
    running = {}
    try:
        while queue or running:
            while queue and len(running) < parallel:
                name, cmd, cwd, log = queue.pop(0)
                fh = open(log, "wb")
                kw = {} if os.name == "nt" else {"start_new_session": True}
                proc = subprocess.Popen(cmd, cwd=cwd, env=child_env(), stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT, **kw)
                running[name] = (proc, time.monotonic(), fh, Tail(log))
                status["groups"][name].update(state="running", started=now())
                say(f"start  {name}")
            time.sleep(POLL)
            for name, (proc, t0, fh, tail) in list(running.items()):
                group = status["groups"][name]
                step = progress(group, name, tail)
                if step:
                    say(f"step   {name}: {step}")
                late = time.monotonic() - t0 > timeout
                if proc.poll() is None and not late:
                    continue
                if proc.poll() is None:
                    kill_tree(proc)
                fh.close()
                del running[name]
                progress(group, name, tail)
                result, detail = outcome(group, name, proc.returncode, tail)
                if late and result == "failed":
                    detail = f"stopped after {timeout // 60} minutes. {detail}"
                group.update(state=result, detail=detail, ended=now())
                group["attempts"].append({"session_id": group["session_id"], "log": group["log"], "state": result, "detail": detail, "ended": group["ended"]})
                say(f"end    {name}: {result.upper()} {detail}")
            sys.stdout.flush()
            try:
                dump_json(status_path, status)
            except OSError:              # only the display; the next round writes it again
                pass
    finally:
        for proc, _, fh, _ in running.values():
            kill_tree(proc)
            fh.close()
    status["ended"] = now()
    dump_json(status_path, status)
    states = [status["groups"][g["name"]]["state"] for g in groups]
    say("batch: " + ", ".join(f"{g['name']}={s}" for g, s in zip(groups, states)))
    return 0 if all(s == "done" for s in states) else RULE


def cmd_batch(a):
    if a.action == "run":
        return run_plan(a)
    repo = Repo()
    found = sorted((repo.main / ".sdd" / "batches").glob("*/status.json"), key=lambda p: p.stat().st_mtime)
    if not found:
        say("no batch has run here")
        return 0
    s = load_json(found[-1])
    say(f"batch {s['batch']}: " + ("finished " + s["ended"] if s.get("ended") else "running"))
    for name, g in s["groups"].items():
        p = g["progress"]
        say(f"  {name} ({', '.join(g['tickets'])}): {g['state']}" + (f", {p.get('step')}" if g["state"] == "running" else "") + (f": {g['detail']}" if g["detail"] else f" — {p.get('message', '')}"))
        if g["state"] in ("blocked", "failed"):
            say(f"      take over: {g['resume']}")
    return 0


