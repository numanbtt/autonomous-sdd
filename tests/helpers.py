"""A throwaway project with its own remote, and stand-ins for gh, az and glab."""
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "sdd"
sys.path.insert(0, str(PLUGIN / "lib"))

GIT_ENV = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "t@example.com",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "SDD_TODAY": "2030-01-31", "PYTHONDONTWRITEBYTECODE": "1",
           # no housekeeping in the background: it would write into a folder that is being deleted
           "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "gc.auto", "GIT_CONFIG_VALUE_0": "0", "GIT_CONFIG_KEY_1": "maintenance.auto", "GIT_CONFIG_VALUE_1": "false"}

SHOP = {
    "shop/__init__.py": "", "shop/billing/__init__.py": "", "tests/__init__.py": "",
    "shop/billing/payments.py": '''class Payment:
    def __init__(self, order_id, amount):
        self.order_id, self.amount = order_id, amount


LEDGER = []


def charge(order_id, amount):
    if amount <= 0:
        raise ValueError("amount must be positive")
    LEDGER.append(Payment(order_id, amount))


def get_total(order_id):
    return sum(p.amount for p in LEDGER if p.order_id == order_id)
''',
    "shop/orders.py": '''from shop.billing.payments import charge, get_total

ORDERS = {}
AUDIT = []


def create_order(order_id, items):
    ORDERS[order_id] = list(items)
    AUDIT.append(("create", order_id))
    return order_total(order_id)


def order_total(order_id):
    return sum(price * qty for price, qty in ORDERS[order_id])


def checkout(order_id):
    total = order_total(order_id)
    AUDIT.append(("checkout", order_id))
    charge(order_id, total)


def paid(order_id):
    return get_total(order_id)
''',
    "tests/test_orders.py": '''import unittest
from shop import orders


class Orders(unittest.TestCase):
    def test_total(self):
        self.assertEqual(orders.create_order("a", [(2, 3)]), 6)
''',
    ".gitignore": "__pycache__/\n", "README.md": "# Shop\n",
}
PRD = """# Shop — product requirements

## 3. Orders
| ID | Requirement, as implemented | Rules and limits | Evidence |
|---|---|---|---|
| FR-ORD-001 | Creating an order returns its total. | – | `shop/orders.py:7` |
| FR-ORD-002 | Checkout charges the order total. | – | `shop/orders.py:17` |

## Known defects and gaps
| ID | Severity | Area | Finding | Evidence | Status |
|---|---|---|---|---|---|
| D-ORD-01 | high | Orders | An empty order can be checked out **[Defect D-ORD-01]**. | `shop/orders.py:17` | open |
"""


def config(**over):
    cfg = {"version": 1, "project": "shop", "repo": {"remote": "origin", "base_branch": "main"}, "host": {"kind": "github", "repository": "acme/shop"},
           "tracker": {"kind": "github-issues", "repository": "acme/shop"}, "commands": {"check": f'"{sys.executable}" -m unittest -q 2>&1', "test_one": f'"{sys.executable}" -m unittest {{}}'},
           "risk_paths": {"auth": [], "money": ["shop/billing/**"], "pii": [], "data": [], "integration": [], "infra": []}}
    cfg.update(over)
    return cfg


class Lab(unittest.TestCase):
    """A repository `self.app` cloned from a bare `origin`, set up for SDD unless `setup = False`."""
    setup, cfg_over, extra = True, {}, {}

    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="sdd-test-")))
        self.app, self.bin, self.fakes = self.tmp / "app", self.tmp / "bin", self.tmp / "fake.json"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("SDD_", "CLAUDE"))}
        self.env.update(GIT_ENV, SDD_HOME=str(self.tmp / "home"), FAKE_STATE=str(self.fakes), PATH=str(self.bin) + os.pathsep + os.environ["PATH"])
        self.bin.mkdir()
        for tool in ("gh", "az", "glab"):
            self.fake(tool)
        self.git("init", "-q", "--bare", "-b", "main", "origin.git", cwd=self.tmp)
        self.app.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", str(self.tmp / "origin.git"))
        self.files({**SHOP, **self.extra})
        if self.setup:
            self.files({".sdd/config.json": json.dumps(config(**self.cfg_over)), "docs/prd.md": PRD, "docs/architecture.md": "# Shop\n\nChecks out **[Defect D-ORD-01]**.\n",
                        "docs/gitrules.md": "# Git\n", "docs/conventions/precedent.md": "# Precedent\n"})
        self.commit("feat: shop")
        self.git("push", "-q", "-u", "origin", "main")
        self.git("remote", "set-head", "origin", "main")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True, onerror=None) if os.name != "nt" else shutil.rmtree(self.tmp, onerror=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))

    def fake(self, tool):
        script = ROOT / "tests" / "fakes" / f"{tool}.py"
        if os.name == "nt":
            (self.bin / f"{tool}.cmd").write_text(f'@"{sys.executable}" "{script}" %*\n')
        else:
            p = self.bin / tool
            p.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
            p.chmod(0o755)

    # ---- talking to things
    def git(self, *args, cwd=None):
        r = subprocess.run(["git", *args], cwd=str(cwd or self.app), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
        if r.returncode:
            raise AssertionError(f"git {' '.join(args)}: {r.stdout}")
        return r.stdout.strip()

    def sdd(self, *args, cwd=None, stdin=None, code=0, env=None, spawn=False):
        """Run the tool; `code` is the exit code it must return. Returns everything it printed.
        In this process, which is much quicker; with spawn=True (or SDD_TEST_SPAWN=1) as a program of its own, like in real life."""
        env, cwd = {**self.env, **(env or {})}, str(cwd or self.app)
        if spawn or os.environ.get("SDD_TEST_SPAWN"):
            r = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(PLUGIN / "lib" / "main.py"), *args], cwd=cwd, env=env,
                               input=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
            got, out = r.returncode, r.stdout
        else:
            got, out = self.inside(args, cwd, env, stdin)
        self.assertEqual(got, code, f"sdd {' '.join(args)} → {got}\n{out}")
        return out

    @staticmethod
    def inside(args, cwd, env, stdin):
        from sdd.cli import main
        before, folder, streams, out = dict(os.environ), os.getcwd(), (sys.stdin, sys.stdout, sys.stderr), io.StringIO()
        try:
            os.environ.clear()
            os.environ.update(env)
            os.chdir(cwd)
            sys.stdin, sys.stdout, sys.stderr = io.StringIO(stdin or ""), out, out
            try:
                got = main(list(args))
            except SystemExit as e:
                got = e.code
        finally:
            sys.stdin, sys.stdout, sys.stderr = streams
            os.chdir(folder)
            os.environ.clear()
            os.environ.update(before)
        return got or 0, out.getvalue()

    def files(self, files, root=None):
        for rel, text in files.items():
            p = (root or self.app) / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text.encode("utf-8"))

    def edit(self, rel, old, new, root=None):
        p = (root or self.app) / rel
        text = p.read_bytes().decode("utf-8")
        self.assertIn(old, text, f"{rel} does not contain {old!r}")
        p.write_bytes(text.replace(old, new, 1).encode("utf-8"))

    def commit(self, message, cwd=None):
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "-m", message, cwd=cwd)

    def calls(self, tool=None):
        return [r["args"] for r in self.server().get("calls", []) if tool in (None, r["tool"])]

    def server(self, **change):
        """What the fake code host holds; keyword arguments change it."""
        s = json.loads(self.fakes.read_text(encoding="utf-8")) if self.fakes.exists() else {"prs": [], "calls": []}
        if change:
            s.update(change)
            self.fakes.write_text(json.dumps(s), encoding="utf-8")
        return s

    def hook(self, command, cwd=None):
        """The guard's answer to a shell command: '' when it lets it pass."""
        event = json.dumps({"cwd": str(cwd or self.app), "tool_name": "Bash", "tool_input": {"command": command}})
        got, out = self.inside(["hook", "pre-tool"], str(self.tmp), self.env, event)
        self.assertIn(got, (0, 2), out)
        return out if got == 2 else ""

    # ---- a task, step by step
    def new_task(self, *args, title="Refuse empty orders", kind="bug", size="S"):
        out = self.sdd("task", "new", "--title", title, "--type", kind, "--size", size, "--why", "test", *args)
        return Path(next(l for l in out.split("\n") if l.startswith("worktree: "))[10:].strip())

    def notes(self, wt):
        return next((wt / "docs/features").glob("*/task.md")).relative_to(wt).as_posix()
