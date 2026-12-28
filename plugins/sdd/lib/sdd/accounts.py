"""Sign-ins, one per repository when wanted, so work for one client never uses another client's account.

The folder of a repository's own sign-in is kept in its local git config (sdd.ghConfigDir, sdd.azConfigDir,
sdd.glabConfigDir). Nothing here reads, prints or stores a token.
"""
from __future__ import annotations

import os
import re

from .core import UNAVAILABLE, Repo, SddError, git, run, say, sdd_home

VARIABLE = {"gh": "GH_CONFIG_DIR", "az": "AZURE_CONFIG_DIR", "glab": "GLAB_CONFIG_DIR"}
SIGN_IN = {"gh": "gh auth login --hostname {host} --git-protocol https --web", "az": "az login --allow-no-subscriptions --output none", "glab": "glab auth login --hostname {host}"}
INSTALL = {"gh": "https://cli.github.com (winget install GitHub.cli · brew install gh)",
           "az": "https://aka.ms/installazurecli (winget install Microsoft.AzureCLI · brew install azure-cli), then: az extension add --name azure-devops",
           "glab": "https://gitlab.com/gitlab-org/cli (winget install GLab.GLab · brew install glab)"}


def tool_env(repo, tool):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", NO_COLOR="1", NO_PROMPT="1", AZURE_CORE_NO_COLOR="true", AZURE_CORE_ONLY_SHOW_ERRORS="true")
    own = git(["config", "--get", f"sdd.{tool}ConfigDir"], repo.top, check=False)
    if own:
        env[VARIABLE[tool]] = own
        if tool == "az":                # its extensions live in the usual place, not with the sign-in
            env.setdefault("AZURE_EXTENSION_DIR", os.path.expanduser("~/.azure/cliextensions"))
    return env


def call(repo, tool, args, what):
    """Run gh / az / glab for this repository; a failure says what to do about it."""
    r = run([tool, *args], cwd=repo.top, env=tool_env(repo, tool), timeout=180)
    if r.returncode == 0:
        return r.stdout
    text = (r.stderr or r.stdout).strip()
    signed_out = re.search(r"(?i)\b(401|403)\b|not logged|log ?in|authenticat|credential|unauthori[sz]ed|az devops login", text)
    raise SddError(f"{what} failed: {text[-600:]}", UNAVAILABLE if signed_out else 1,
                   f"sign in again: `sdd connect {tool}` prints the command" if signed_out else "")


def isolate(repo, tool, label, host=""):
    """Give this repository its own sign-in folder for a tool, and let git use the same one here. Returns the folder."""
    folder = sdd_home() / "accounts" / re.sub(r"[^A-Za-z0-9.-]+", "-", label).strip("-").lower() / tool
    folder.mkdir(parents=True, exist_ok=True)
    git(["config", "--local", f"sdd.{tool}ConfigDir", str(folder)], repo.top)
    if tool in ("gh", "glab") and host:
        key, quoted = f"credential.https://{host}.helper", folder.as_posix().replace("'", "'\\''")
        git(["config", "--local", "--unset-all", key], repo.top, check=False)
        git(["config", "--local", "--add", key, ""], repo.top)          # an empty entry: forget this machine's own helper
        git(["config", "--local", "--add", key, f"!{VARIABLE[tool]}='{quoted}' {tool} auth git-credential"], repo.top)
    return folder


def cmd_connect(a):
    """Print the sign-in command for a person to run: signing in is never done for them."""
    repo = Repo()
    if a.tool not in VARIABLE:
        raise SddError(f"connect one of: {', '.join(VARIABLE)}")
    host = a.host or {"gh": "github.com", "glab": "gitlab.com"}.get(a.tool, "")
    if a.isolate:
        url = git(["remote", "get-url", "origin"], repo.top, check=False) or repo.main.name
        label = re.sub(r"^\w+://(?:[^@/]*@)?|^[^@/\s]+@|\.git$", "", url)
        say(f"this repository now has its own {a.tool} sign-in folder: {isolate(repo, a.tool, label, host)}")
        if re.match(r"ssh://|[^@/\s]+@[^/]+:", url):
            say("note: the remote uses ssh, so git push signs in with this machine's ssh key, not with this account")
        elif a.tool == "az":
            say("note: git itself signs in per organisation, through the Git Credential Manager")
        else:
            say("git fetch and git push in this repository use it too")
    own = git(["config", "--get", f"sdd.{a.tool}ConfigDir"], repo.top, check=False)
    cmd = SIGN_IN[a.tool].replace("{host}", host)
    say("Ask the person to run this in their own terminal (or after `!` in Claude Code); it opens a browser:")
    say(f"  {VARIABLE[a.tool]}=\"{own}\" {cmd}" if own else f"  {cmd}")
    if own and os.name == "nt":
        say(f"  PowerShell: $env:{VARIABLE[a.tool]}='{own}'; {cmd}")
    if a.tool == "gh" and not own:
        say("  gh auth setup-git     (lets git push with the same sign-in)")
    return 0
