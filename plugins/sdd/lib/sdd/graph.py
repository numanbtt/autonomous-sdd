"""An optional code graph that answers "who uses this?" without reading files.

It adds what text search can't: calls through interfaces, and same-named methods on different types told apart. It does not
see calls made by name at run time (service locators, reflection, SQL in strings), so an impact list is always the graph
plus a text search, never the graph alone. The tool is pinned, lives in its own environment under ~/.sdd/tools, reads
code only, and never calls a model or the network. Each machine builds its own graph, beside the repository.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

from .core import PLUGIN_ROOT, UNAVAILABLE, Repo, SddError, dump_json, git, load_json, run, say, sdd_home, which
from .tree import fingerprint

LOCK = PLUGIN_ROOT / "config" / "code-graph.lock"
ASKS = {"affected": "affected", "explain": "explain", "query": "query", "path": "path", "hubs": "god-nodes"}
IGNORE = "bin/\nobj/\nnode_modules/\ndist/\nbuild/\n.venv/\n*.md\n**/*.md\ndocs/\n.sdd/\n.claude/\n**/.env*\n**/appsettings*.json\n**/*.pem\n**/*.pfx\n**/*.key\n**/*credentials*\n"


def pin():
    m = re.search(r"^([\w.-]+)==([\w.]+)", LOCK.read_text(encoding="utf-8"), re.M)
    return m.group(1), m.group(2)


def program():
    venv = sdd_home() / "tools" / "code-graph" / pin()[1]
    return venv, venv / ("Scripts/graphify.exe" if os.name == "nt" else "bin/graphify")


def environment():
    return dict(os.environ, PYTHONHASHSEED="0", GRAPHIFY_QUERY_LOG_DISABLE="1", GRAPHIFY_BACKEND="none", PYTHONIOENCODING="utf-8")


def ready(repo):
    if not repo.cfg["code_graph"].get("enabled"):
        raise SddError("the code graph is off for this project", UNAVAILABLE, "use a text search; the graph is optional")
    exe = program()[1]
    if not exe.is_file():
        raise SddError("the code graph tool is not installed on this machine", UNAVAILABLE, "use a text search; `sdd graph install` adds the tool")
    return exe


def build(repo):
    """The graph of the code as it is now; built again only when product files changed."""
    exe = ready(repo)
    folder = repo.state / "graph" / repo.gitdir.name
    graph, mark, fp = folder / "graphify-out" / "graph.json", folder / "built.json", fingerprint(repo)
    if graph.is_file() and load_json(mark, default={}).get("fingerprint") == fp:
        return exe, graph
    folder.mkdir(parents=True, exist_ok=True)
    ignore = repo.top / ".graphifyignore"
    mine = not ignore.exists()
    if mine:
        ignore.write_text(IGNORE, encoding="utf-8")
    try:
        r = run([str(exe), "extract", str(repo.top), "--code-only", "--out", str(folder)], cwd=repo.top, env=environment(), timeout=900)
    finally:
        if mine:
            ignore.unlink()
    if r.returncode != 0 or not graph.is_file():
        raise SddError(f"building the code graph failed: {(r.stderr or r.stdout)[-400:]}", UNAVAILABLE, "use a text search")
    dump_json(mark, {"fingerprint": fp})
    return exe, graph


def python():
    """A Python the pinned packages have ready-made files for: 3.12 to 3.14."""
    if (3, 12) <= sys.version_info[:2] <= (3, 14):
        return [sys.executable]
    for v in ("3.14", "3.13", "3.12"):
        for cmd in ([f"python{v}"], ["py", f"-{v}"]):
            if which(cmd[0]) and run([*cmd, "-c", "import sys, venv"]).returncode == 0:
                return cmd
    raise SddError("the code graph tool needs Python 3.12, 3.13 or 3.14 on this machine", UNAVAILABLE, "install one next to the Python you have, or leave the graph off: every step works without it")


def install():
    venv, exe = program()
    if exe.is_file():
        say(f"already installed: {exe}")
        return
    say(f"installing {pin()[0]} {pin()[1]} into {venv} (only the pinned packages, nothing on PATH)")
    subprocess.run([*python(), "-m", "venv", "--clear", str(venv)], check=True)
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    r = subprocess.run([str(py), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-deps", "--require-hashes", "--only-binary", ":all:", "-r", str(LOCK)])
    if r.returncode != 0 or not exe.is_file():
        raise SddError("the installation failed; see the output above", UNAVAILABLE, "leave the graph off: every step works without it")
    say("installed. Turn it on for this project with: sdd config set code_graph.enabled=true")


def cmd_graph(a):
    if a.action == "install":
        install()
        return 0
    repo = Repo()
    if a.action == "status":
        exe = ready(repo)
        say(f"ready: {exe}")
        return 0
    exe, graph = build(repo)
    cfg, extra = repo.cfg["code_graph"], []
    if a.action == "affected":
        extra = ["--depth", str(cfg["depth"])]
    elif a.action == "query":
        extra = ["--budget", str(cfg["budget"])]
    r = run([str(exe), ASKS[a.action], *a.words, *extra, "--graph", str(graph)], cwd=repo.top, env=environment(), timeout=120)
    say(r.stdout.strip() or r.stderr.strip())
    if a.action == "affected" and a.words:
        name = re.split(r"[.:]", a.words[0].rstrip("()"))[-1]
        hits = git(["grep", "-nIwF", "-e", name, "--", ".", ":!docs", ":!*.md"], repo.top, check=False)
        say(f"\nText search for {name}. The graph can't see calls made by name at run time, so read these too:")
        say("\n".join((hits or "none").split("\n")[:60]))
    return 0 if r.returncode in (0, 3, 4) else UNAVAILABLE
