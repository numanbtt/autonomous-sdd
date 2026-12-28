"""Watches the shell commands Claude runs in a repository that uses SDD (a PreToolUse hook).

It stops what no instruction may allow: pushing unproven task code, pushing straight to a protected branch, rewriting or
deleting what others already have, skipping git hooks, and approving or merging pull requests. Everything else passes
without a word, and so does every repository that has no .sdd/config.json.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys

from . import config
from .core import Repo, SddError, git, load_json, natural, parse_json

WRAPPERS = {"command", "builtin", "nohup", "time", "exec", "noglob", "sudo", "env", "stdbuf", "nice", "winpty", "xargs"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env", "--exec-path"}
PUSH_VALUES = {"-o", "--push-option", "--repo", "--receive-pack", "--exec", "--recurse-submodules"}


TOOLS = {"git", "gh", "glab", "az"}
TEXT_ONLY = {"echo", "printf", "man", "which", "type", "grep", "rg", "cd", "pushd", "popd", "set-location"}      # what follows is text or a folder, not a command
QUOTED = r'"(?:\\.|[^"\\])*"|\'[^\']*\''
NOT_RUN = re.compile(QUOTED + r"|(?P<gone>(?<![^\s;&|(])#[^\n]*|(?:\d*|&)>>?(?:&[\d-]|\s*(?:" + QUOTED + r"|[^\s;&|()<>\"']+)))", re.S)       # comments, redirections
HERE = re.compile(r"<<-?[ \t]*(\\?['\"]?)(\w+)['\"]?([^\n]*)\n(.*?)^[ \t]*\2[ \t]*$", re.S | re.M)
THIS_BRANCH = re.compile(r"\$\(\s*git (?:branch --show-current|rev-parse --abbrev-ref HEAD|symbolic-ref --short HEAD)\s*\)|`git (?:branch --show-current|rev-parse --abbrev-ref HEAD)`")


def program(word):
    name = os.path.basename(word.replace("\\", "/")).lower()
    return name[:-4] if name.endswith((".exe", ".cmd")) else name


def substitutions(text):
    return re.findall(r"\$\(([^()]*(?:\([^()]*\)[^()]*)*)\)", text) + re.findall(r"(?<!\\)`((?:\\.|[^`\\])*)`", text)


def commands(text, escape="\\"):
    """Simple commands in a shell line, in order, as word lists; ["("] and [")"] are the ends of a subshell.
    Follows sh -c, $(...), backticks and scripts handed to a shell; leaves quoted text, comments and here-documents alone."""
    inner = []

    def here(m):        # a here-document is data, unless a shell reads it; when its mark is unquoted, its $(...) still run
        shell = re.search(r"(?:^|[;&|(\s])(?:ba|z|da|k)?sh\b[^\n;&|]*$", text[:m.start()])
        inner.extend([m.group(4)] if shell else [] if m.group(1) else substitutions(m.group(4)))
        return m.group(3)
    text = THIS_BRANCH.sub("HEAD", text)
    text = HERE.sub(here, text)
    text = NOT_RUN.sub(lambda m: " " if m.group("gone") else m.group(0), text)
    inner += substitutions(re.sub(QUOTED, lambda m: m.group(0) if m.group(0)[0] == '"' else "''", text))      # nothing runs between single quotes
    lex = shlex.shlex(text.replace("\\\n", " ").replace("\n", " ; "), posix=True, punctuation_chars=";&|(){}")
    lex.whitespace_split = True
    lex.commenters = ""
    lex.escape = escape
    out, cur = [], []
    for word in lex:
        if word and all(c in ";&|(){}" for c in word):
            out += [cur] + [[c] for c in word if c in "()"]
            cur = []
        else:
            cur.append(word)
    out.append(cur)
    result = []
    for words in out:
        if words in (["("], [")"]):
            result.append(words)
            continue
        hooks_off = any(NO_HOOKS.match(w) for w in words[:words.index("git")]) if "git" in words else False
        words = unwrap(words)
        if not words:
            continue
        name = program(words[0])
        if name not in TOOLS | SHELLS | TEXT_ONLY:       # env -u X git ..., nice -n 10 git ..., find -exec git ..., uv run git ...
            at = next((i for i, w in enumerate(words) if program(w) in TOOLS | SHELLS), None)
            if at:
                words, name = words[at:], program(words[at])
        if name in SHELLS:
            at = next((i for i, w in enumerate(words) if re.fullmatch(r"-\w*c", w)), None)
            if at is not None and at + 1 < len(words):
                result += commands(words[at + 1], escape)
                continue
        if name == "eval":
            result += commands(" ".join(words[1:]), escape)
            continue
        result.append([name] + words[1:] + (["--no-verify"] if hooks_off else []))
    for part in inner:
        result += [["("]] + commands(part, escape) + [[")"]]
    return result


NO_HOOKS = re.compile(r"^(?:HUSKY=0|HUSKY_SKIP_HOOKS=1|LEFTHOOK=(?:0|false)|SKIP=.+|PRE_COMMIT_ALLOW_NO_CONFIG=1)$")


def unwrap(words):
    """Drop VAR=x, env, timeout 30, sudo and the like from the front."""
    words = list(words)
    while words:
        w = words[0]
        if re.match(r"^\w+=", w) or w in ("if", "then", "else", "do", "while", "until", "!", "&"):
            words.pop(0)
        elif w in WRAPPERS:
            words.pop(0)
            while words and words[0].startswith("-"):
                words.pop(0)
        elif w == "timeout":
            words.pop(0)
            while words and (words[0].startswith("-") or re.match(r"^[\d.]+[smhd]?$", words[0])):
                words.pop(0)
        else:
            break
    return words


def git_parts(words, cwd):
    """(folder, subcommand, arguments, aliases given on the command line) of a git command."""
    i, aliases, off = 1, {}, []
    while i < len(words) and words[i].startswith("-"):
        value = words[i + 1] if i + 1 < len(words) else ""
        if words[i] == "-C":
            cwd = os.path.join(cwd, os.path.expanduser(native(value)))
        elif words[i] == "-c" and value.lower().startswith("alias."):
            aliases[value[6:].partition("=")[0]] = value.partition("=")[2]
        elif words[i] == "-c" and value.lower().startswith("core.hookspath"):
            off = ["--no-verify"]
        i += 2 if words[i] in VALUE_OPTIONS else 1
    return cwd, words[i] if i < len(words) else "", words[i + 1:] + off, aliases


# Commands that can't be aliases and need no look. Anything else is asked for in git's configuration.
PLAIN = {"add", "am", "apply", "archive", "bisect", "blame", "branch", "cat-file", "check-ignore", "checkout", "cherry-pick", "clean", "clone", "config", "describe", "diff", "difftool", "fetch", "format-patch",
         "fsck", "gc", "grep", "help", "init", "log", "ls-files", "ls-remote", "ls-tree", "merge-base", "mv", "notes", "range-diff", "reflog", "remote", "restore", "rev-list", "rev-parse", "revert", "rm",
         "shortlog", "show", "show-ref", "sparse-checkout", "stash", "status", "submodule", "switch", "symbolic-ref", "update-index", "version", "worktree", ""}
WATCHED = {"push", "commit", "merge", "pull", "reset", "rebase", "tag"}


def native(path):
    """Git Bash /d/x -> D:/x on Windows."""
    m = re.match(r"^/([a-zA-Z])(/.*)?$", path or "")
    return f"{m.group(1).upper()}:{m.group(2) or '/'}" if os.name == "nt" and m else path


def judge(text, cwd, escape="\\"):
    """The reason to stop this command, or None."""
    try:
        simple = commands(text, escape)
    except ValueError:
        if re.search(r"\bgit\b.*\bpush\b|\bpr\s+merge\b", text, re.S):
            return "this push could not be read for checking (unbalanced quotes?). Run it as one plain `git push <remote> <branch>`, or use `sdd pr open`."
        return None
    stack, last = [], cwd
    for words in simple:
        if words == ["("]:
            stack.append(cwd)
            continue
        if words == [")"]:
            cwd = stack.pop() if stack else cwd
            continue
        if words[0] in ("cd", "pushd", "popd", "set-location"):
            to = words[1] if len(words) > 1 else "~"
            cwd, last = last if words[0] == "popd" or to == "-" else os.path.join(cwd, os.path.expanduser(native(to))), cwd
            continue
        reason = None
        if words[0] == "git":
            folder, sub, args, aliases = git_parts(words, cwd)
            if sub not in PLAIN and sub not in WATCHED:
                meant = aliases.get(sub) or git(["config", "--get", f"alias.{sub}"], folder if os.path.isdir(folder) else None, check=False)
                if meant:
                    line = meant[1:] if meant.startswith("!") else "git " + meant
                    reason = judge(line + " " + " ".join(shlex.quote(x) for x in args), folder, escape)
            elif sub in WATCHED:
                repo = sdd_repo(folder)
                reason = git_rule(repo, sub, args) if repo else None
        elif words[0] in ("gh", "glab", "az"):
            repo = sdd_repo(cwd)
            reason = host_rule(words, repo) if repo else None
        if reason:
            return reason
    return None


def sdd_repo(folder):
    """The repository, when it uses SDD: judged by the config here, in the main checkout, or on the main branch, because a
    checkout can be older than the setup."""
    try:
        repo = Repo(folder if os.path.isdir(folder) else os.getcwd())
        if config.exists(repo):
            return repo
        if repo.linked and config.exists(Repo(repo.main)):
            repo._cfg = Repo(repo.main).cfg
            return repo
        text = config.on_base(repo, fetch=False)[1]
        if text is None:
            return None
        repo._cfg = config.normalise(config.merge(config.defaults(), parse_json(text, config.CONFIG)))
        return repo
    except (SddError, OSError):
        return None


def task_branches(repo):
    from . import task
    return {t["branch"]: t for t, _ in task.every(repo)}


def host_rule(words, repo):
    line = " ".join(words)
    person = "A person reviews and merges every pull request; the agent only opens them."
    if words[0] == "gh" and re.search(r"\bpr (?:merge\b|review\b.*(?:--approve|-\w*a\b)|close\b)", line):
        return person
    writes = re.search(r"(?:-X|--method|--http-method)[ =]?(?:POST|PUT|PATCH|DELETE)\b", line, re.I)
    sends = writes or re.search(r" (?:-f|-F|--field|--raw-field|--input)\b", line)          # gh and glab switch to POST by themselves then
    if re.search(r"\b(?:pr|mr) create\b", line):
        given = re.findall(r"(?:--head|-H|--source-branch|-s)[ =](\S+)", line)
        if {repo.branch(), *given} & set(task_branches(repo)):
            return "this branch belongs to a task, and `sdd pr open` opens its pull request: with the checks, the reviews and the decisions in it."
    if words[0] == "gh" and re.search(r"\bpr ready\b(?!.*--undo)", line):
        ours = {str(p.get("id")) for f in (repo.state / "prs").glob("*.json") for p in load_json(f, default=[])}
        given = [w for w in words[3:] if w.isdigit()]
        if set(given) & ours or not given and repo.branch() in task_branches(repo):
            return "`sdd pr publish` takes a task's pull request out of draft, once a person has settled its blocking decisions."
    around = "This changes branches, tags or settings on the server directly, past every check. Use a pull request; `sdd pr open` makes it."
    if words[0] == "gh":
        if words[1:2] == ["api"] and (sends and re.search(r"/pulls/\d+/(?:merge|reviews)|/merges\b", line) or re.search(r"enablePullRequestAutoMerge|mergePullRequest|(?:add|submit)PullRequestReview\b", line)):
            return person
        if re.search(r"\b(?:release (?:create|delete|edit)|repo (?:delete|edit|archive|rename|sync)|ruleset|secret (?:set|delete))\b", line):
            return around
        if words[1:2] == ["api"] and (sends and re.search(r"/git/refs|/contents/|/branches/[^ ]+/protection|/rulesets|/releases|/actions/secrets", line) or re.search(r"createCommitOnBranch|updateRef|deleteRef|createRef", line)):
            return around
    if words[0] == "glab":
        if re.search(r"\bmr (?:merge|approve|close)\b|/merge_requests/\d+/(?:merge|approve)", line):
            return person
        if re.search(r"\brelease (?:create|delete)\b|\brepo delete\b", line) or writes and re.search(r"/repository/(?:branches|commits|files|tags)|/protected_branches", line):
            return around
    if words[0] == "az":
        if re.search(r"\brepos pr set-vote\b|\brepos policy (?!list|show)|\brepos pr (?:update|create)\b.*(?:--status|--auto-complete|--bypass-policy)", line):
            return person
        if re.search(r"\brepos (?:ref (?:create|delete|update|unlock)|delete|update|import)\b", line) or writes and re.search(r"--resource[ =]?(?:refs|pushes|pullRequests|pullRequestReviewers)\b", line, re.I):
            return around
    return None


def git_rule(repo, sub, args):
    cfg = repo.cfg
    shared = lambda: bool(repo.git("branch", "-r", "--contains", "HEAD", check=False))  # noqa: E731
    pushed = lambda: bool(repo.git("rev-parse", "--verify", "--quiet", f"refs/remotes/{cfg['repo']['remote']}/{repo.branch()}", check=False))  # noqa: E731
    if sub == "commit":
        if "--no-verify" in args or any(re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", x) for x in flags_only(args, {"-m", "-F", "-C", "-c", "--author", "--date", "-t"})):
            return "don't skip the repository's commit hooks: fix what they report."
        if "--amend" in args and shared():
            return "this commit is already pushed; amending it would rewrite what others have. Make a new commit."
    elif sub == "rebase" and (shared() or pushed()) and not {"--abort", "--continue", "--quit", "--skip"} & set(args):
        return "this branch is already pushed; rebasing it would rewrite what others have. Merge instead."
    elif sub == "reset" and "--hard" in args:
        return "`git reset --hard` throws work away without a trace. Revert with a new commit, or restore single files with `git restore`."
    elif sub == "tag" and args and not any(re.match(r"-l|-n|-v|--(?:list|verify|contains|points-at|sort|merged|no-merged|format)", x) for x in args):
        return "releases are tagged by a person."
    elif sub in ("merge", "pull"):
        environments = {s["target"] for s in cfg["pr_stages"]} - {cfg["repo"]["base_branch"]}
        branch = repo.branch()
        copies = tuple(s["source"].replace("{branch}", "") for s in cfg["pr_stages"] if s["source"] != "{branch}")
        named = [re.sub(rf"^(?:refs/remotes/)?{re.escape(cfg['repo']['remote'])}/", "", x) for x in args if not x.startswith("-")]
        if set(named) & environments and not (copies and branch.endswith(copies)):
            return f"{natural(sorted(set(named) & environments))} is an environment, not a source: merging it here would carry other people's unreleased work into production."
    elif sub == "push":
        return push_rule(repo, args)
    return None


def flags_only(args, with_value):
    """Short options, leaving out the value of options like -m."""
    out, skip = [], False
    for x in args:
        if skip:
            skip = False
        elif x in with_value:
            skip = True
        elif x == "--":
            break
        elif x.startswith("-") and not x.startswith("--"):
            m = re.match(r"^-([a-zA-Z]*?)([mFCct])(.*)$", x)
            out.append("-" + m.group(1) if m else x)
            skip = bool(m and not m.group(3))
    return out


def push_rule(repo, args):
    cfg = repo.cfg
    names, i, force, everything, dry = [], 0, False, False, False
    while i < len(args):
        x = args[i]
        if x in PUSH_VALUES:
            i += 1
        elif x.startswith("--"):
            force |= x.startswith("--force") or x in ("--mirror", "--delete", "--prune")
            everything |= x in ("--all", "--branches", "--tags", "--mirror")
            dry |= x == "--dry-run"
            if x == "--no-verify":
                return "don't skip the repository's push hooks: fix what they report."
        elif x.startswith("-") and len(x) > 1:
            force |= "f" in x or "d" in x
            dry |= "n" in x
        else:
            names.append(x)
        i += 1
    if dry:
        return None
    if force or any(n.startswith("+") or n.startswith(":") for n in names[1:]):
        return "no force-pushes and no deleting of remote branches: others may already have that history. Update a branch with a merge or a new commit."
    if everything:
        return "push one branch at a time, by name."
    if any(re.search(r"[$`*]", n) for n in names):
        return "the branch stands in a variable, so this push can't be checked. Write its name out: git push <remote> <branch>"
    exists = lambda r: bool(repo.git("rev-parse", "--verify", "--quiet", r, check=False))  # noqa: E731
    if names[1:2] == ["tag"] or "--follow-tags" in args or any(exists("refs/tags/" + r) and not exists("refs/heads/" + r) for r in (n.partition(":")[0] for n in names[1:])):
        return "releases are tagged by a person."
    current = repo.branch()
    if len(names) < 2:                      # git decides by its configuration what goes where
        remote = names[0] if names else repo.git("config", f"branch.{current}.pushRemote", check=False) or repo.git("config", "remote.pushDefault", check=False) or repo.git("config", f"branch.{current}.remote", check=False) or cfg["repo"]["remote"]
        if repo.git("config", "push.default", check=False) == "matching" or repo.git("config", "--get-all", f"remote.{remote}.push", check=False):
            return f"git is configured to push more than this branch here. Name it: git push {remote} {current}"
        where = repo.git("rev-parse", "--abbrev-ref", "@{push}", check=False) or ""
        if where.startswith(remote + "/") and where[len(remote) + 1:] != current:
            names = [remote, f"{current}:{where[len(remote) + 1:]}"]
    pairs = []
    for ref in names[1:] or [current]:
        src, _, dst = ref.partition(":")
        src = current if src in ("HEAD", "@", "") else src
        pairs.append(tuple(re.sub(r"^(?:refs/)?heads/", "", x) for x in (src, dst or src)))
    guarded = config.protected(cfg)
    hit = sorted({d for _, d in pairs if d in guarded})
    if hit:
        return f"nobody pushes straight to {natural(hit)}. Changes get there through a pull request that a person merges."
    if any(d.startswith("refs/tags/") for _, d in pairs):
        return "releases are tagged by a person."
    from . import pr, review, task
    suffixes = [s["source"].replace("{branch}", "") for s in cfg["pr_stages"] if s["source"] != "{branch}"]
    own = lambda start, ref: set((repo.git("rev-list", f"{start}..{ref}", check=False) or "").split())  # noqa: E731
    tasks = task.every(repo)
    for src, _ in pairs:
        work = next((src[:-len(x)] for x in suffixes if x and src.endswith(x)), src)
        known = any(t["branch"] == work for t, _ in tasks)
        if not known and repo.git("config", "--get", f"branch.{work}.sddTask", check=False):
            return (f"{work} belongs to a task whose state can't be read: its folder is gone, or task.json or .sdd/config.json in it is broken. Restore it from the last commit "
                    f"(git worktree add <folder> {work}).")
        ref = src if exists(src) else "HEAD"                      # it may be created in this very line
        sent = set() if known else own(repo.base_ref(), ref)
        for t, path in tasks:
            if t["branch"] != work and not sent & own(t["base"], t["branch"]):      # the same commits under another name count too
                continue
            wt = Repo(path)
            problems = pr.push_problems(wt, t, ref if src != wt.branch() else "HEAD")
            if t["risk"]:
                problems += review.missing(wt, t)
            if problems:
                return f"task {t['name']} isn't ready to leave this machine:\n" + "\n".join("  - " + p for p in problems) + "\nThe normal way out is `sdd pr open`."
    return None


# Tools of connected servers that reach the code host without a shell: GitHub's, Azure DevOps' and GitLab's use these words.
MERGES = re.compile(r"merge|approve|set_?vote", re.I)
WRITES = re.compile(r"push_files|create_or_update_file|delete_file|file_write|create_ref|update_ref|delete_ref|create_tag|create_release", re.I)
SETTLES = re.compile(r'"(?:status|state|event|action|vote|mergeStrategy|autoComplete\w*)"\s*:\s*(?:"(?:completed?|closed|merged?|approved?|APPROVE|vote|abandon(?:ed)?)"|true|10\b)', re.I)


def tool_rule(name, given):
    if MERGES.search(name) or re.search(r"pull_?request|review|merge_?request", name, re.I) and SETTLES.search(json.dumps(given)):
        return "A person reviews and merges every pull request; the agent only opens them."
    if WRITES.search(name):
        return "This changes branches or files on the server directly, past every check. Work in the task's folder; `sdd pr open` brings it there."
    return None


def cmd_hook(a):
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    name, given = event.get("tool_name") or "", event.get("tool_input") or {}
    here = native(event.get("cwd") or os.getcwd())
    text = given.get("command") or ""
    try:
        if name.startswith("mcp__"):
            reason = tool_rule(name.split("__")[-1], given) if sdd_repo(here) else None
        elif re.search(r"\b(?:git|gh|glab|az)\b", text):
            reason = judge(text, here, "" if name == "PowerShell" else "\\")          # there a backslash belongs to a path
        else:
            return 0
    except SddError as e:
        reason = f"the check itself could not run: {e}" + (f" ({e.hint})" if e.hint else "") if re.search(r"\bpush\b", text) else None
    except Exception as e:                      # a guard that crashes must not open the gate
        reason = f"the check itself failed ({type(e).__name__}: {e}); `sdd config check` may say why" if re.search(r"\b(?:push|merge|tag)\b", text) else None
    if reason:
        sys.stderr.write("SDD: " + reason + "\n")
        return 2
    return 0
