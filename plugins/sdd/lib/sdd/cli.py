"""The `sdd` command: one entry point for everything the process does by rule."""
from __future__ import annotations

import argparse
import signal
import sys

from . import VERSION
from .core import SddError


def build():
    ap = argparse.ArgumentParser(prog="sdd", description="Spec-driven development: the parts a rule can decide.", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="Exit codes: 0 yes/done, 1 the rule says no, 2 usage or configuration, 10 optional part unavailable")
    ap.add_argument("--version", action="version", version=f"sdd {VERSION}")
    sub = ap.add_subparsers(dest="command", metavar="command")

    def cmd(name, module, func, text):
        p = sub.add_parser(name, help=text, description=text)
        p.set_defaults(module=module, func=func)
        return p
    named = lambda p: p.add_argument("--name", help="the task; default: the one whose worktree this is")  # noqa: E731

    p = cmd("doctor", "doctor", "cmd_doctor", "is this machine and repository ready?")
    p.add_argument("--offline", action="store_true", help="skip everything that needs the network")
    p = cmd("connect", "accounts", "cmd_connect", "the sign-in command for gh, az or glab")
    p.add_argument("tool", choices=("gh", "az", "glab"))
    p.add_argument("--isolate", action="store_true", help="give this repository its own sign-in")
    p.add_argument("--host", help="host name of a self-hosted server")
    cmd("detect", "detect", "cmd_detect", "what this repository shows about itself, as JSON")
    p = cmd("init", "init", "cmd_init", "set a repository up")
    p.add_argument("action", choices=("start", "apply", "status", "pr"))
    p.add_argument("--private", action="store_true", help="keep every process document out of the repository")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--team", metavar="OWNER/REPO", help="also offer the plugin from this marketplace to everyone who opens the project")
    p.add_argument("--body", help="file with the setup pull request's description")
    p = cmd("config", "config", "cmd_config", "show, read, change or check the rules")
    p.add_argument("action", choices=("show", "get", "set", "check", "defaults"))
    p.add_argument("values", nargs="*", help="keys for get; key=value for set")

    p = cmd("template", "docs", "cmd_template", "print a document template")
    p.add_argument("template")
    p = cmd("guide", "docs", "cmd_guide", "print the instructions of a step")
    p.add_argument("topic")
    named(p)
    p = cmd("docs", "docs", "cmd_docs", "check the project documents")
    p.add_argument("action", choices=("check", "missing", "questions"))
    p.add_argument("files", nargs="*")

    p = cmd("ticket", "trackers", "cmd_ticket", "read tickets")
    p.add_argument("action", choices=("show", "import"))
    p.add_argument("keys", nargs="*")
    p.add_argument("--cached", action="store_true", help="use the copy fetched earlier")
    for x in ("title", "file", "url", "type"):
        p.add_argument("--" + x)

    p = cmd("task", "task", "cmd_task", "start, list and change tasks")
    p.add_argument("action", choices=("new", "list", "show", "escalate", "approve", "block", "drop-ticket", "abandon"))
    named(p)
    p.add_argument("--title", default="")
    p.add_argument("--type", default="feature", choices=("feature", "bug", "refactor", "chore", "infra", "docs", "test"))
    p.add_argument("--size", choices=("XS", "S", "M", "L"))
    p.add_argument("--risk", default="", help="comma-separated: auth,money,pii,data,integration,infra")
    p.add_argument("--ticket", action="append")
    p.add_argument("--why")
    p.add_argument("--mode", default="manual", choices=("manual", "autopilot"))
    p.add_argument("--batch")
    p.add_argument("--base", help="start from this ref instead of the base branch")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--all", action="store_true")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--lite", action="store_true", help="the lightest route, at the person's own risk")
    g.add_argument("--full", action="store_true", help="the fullest route")
    p = cmd("next", "plan", "cmd_next", "what this task needs now")
    named(p)
    p.add_argument("--agents", action="store_true", help="print the agents to launch in manual mode too")
    p = cmd("step", "task", "cmd_step", "close a step, after checking that it is really finished")
    p.add_argument("action", choices=("done", "skip", "redo"))
    p.add_argument("step", choices=("spec", "design", "tests", "develop", "review", "finish"))
    p.add_argument("--why")
    named(p)
    p = cmd("decide", "task", "cmd_decide", "record a decision taken without a person, or resolve one")
    for x in ("step", "question", "decision", "basis", "if-wrong"):
        p.add_argument("--" + x)
    p.add_argument("--confidence", default="medium", choices=("high", "medium", "low"))
    p.add_argument("--blocking", action="store_true", help="a person must confirm before the merge")
    p.add_argument("--resolve", type=int, metavar="N", help="a person has settled decision N")
    p.add_argument("--replaces", type=int, metavar="N", help="this decision takes the place of decision N")
    named(p)
    p = cmd("ac", "task", "cmd_ac", "acceptance criteria and their proof")
    p.add_argument("action", choices=("list", "prove", "open"))
    p.add_argument("ids", nargs="*")
    p.add_argument("--by", help="the test: \"path: name\"")
    p.add_argument("--why", help="what a person must check")
    named(p)
    p = cmd("save", "task", "cmd_save", "keep the process documents (commit, or private sync)")
    p.add_argument("-m", "--message", required=True)
    named(p)

    p = cmd("check", "check", "cmd_check", "run the full check, unless this exact code already passed")
    p.add_argument("--force", action="store_true")
    p.add_argument("--status", action="store_true", help="only say whether it passed")
    p.add_argument("--baseline", action="store_true", help="on untouched base code: record what fails without us")
    p.add_argument("--ref", help="check a commit in a temporary worktree")
    p = cmd("run", "check", "cmd_run", "run one configured command with short output")
    p.add_argument("key", choices=("setup", "build", "test", "test_one", "smoke"))
    p.add_argument("filter", nargs=argparse.REMAINDER, help="test_one: the test's file or name")
    p = cmd("size", "tree", "cmd_size", "how big the change is, counted the way the caps count")
    named(p)
    p = cmd("risk", "risk", "cmd_risk", "which sensitive areas the change touches")
    p.add_argument("--explain", action="store_true", help="what would count today, without a diff")
    named(p)
    p = cmd("review", "review", "cmd_review", "review briefs, results and outcomes")
    p.add_argument("action", choices=("brief", "submit", "resolve", "status"))
    p.add_argument("ids", nargs="*")
    p.add_argument("--kind", choices=("code", "regression", "security", "followup"))
    p.add_argument("--file")
    p.add_argument("--as", dest="outcome", choices=("fixed", "rejected", "deferred"))
    p.add_argument("--note")
    named(p)
    p = cmd("deltas", "deltas", "cmd_deltas", "check or merge requirement deltas")
    p.add_argument("action", choices=("check", "apply"))
    p.add_argument("--final", action="store_true", help="also refuse TBD evidence")
    named(p)
    p = cmd("pr", "pr", "cmd_pr", "pull requests")
    p.add_argument("action", choices=("open", "ready", "comments", "answer", "publish", "show"))
    p.add_argument("--stage", help="a later stage's flag, e.g. uat")
    p.add_argument("--confirmed", help="who confirmed the stage before, and what was checked")
    p.add_argument("--dry-run", action="store_true", help="print title and description, change nothing")
    p.add_argument("--file", help="the text of an answer to the reviewers")
    p.add_argument("--all", action="store_true", help="comments: also those that were answered")
    named(p)
    p = cmd("learn", "learn", "cmd_learn", "record what this task teaches")
    p.add_argument("--note")
    named(p)
    cmd("stats", "learn", "cmd_stats", "tables and signals over all recorded tasks")

    p = cmd("batch", "batch", "cmd_batch", "several tasks side by side")
    p.add_argument("action", choices=("run", "status"))
    p.add_argument("plan", nargs="?")
    p.add_argument("--parallel", type=int)
    p.add_argument("--timeout-min", type=int)
    p.add_argument("--permission-mode")
    p.add_argument("--dry-run", action="store_true")
    p = cmd("clean", "clean", "cmd_clean", "remove the folders of merged tasks and old run data")
    p.add_argument("--dry-run", action="store_true", help="only say what would go")
    p = cmd("graph", "graph", "cmd_graph", "the optional code graph")
    p.add_argument("action", choices=("status", "install", "affected", "explain", "query", "path", "hubs"))
    p.add_argument("words", nargs="*")
    p = cmd("hook", "gate", "cmd_hook", "used by the plugin's hook")
    p.add_argument("event", choices=("pre-tool",))
    return ap


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))      # so that everything started here is ended as well
    except ValueError:
        pass
    ap = build()
    a = ap.parse_args(argv)
    if not a.command:
        ap.print_help()
        return 2
    try:
        module = __import__(f"sdd.{a.module}", fromlist=[a.func])
        return getattr(module, a.func)(a) or 0
    except SddError as e:
        sys.stderr.write(f"sdd: {e}\n" + (f"  → {e.hint}\n" if e.hint else ""))
        return e.code
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        return 130
