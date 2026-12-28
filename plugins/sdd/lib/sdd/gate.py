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
from .core import Repo, SddError, git, natural

WRAPPERS = {"command", "builtin", "nohup", "time", "exec", "noglob", "sudo", "env", "stdbuf", "nice", "winpty", "xargs"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env", "--exec-path"}
PUSH_VALUES = {"-o", "--push-option", "--repo", "--receive-pack", "--exec", "--recurse-submodules"}


def commands(text):
    """Simple commands in a shell line, in order, as word lists. Follows sh -c, $(...) and backticks."""
    inner = re.findall(r"\$\(([^()]*(?:\([^()]*\)[^()]*)*)\)", text) + re.findall(r"`([^`]*)`", text)
    text = re.sub(r"<<-?\s*(['\"]?)(\w+)\1.*?^\s*\2\s*$", "", text, flags=re.S | re.M)   # a here-document is data, not commands
    lex = shlex.shlex(text.replace("\\\n", " ").replace("\n", " ; "), posix=True, punctuation_chars=";&|(){}")
    lex.whitespace_split = True
    lex.commenters = ""
    out, cur = [], []
    for word in lex:
        if word and all(c in ";&|(){}" for c in word):
            out.append(cur)
            cur = []
        else:
            cur.append(word)
    out.append(cur)
    result = []
    for words in out:
        words = unwrap(words)
        if not words:
            continue
        name = os.path.basename(words[0].replace("\\", "/")).lower()
        name = name[:-4] if name.endswith((".exe", ".cmd")) else name
        if name in SHELLS:
            at = next((i for i, w in enumerate(words) if re.fullmatch(r"-\w*c", w)), None)
            if at is not None and at + 1 < len(words):
                result += commands(words[at + 1])
                continue
        if name == "eval":
            result += commands(" ".join(words[1:]))
            continue
        result.append([name] + words[1:])
    for part in inner:
        result += commands(part)
    return result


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
    i, aliases = 1, {}
    while i < len(words) and words[i].startswith("-"):
        value = words[i + 1] if i + 1 < len(words) else ""
        if words[i] == "-C":
            cwd = os.path.join(cwd, os.path.expanduser(native(value)))
        elif words[i] == "-c" and value.lower().startswith("alias."):
            aliases[value[6:].partition("=")[0]] = value.partition("=")[2]
        i += 2 if words[i] in VALUE_OPTIONS else 1
    return cwd, words[i] if i < len(words) else "", words[i + 1:], aliases


# Commands that can't be aliases and need no look. Anything else is asked for in git's configuration.
PLAIN = {"add", "am", "apply", "archive", "bisect", "blame", "branch", "cat-file", "check-ignore", "checkout", "cherry-pick", "clean", "clone", "config", "describe", "diff", "difftool", "fetch", "format-patch",
         "fsck", "gc", "grep", "help", "init", "log", "ls-files", "ls-remote", "ls-tree", "merge-base", "mv", "notes", "pull", "range-diff", "reflog", "remote", "restore", "rev-list", "rev-parse", "revert", "rm",
         "shortlog", "show", "show-ref", "sparse-checkout", "stash", "status", "submodule", "switch", "symbolic-ref", "update-index", "version", "worktree", ""}
WATCHED = {"push", "commit", "merge", "reset", "rebase", "tag"}


def native(path):
    """Git Bash /d/x -> D:/x on Windows."""
    m = re.match(r"^/([a-zA-Z])(/.*)?$", path or "")
    return f"{m.group(1).upper()}:{m.group(2) or '/'}" if os.name == "nt" and m else path


def judge(text, cwd):
    """The reason to stop this command, or None."""
    try:
        simple = commands(text)
    except ValueError:
        if re.search(r"\bgit\b.*\bpush\b|\bpr\s+merge\b", text, re.S):
            return "this push could not be read for checking (unbalanced quotes?). Run it as one plain `git push <remote> <branch>`, or use `sdd pr open`."
        return None
    for words in simple:
        if words[0] in ("cd", "pushd", "set-location") and len(words) > 1:
            cwd = os.path.join(cwd, os.path.expanduser(native(words[1])))
            continue
        reason = None
        if words[0] == "git":
            folder, sub, args, aliases = git_parts(words, cwd)
            if sub not in PLAIN and sub not in WATCHED:
                meant = aliases.get(sub) or git(["config", "--get", f"alias.{sub}"], folder if os.path.isdir(folder) else None, check=False)
                if meant:
                    line = meant[1:] if meant.startswith("!") else "git " + meant
                    reason = judge(line + " " + " ".join(shlex.quote(x) for x in args), folder)
            elif sub in WATCHED:
                repo = sdd_repo(folder)
                reason = git_rule(repo, sub, args) if repo else None
        elif words[0] in ("gh", "glab", "az"):
            reason = host_rule(words) if sdd_repo(cwd) else None
        if reason:
            return reason
    return None


def sdd_repo(folder):
    try:
        repo = Repo(folder if os.path.isdir(folder) else os.getcwd())
        return repo if config.exists(repo) else None
    except (SddError, OSError):
        return None


def host_rule(words):
    line = " ".join(words)
    person = "A person reviews and merges every pull request; the agent only opens them."
    if words[0] == "gh" and re.search(r"\bpr (?:merge\b|review\b.*(?:--approve|-\w*a\b)|close\b)", line):
        return person
    writes = re.search(r"(?:-X|--method|--http-method)[ =]?(?:POST|PUT|PATCH|DELETE)\b", line, re.I)
    around = "This changes branches, tags or settings on the server directly, past every check. Use a pull request; `sdd pr open` makes it."
    if words[0] == "gh":
        if words[1:2] == ["api"] and re.search(r"/pulls/\d+/(?:merge|reviews)|/merges\b|enablePullRequestAutoMerge|mergePullRequest", line):
            return person
        if re.search(r"\b(?:release (?:create|delete|edit)|repo (?:delete|edit|archive|rename|sync)|ruleset|secret (?:set|delete))\b", line):
            return around
        if words[1:2] == ["api"] and (writes and re.search(r"/git/refs|/contents/|/branches/[^ ]+/protection|/rulesets|/releases|/actions/secrets", line) or re.search(r"createCommitOnBranch|updateRef|deleteRef|createRef", line)):
            return around
    if words[0] == "glab":
        if re.search(r"\bmr (?:merge|approve|close)\b|/merge_requests/\d+/(?:merge|approve)", line):
            return person
        if re.search(r"\brelease (?:create|delete)\b|\brepo delete\b", line) or writes and re.search(r"/repository/(?:branches|commits|files|tags)|/protected_branches", line):
            return around
    if words[0] == "az":
        if re.search(r"\brepos pr set-vote\b|\brepos policy\b|\brepos pr (?:update|create)\b.*(?:--status|--auto-complete|--bypass-policy)", line):
            return person
        if re.search(r"\brepos (?:ref (?:create|delete|update|unlock)|delete|update|import)\b", line) or writes and re.search(r"--resource[ =]?(?:refs|pushes|pullRequests|pullRequestReviewers)\b", line, re.I):
            return around
    return None


def git_rule(repo, sub, args):
    cfg = repo.cfg
    shared = lambda: bool(repo.git("branch", "-r", "--contains", "HEAD", check=False))  # noqa: E731
    if sub == "commit":
        if "--no-verify" in args or any(re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", x) for x in flags_only(args, {"-m", "-F", "-C", "-c", "--author", "--date", "-t"})):
            return "don't skip the repository's commit hooks: fix what they report."
        if "--amend" in args and shared():
            return "this commit is already pushed; amending it would rewrite what others have. Make a new commit."
    elif sub == "rebase" and shared() and not {"--abort", "--continue", "--quit", "--skip"} & set(args):
        return "this branch is already pushed; rebasing it would rewrite what others have. Merge instead."
    elif sub == "reset" and "--hard" in args:
        return "`git reset --hard` throws work away without a trace. Revert with a new commit, or restore single files with `git restore`."
    elif sub == "tag" and args and not {"-l", "--list", "-n", "-v", "--verify", "--contains", "--points-at"} & set(args):
        return "releases are tagged by a person."
    elif sub == "merge":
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
        pairs.append((re.sub(r"^refs/heads/", "", src), re.sub(r"^refs/heads/", "", dst or src)))
    guarded = config.protected(cfg)
    hit = sorted({d for _, d in pairs if d in guarded})
    if hit:
        return f"nobody pushes straight to {natural(hit)}. Changes get there through a pull request that a person merges."
    if any(d.startswith("refs/tags/") for _, d in pairs):
        return "releases are tagged by a person."
    from . import pr, task
    suffixes = [s["source"].replace("{branch}", "") for s in cfg["pr_stages"] if s["source"] != "{branch}"]
    for src, _ in pairs:
        work = next((src[:-len(x)] for x in suffixes if x and src.endswith(x)), src)
        for t, path in task.every(repo):
            if t["branch"] != work:
                continue
            wt = Repo(path)
            problems = pr.push_problems(wt, t, src if src != wt.branch() else "HEAD")
            if problems:
                return f"task {t['name']} isn't ready to leave this machine:\n" + "\n".join("  - " + p for p in problems) + "\nThe normal way out is `sdd pr open`."
    return None


def cmd_hook(a):
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    text = (event.get("tool_input") or {}).get("command") or ""
    if not re.search(r"\b(?:git|gh|glab|az)\b", text):
        return 0
    try:
        reason = judge(text, native(event.get("cwd") or os.getcwd()))
    except SddError as e:
        reason = f"the check itself could not run: {e}" + (f" ({e.hint})" if e.hint else "") if re.search(r"\bpush\b", text) else None
    if reason:
        sys.stderr.write("SDD: " + reason + "\n")
        return 2
    return 0


