"""The rules: built-in defaults, overlaid by the project's .sdd/config.json."""
from __future__ import annotations

import json
import os
import re
import sys

from .core import PLUGIN_ROOT, SddError, Repo, dump_json, load_json, matcher, parse_json, say
from .core import fetch as download

CONFIG = ".sdd/config.json"
SIZES = ("XS", "S", "M", "L")
FLAGS = ("auth", "money", "pii", "data", "integration", "infra")
HOSTS = ("github", "azure-repos", "gitlab", "manual")
TRACKERS = ("github-issues", "azure-boards", "jira", "gitlab-issues", "none")


def defaults():
    return load_json(PLUGIN_ROOT / "config" / "defaults.json")


def merge(base, over):
    """Groups merge key by key and anything else replaces, lists too. A list whose key starts with + is added instead."""
    out = dict(base)
    for k, v in sorted((over or {}).items(), key=lambda kv: kv[0].startswith("+")):
        if k.startswith("+") and isinstance(v, list):
            have = out.get(k[1:]) or []
            out[k[1:]] = have + [x for x in v if x not in have]
        else:
            out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def exists(repo: Repo):
    return (repo.top / CONFIG).is_file()


def load(repo: Repo):
    path = repo.top / CONFIG
    if path.is_file():
        return normalise(merge(defaults(), load_json(path)))
    text = on_base(repo)[1]
    if text is None:
        raise SddError(f"this repository is not set up for SDD ({CONFIG} is neither here nor on the main branch)",
                       hint="run /sdd:setup; if setup is done but its pull request isn't merged yet, merge that first")
    return normalise(merge(defaults(), parse_json(text, CONFIG)))


def on_base(repo: Repo, fetch=True):
    """(branch, text of the config there) from the main branch on the server, for a checkout that doesn't have it (yet).
    The text is None when it isn't there either."""
    remotes = (repo.git("remote", check=False) or "").split()
    remote = "origin" if "origin" in remotes else (remotes or [""])[0]
    if not remote:
        return "", None
    head = repo.git("symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD", check=False)
    refs = [head] if head else [f"{remote}/{b}" for b in ("main", "master") if repo.git("rev-parse", "--verify", "--quiet", f"{remote}/{b}", check=False)]
    for fresh in (False, True) if fetch else (False,):
        for ref in refs:
            if fresh:
                download(repo.top, remote, ref[len(remote) + 1:], timeout=60)
            text = repo.git("show", f"{ref}:{CONFIG}", check=False)
            if text is not None:
                return ref, text
    return (refs or [""])[0], None


def normalise(cfg):
    base = cfg["repo"]["base_branch"]
    for stage in cfg["pr_stages"]:
        stage.setdefault("flag", "")
        stage["source"] = stage.get("source") or "{branch}"
        stage["target"] = stage.get("target") or base
        stage.setdefault("title_prefix", "")
        stage.setdefault("gate", "")
    return cfg


def command(cfg, key):
    """A configured command for this operating system. A command is a string, or one string per system."""
    value = cfg["commands"].get(key) or ""
    if isinstance(value, dict):
        system = "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux"
        value = value.get(system) or value.get("default") or ""
    return value.strip()


def protected(cfg):
    """Branches that only change through a pull request a person merges."""
    out = {cfg["repo"]["base_branch"], *(cfg["repo"].get("protected") or [])}
    out.update(s["target"] for s in cfg["pr_stages"])
    return out


def bigger(a, b):
    return a if SIZES.index(a) >= SIZES.index(b) else b


def route(cfg, size, risk, kind, override=None):
    """(route, steps, reviews, verify_app) for a classified task. The one place this is decided."""
    risk = [f for f in FLAGS if f in set(risk)] + sorted(set(risk) - set(FLAGS))
    chosen = {"lite": "XS", "full": "L"}.get(override or "", size)
    keys = (["any_risk"] if risk else []) + risk + [kind]
    extra = []
    for k in keys:
        m = cfg["modifiers"].get(k)
        if not m:
            continue
        if m.get("min_size") and override != "lite":
            chosen = bigger(chosen, m["min_size"])
        extra += m.get("review", [])
    r = cfg["routes"][chosen]
    reviews = [x for x in ("code", "regression", "security") if x in set(r["review"]) | set(extra)]
    steps = list(r["steps"])
    if reviews and "review" not in steps:
        steps.insert(steps.index("finish"), "review")
    return chosen, steps, reviews, bool(r.get("verify_app"))


def hides_failure(text):
    """Why a failing part of this command would go unnoticed, or ''."""
    bare = re.sub(r"\"(?:\\\\.|[^\"\\\\])*\"|'[^']*'", "x", text)
    if re.search(r"\|\|\s*(?:true|:|exit\s+0|echo\b)", bare):
        return "`||` turns the failure into success"
    if re.search(r"(?<!\|)\|(?!\|)", bare) and "pipefail" not in text:
        return "in a pipe only the last command counts; use the tools' own quiet options instead"
    if os.name != "nt" and re.search(r";\s*\S", bare) and "pipefail" not in text and not re.search(r"\b(?:for|while|if|then|do)\b|\bset -e", bare):
        return "after `;` only the last command counts; join them with &&"
    return ""


def problems(cfg, repo=None):
    """(errors, warnings) in a loaded config. Errors stop the process; warnings are worth reading."""
    err, warn = [], []
    if cfg["host"].get("kind") not in HOSTS:
        err.append(f"host.kind must be one of {', '.join(HOSTS)}")
    if cfg["tracker"].get("kind") not in TRACKERS:
        err.append(f"tracker.kind must be one of {', '.join(TRACKERS)}")
    need = {"github": ["repository"], "azure-repos": ["org_url", "project", "repository"], "gitlab": ["repository"]}
    for key in need.get(cfg["host"].get("kind"), []):
        if not cfg["host"].get(key):
            err.append(f"host.{key} is empty")
    need = {"azure-boards": ["org_url", "project"], "jira": ["base_url", "key"], "github-issues": ["repository"], "gitlab-issues": ["repository"]}
    for key in need.get(cfg["tracker"].get("kind"), []):
        if not cfg["tracker"].get(key):
            err.append(f"tracker.{key} is empty")
    if cfg["docs_mode"] not in ("shared", "private"):
        err.append("docs_mode must be shared or private")
    if not command(cfg, "check"):
        err.append("commands.check is empty: nothing would prove that a change works")
    for key in ("check", "build", "test"):
        why = hides_failure(command(cfg, key))
        if why:
            err.append(f"commands.{key} would look green when it fails: {why}")
    flags = [s["flag"] for s in cfg["pr_stages"]]
    if not cfg["pr_stages"] or flags[0] != "" or len(set(flags)) != len(flags):
        err.append('pr_stages needs a first stage with flag "" and a different flag for each later one')
    if "{name}" not in cfg["repo"]["branch_pattern"]:
        err.append("repo.branch_pattern must contain {name}")
    for name, r in cfg["routes"].items():
        if name not in SIZES or not r.get("steps") or r["steps"][-1] != "finish":
            err.append(f"routes.{name}: needs steps that end with finish")
    for i, p in enumerate(cfg["risk_scan"].get("write_patterns", [])):
        try:
            re.compile(p)
        except re.error as e:
            err.append(f"risk_scan.write_patterns[{i}]: {e}")
    for i, s in enumerate(cfg.get("risk_signals", [])):
        try:
            re.compile(s["pattern"])
        except (re.error, KeyError) as e:
            err.append(f"risk_signals[{i}]: {e}")
    known = defaults()
    err += [f"{group}.{k} must be a list, not {v!r}" for group, inner in cfg.items() if isinstance(inner, dict) and isinstance(known.get(group), dict)
            for k, v in inner.items() if isinstance(known[group].get(k), list) and not isinstance(v, list)]
    for group, inner in cfg.items():
        if group not in known:
            warn.append(f"{group}: unknown setting, nothing reads it (a typo?)")
        elif isinstance(inner, dict) and isinstance(known[group], dict) and group not in ("host", "tracker", "routes", "modifiers"):
            warn += [f"{group}.{k}: unknown setting, nothing reads it (a typo?)" for k in inner if k not in known[group]]
    try:
        if not re.search(cfg["commits"]["title_pattern"], cfg["commits"]["title_example"]):
            err.append("commits.title_example doesn't match commits.title_pattern")
    except re.error as e:
        err.append(f"commits.title_pattern: {e}")
    if re.search(r'"(?:TODO|<fill)', json.dumps(cfg)):
        err.append("the config still has TODO or <fill> placeholders")
    if repo is not None:
        files = tracked(repo)
        for flag, globs in cfg["risk_paths"].items():
            for g in globs:
                m = matcher([g])
                if not any(m(f) for f in files):
                    warn.append(f"risk_paths.{flag}: {g!r} matches no tracked file")
        if not any(cfg["risk_paths"].values()):
            warn.append("risk_paths is empty: no change would be recognised as risky by its location")
    return err, warn


def tracked(repo):
    return [p for p in repo.git("ls-files", "-z").split("\0") if p]


def get(cfg, dotted):
    node = cfg
    for part in dotted.split("."):
        if isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        elif isinstance(node, dict) and part in node:
            node = node[part]
        else:
            raise SddError(f"no setting named {dotted}")
    return node


def set_values(repo, pairs):
    """Change settings in the project's own file. Values are JSON, or plain text when they don't parse as JSON."""
    path = repo.top / CONFIG
    data = load_json(path, default={})
    for pair in pairs:
        if "=" not in pair:
            raise SddError(f"expected key=value, got {pair!r}")
        key, raw = pair.split("=", 1)
        try:
            value = json.loads(raw)
        except ValueError:
            value = raw
        node = data
        parts = key.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
            if not isinstance(node, dict):
                raise SddError(f"{key}: {part} is not a group of settings")
        node[parts[-1]] = value
    dump_json(path, data)
    repo._cfg = None
    return data


def cmd_config(a):
    if a.action == "defaults":
        say((PLUGIN_ROOT / "config" / "defaults.json").read_text(encoding="utf-8"))
        return 0
    repo = Repo()
    if a.action == "set":
        set_values(repo, a.values)
        a.action = "check"
    cfg = repo.cfg
    if a.action == "show":
        say(json.dumps(cfg, indent=2, ensure_ascii=False))
        return 0
    if a.action == "get":
        for key in a.values:
            v = get(cfg, key)
            say(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
        return 0
    err, warn = problems(cfg, repo)
    for w in warn:
        say(f"warning: {w}")
    for e in err:
        say(f"error: {e}")
    say("config: " + (f"{len(err)} problem(s)" if err else "valid"))
    return 1 if err else 0
