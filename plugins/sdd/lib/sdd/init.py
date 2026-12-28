"""Sets a repository up: a branch for the work, a first config from what the repository shows, permissions, folders.

The documents themselves are written by /sdd:setup; this is the mechanical part, safe to run again at any time.
"""
from __future__ import annotations

import json
import os
import re

from . import config, hosts, store
from .core import PLUGIN_ROOT, RULE, Repo, SddError, dump_json, git, load_json, read, run, say, today, write
from .deltas import ID
from .detect import detect

BRANCH = "chore/{date}/sdd-setup"
SECTION = "## SDD workflow"
MARK = ("<!-- sdd:start (kept up to date by `sdd init apply`) -->", "<!-- sdd:end -->")


# ------------------------------------------------------------------ start

def best(commands):
    """The commands of the first build system found; more than one is joined, because both must pass."""
    out = {}
    found = [c for c in commands.values() if c.get("check")]
    for key in ("setup", "check", "build", "test", "test_one"):
        values = [c[key] for c in found if c.get(key)]
        if not values:
            continue
        if key == "test_one" or len(values) == 1:
            out[key] = values[0]
        elif all(isinstance(v, str) for v in values):
            out[key] = " && ".join(f"({v})" if v.startswith("cd ") else v for v in values)
        else:
            both = lambda v, k: v.get(k) or v.get("default", "") if isinstance(v, dict) else v  # noqa: E731
            out[key] = {k: " && ".join(both(v, k) for v in values) for k in ("default", "windows")}
    return out


def draft(repo, facts, private):
    """A first .sdd/config.json, with a comment wherever a person should look."""
    paths, unfit = {}, []
    if not private:
        for key in ("prd", "architecture", "gitrules", "precedent"):
            found = facts["docs"].get(key) or []
            good = [f for f in found if fit(key, read(repo.top / f, default=""))]
            unfit += [f for f in found if f not in good]
            if good:
                paths[key] = good[0]
            elif config.defaults()["paths"][key] in found:      # ours needs another name: theirs is never overwritten
                paths[key] = "docs/sdd/" + config.defaults()["paths"][key].rsplit("/", 1)[-1]
        if facts["docs"].get("adr"):
            paths["adr"] = facts["docs"]["adr"][0].rsplit("/", 1)[0]
    else:
        base = config.defaults()["paths"]
        paths = {k: ".sdd/" + v for k, v in base.items()}
        for key in ("prd", "architecture"):
            if facts["docs"].get(key):
                paths[key] = facts["docs"][key][0]     # an existing document is read where it is
    cfg = {"version": 1, "project": repo.main.name, "docs_mode": "private" if private else "shared",
           "repo": {"remote": facts["remote"] or "origin", "base_branch": facts["base_branch"]},
           "host": {k: v for k, v in facts["url_host"].items() if k != "note"}, "tracker": facts["tracker"], "commands": best(facts["commands"])}
    if paths:
        cfg["paths"] = paths
    envs = [b for b in facts["long_lived_branches"] if b != facts["base_branch"]]
    if envs:
        cfg["repo"]["protected"] = envs
    cfg["risk_paths"] = {flag: [g["glob"] for g in items] for flag, items in facts["risk_paths"].items()}
    text = json.dumps(cfg, indent=2, ensure_ascii=False)
    note = "// The rules of this project. Only what differs from the plugin's defaults is here; `sdd config show` prints everything.\n"
    text = re.sub(r'^(  "commands": )', r"  // `check` must prove a change works: build, tests, lint. It runs in every task's worktree.\n\1", text, flags=re.M)
    text = re.sub(r'^(  "risk_paths": )', r"  // Suggested from folder names. Keep what is really sensitive here, delete the rest, add what a name doesn't show.\n\1", text, flags=re.M)
    if envs:
        text = re.sub(r'^(  "host": )', "  // Other long-lived branches here: " + ", ".join(envs) + ". If changes pass through them before " + facts["base_branch"]
                      + ', add "pr_stages" (see `sdd config show`).\n' + r"\1", text, flags=re.M)
    if unfit:
        note += "// These exist but can't do the job as they are (no ids, no evidence): " + ", ".join(unfit) + ". Read them while writing ours, and link to them.\n"
    return note + text + "\n"


def fit(key, text):
    """Can an existing document do the job? Requirements need an id per row, the catalog evidence per row."""
    if key == "prd":
        return bool(re.search(r"^\s*\|\s*" + ID + r"\s*\|", text, re.M))
    if key == "precedent":
        return bool(re.search(r"^\s*\|.*\bevidence\b.*\|\s*$", text, re.M | re.I))
    return len([l for l in text.split("\n") if l.strip()]) >= 25


def start(repo, private=False, offline=False):
    if config.exists(repo):
        say("this checkout already has .sdd/config.json; `sdd init status` shows what is missing")
        return repo
    ref, text = config.on_base(repo)
    if text is not None:
        raise SddError(f"this repository is set up already: its rules are on {ref}, and this checkout doesn't have them yet", RULE, "git pull, then a new session")
    facts = detect(repo)
    if private:
        store.ignore_locally(repo, ["/.sdd/", "/.claude/worktrees/", "/.claude/settings.local.json", "/CLAUDE.local.md"])
        repo._cfg = config.normalise(config.merge(config.defaults(), {"docs_mode": "private", "repo": {"remote": facts["remote"] or "origin", "base_branch": facts["base_branch"]}}))
        if not store.empty_home(repo):
            store.checkout(repo)
            say(f"brought back the documents kept in {store.home(repo)}. Next: sdd init apply")
            repo._cfg = None
            return repo
        repo._cfg = None
        target = repo
    else:
        if repo.linked:
            raise SddError("run this from the main checkout", hint=f"cd {repo.main}")
        base = f"{facts['remote']}/{facts['base_branch']}" if facts["remote"] else facts["base_branch"]
        if facts["remote"] and not offline:
            r = run(["git", "fetch", "--quiet", facts["remote"], facts["base_branch"]], cwd=repo.top, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
            if r.returncode != 0:
                raise SddError(f"could not fetch {base}: {r.stderr.strip()}", RULE, "check the network and the git sign-in, or add --offline to work from the last fetched state")
        branch = BRANCH.replace("{date}", today())
        path = repo.main / ".claude" / "worktrees" / "sdd-setup"
        if path.exists():
            say(f"setup was already started in {path}")
            return Repo(path)
        store.ignore_locally(repo, ["/.claude/worktrees/"])   # until the .gitignore entry is merged
        git(["worktree", "add", "--quiet", "--no-track", "-b", branch, str(path), base], repo.top)
        target = Repo(path)
    write(target.top / config.CONFIG, draft(repo, facts, private))
    write(target.top / ".sdd" / ".gitignore", "# local run data; everything else in .sdd/ is meant to be committed\nbatches/\ntmp/\n")
    say(f"draft config written: {target.top / config.CONFIG}")
    if not private:
        say(f"setup branch: {target.branch()}\nworktree: {target.top}\nMove the session there now (EnterWorktree with that path).")
    return target


# ------------------------------------------------------------------ apply

def rules(cfg):
    """(allow, deny) permission rules for this project's own commands and branches."""
    allow = ["Bash(sdd *)", "Bash(git status *)", "Bash(git diff *)", "Bash(git log *)", "Bash(git show *)", "Bash(git add *)", "Bash(git commit *)"]
    for key in ("check", "build", "test", "test_one", "smoke"):
        value = cfg["commands"].get(key) or ""
        for text in value.values() if isinstance(value, dict) else [value]:
            for part in re.split(r"&&|\|\||;", text):
                words = part.strip(" ()").split()
                if not words or words[0] in ("cd", "export", "set") or "=" in words[0]:
                    continue
                n = 3 if words[0] in ("npm", "pnpm", "yarn", "bun") and words[1:2] == ["run"] else 3 if "-m" in words[1:2] else 2 if len(words) > 1 and not words[1].startswith("-") else 1
                rule = f"Bash({' '.join(words[:n])} *)" if n > 1 else f"Bash({words[0]} *)"
                if words[0] not in ("sh", "bash", "python", "python3", "node", "npx") or n > 2:
                    allow.append(rule)
    deny = ["git push --force*", "git push -f*", "git push * --force*", "git push * -f*", "git push * +*", "git push --delete*", "git push * --delete*", "git push * --no-verify*",
            "git commit * --no-verify*", "gh pr merge *", "gh pr review * --approve*", "glab mr merge *", "glab mr approve *", "az repos pr set-vote *", "az repos policy *"]
    for b in sorted(config.protected(cfg)):
        deny += [f"git push * {b}", f"git push * *:{b}"]
    return list(dict.fromkeys(allow)), [f"Bash({d})" for d in deny] + [f"PowerShell({d})" for d in deny]


def merge_settings(path, cfg, team=""):
    data = load_json(path, default={})
    before = json.dumps(data, sort_keys=True)
    allow, deny = rules(cfg)
    p = data.setdefault("permissions", {})
    for key, new in (("allow", allow), ("deny", deny)):
        have = p.setdefault(key, [])
        have += [r for r in new if r not in have]
    if team:
        data.setdefault("extraKnownMarketplaces", {}).setdefault("autonomous-sdd", {"source": {"source": "github", "repo": team}})
        data.setdefault("enabledPlugins", {}).setdefault("sdd@autonomous-sdd", True)
    if json.dumps(data, sort_keys=True) == before:
        return False
    dump_json(path, data)
    return True


def workflow_section(cfg):
    text = read(PLUGIN_ROOT / "templates" / "claude-section.md")
    p = cfg["paths"]
    stages = " → ".join(s["target"] for s in cfg["pr_stages"])
    values = {"check": config.command(cfg, "check"), "base": f"{cfg['repo']['remote']}/{cfg['repo']['base_branch']}", "stages": stages, "worktrees": cfg["repo"]["worktrees_dir"],
              "protected": ", ".join(f"`{b}`" for b in sorted(config.protected(cfg))), **{k: p[k] for k in p}}
    for k, v in values.items():
        text = text.replace("{" + k + "}", str(v))
    return MARK[0] + "\n" + text.strip() + "\n" + MARK[1]


def apply(repo, team=""):
    """Everything that follows from the config. Running it again changes only what is out of date."""
    cfg, private, done = repo.cfg, repo.cfg["docs_mode"] == "private", []
    if private:
        store.ignore_locally(repo, ["/.sdd/", "/.claude/worktrees/", "/.claude/settings.local.json", "/CLAUDE.local.md"])
    else:
        path = repo.top / ".gitignore"
        text = read(path, default="")
        add = [x for x in (cfg["repo"]["worktrees_dir"].strip("/") + "/", ".claude/settings.local.json") if x not in [l.strip().lstrip("/") for l in text.split("\n")]]
        if add:
            write(path, text + ("" if not text or text.endswith("\n") else "\n") + "\n# Claude Code: one worktree per task, and settings of this machine only\n" + "\n".join(add) + "\n")
            done.append(".gitignore")
        path, f = repo.top / ".gitattributes", cfg["paths"]["features"]
        text = read(path, default="")
        add = [x for x in (f"{f}/*/task.json linguist-generated", f"{f}/*/pr.md linguist-generated", ".sdd/learnings/*.json linguist-generated") if x not in text.split("\n")]
        if add:
            write(path, text + ("" if not text or text.endswith("\n") else "\n") + "# SDD: state files, folded away in pull requests\n" + "\n".join(add) + "\n")
            done.append(".gitattributes")
    settings = ".claude/settings.local.json" if private else ".claude/settings.json"
    if merge_settings(repo.top / settings, cfg, team):
        done.append(settings)
    path = repo.top / ("CLAUDE.local.md" if private else "CLAUDE.md")
    text, new = read(path, default=""), workflow_section(cfg)
    if MARK[0] in text and MARK[1] in text:
        text = text[:text.index(MARK[0])] + new + text[text.index(MARK[1]) + len(MARK[1]):]
    elif text:
        text = text.rstrip() + "\n\n" + new + "\n"
    else:
        text = ("@AGENTS.md\n\n" if (repo.top / "AGENTS.md").is_file() else "") + new + "\n"
    if text != read(path, default=""):
        write(path, text)
        done.append(path.name)
    for key in ("features", "precedent_added", "adr"):
        folder = repo.path(key)
        if not folder.is_dir():
            folder.mkdir(parents=True)
            (folder / ".gitkeep").touch()
            done.append(cfg["paths"][key] + "/")
    say("updated: " + ", ".join(done) if done else "nothing to update")


# ------------------------------------------------------------------ status and pull request

def status(repo):
    """What still keeps the process from working at its best. Returns the open items."""
    from .check import BASELINE, is_green
    from .docs import CONFIRM, PROJECT_DOCS
    todo = []
    if not config.exists(repo):
        ref, text = config.on_base(repo)
        return [f"config: the rules are on {ref}, but this checkout doesn't have them yet. Run: git pull"] if text is not None else ["config: .sdd/config.json is missing. Run: sdd init start"]
    err, warn = config.problems(repo.cfg, repo)
    todo += [f"config: {e}" for e in err]
    for w in warn:
        say(f"worth a look: {w}")
    for key in PROJECT_DOCS:
        p = repo.path(key)
        if not p.is_file():
            todo.append(f"{key}: {repo.cfg['paths'][key]} is missing")
        elif re.search(r"‹[^›\n]*›?", re.sub(r"<!--.*?-->", "", read(p), flags=re.S)):
            todo.append(f"{key}: {repo.cfg['paths'][key]} still has blanks")
    name = "CLAUDE.local.md" if repo.cfg["docs_mode"] == "private" else "CLAUDE.md"
    if SECTION not in read(repo.top / name, default=""):
        todo.append(f"claude: {name} has no SDD section. Run: sdd init apply")
    settings = load_json(repo.top / (".claude/settings.local.json" if repo.cfg["docs_mode"] == "private" else ".claude/settings.json"), default={})
    if "Bash(sdd *)" not in settings.get("permissions", {}).get("allow", []):
        todo.append("permissions: not written yet. Run: sdd init apply")
    if not err and not is_green(repo) and not (repo.top / BASELINE).is_file():
        todo.append("check: never seen green here. Run: sdd check --baseline")
    asked = sum(len(CONFIRM.findall(read(repo.path(k), default=""))) for k in PROJECT_DOCS)
    if asked:
        say(f"note: {asked} question(s) for the team are open in the documents (sdd docs questions)")
    return todo


def open_setup_pr(repo, body_file):
    if repo.cfg["docs_mode"] == "private":
        raise SddError("private mode has no setup pull request: nothing was added to the repository")
    branch = repo.branch()
    if not branch.endswith("/sdd-setup"):
        raise SddError("run this in the setup worktree (.claude/worktrees/sdd-setup)")
    if repo.git("status", "--porcelain"):
        raise SddError("commit the setup changes first", RULE)
    from .pr import push
    host = hosts.for_repo(repo)
    host.account()
    push(repo, "-u", repo.cfg["repo"]["remote"], branch)
    title, body = "chore(sdd): set up the ticket-to-pull-request process", read(body_file)
    target = repo.cfg["repo"]["base_branch"]
    pr = host.find(branch, target)
    pr = host.update(pr, title, body[:host.limit]) if pr else host.create(title, body[:host.limit], branch, target, False, [])
    say(f"setup pull request: {pr['url']}")


def cmd_init(a):
    repo = Repo()
    if a.action == "start":
        start(repo, a.private, a.offline)
        return 0
    if a.action == "apply":
        apply(repo, a.team or "")
        return 0
    if a.action == "pr":
        open_setup_pr(repo, a.body)
        return 0
    todo = status(repo)
    for x in todo:
        say("- " + x)
    say("setup: " + (f"{len(todo)} item(s) open" if todo else "complete"))
    return RULE if todo else 0
