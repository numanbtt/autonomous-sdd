"""Rules that look at a real repository: fingerprints, the check, risk, size, documents, detection."""
import json
import os
import subprocess
import sys
import time
import unittest

from tests.helpers import Lab, config


class Checking(Lab):
    def test_a_pass_counts_for_this_code_whatever_the_commit(self):
        self.assertIn("GREEN", self.sdd("check"))
        self.assertIn("skipped", self.sdd("check"))
        self.edit("shop/orders.py", "AUDIT = []", "AUDIT = []  # entries")
        self.sdd("check", "--status", code=1)
        self.assertIn("GREEN", self.sdd("check"))
        self.commit("refactor: note")                                   # same content, now committed
        self.assertIn("skipped", self.sdd("check"))
        self.edit("docs/prd.md", "# Shop", "# The shop")                # documents don't change what was proven
        self.commit("docs: title")
        self.assertIn("skipped", self.sdd("check"))
        self.sdd("config", "set", 'commands.check="exit 0"')            # another check proves something else
        self.sdd("check", "--status", code=1)

    def test_red_names_the_failure(self):
        self.edit("shop/orders.py", "price * qty", "price + qty")
        self.assertIn("failed: test_total", self.sdd("check", code=1))

    def test_another_commit_is_checked_in_its_own_folder(self):
        self.edit("shop/orders.py", "price * qty", "price + qty")
        self.assertIn("GREEN", self.sdd("check", "--ref", "origin/main"))
        self.assertEqual(len(self.git("worktree", "list").split("\n")), 1)

    @unittest.skipIf(os.name == "nt", "process groups")
    def test_nothing_is_left_running(self):
        mark = self.tmp / "helper.py"
        mark.write_text("import time; time.sleep(60)")
        self.sdd("config", "set", "commands.check=" + json.dumps(f'"{sys.executable}" "{mark}" & sleep 0.3 && true'))
        self.assertIn("GREEN", self.sdd("check"))
        for _ in range(20):
            left = subprocess.run(["pgrep", "-f", str(mark)], stdout=subprocess.PIPE, encoding="utf-8").stdout.split()
            if not left:
                break
            time.sleep(0.1)
        self.assertEqual(left, [])

    def test_a_timeout_stops_everything(self):
        self.sdd("config", "set", f'commands.check={json.dumps(f"{chr(34)}{sys.executable}{chr(34)} -c {chr(34)}import time; time.sleep(30){chr(34)}")}', "commands.timeout_min=0.02")
        self.assertIn("timed out", self.sdd("check", code=1))


class Baseline(Lab):
    extra = {"tests/test_old.py": "import unittest\n\nclass Old(unittest.TestCase):\n    def test_known(self):\n        self.assertEqual(1, 2)\n"}

    def test_only_new_failures_count(self):
        self.assertIn("1 failure(s) that exist without us", self.sdd("check", "--baseline"))
        self.assertIn("apart from 1 failure(s)", self.sdd("check", "--force"))
        self.edit("shop/orders.py", "price * qty", "price + qty")
        out = self.sdd("check", code=1)
        self.assertIn("failed: test_total", out)
        self.assertNotIn("failed: test_known", out)

    def test_a_crash_can_not_hide_behind_known_failures(self):
        self.sdd("check", "--baseline")
        self.files({"shop/orders.py": "import nothing_like_this\n"})
        self.assertIn("RED", self.sdd("check", code=1))

    def test_a_baseline_describes_the_base_branch_only(self):
        self.edit("shop/orders.py", "price * qty", "price + qty")
        out = self.sdd("check", "--baseline")
        self.assertIn("in a temporary one", out)
        self.assertIn("baseline recorded in .sdd/baseline.json: 1 failure(s)", out)
        self.assertNotIn("test_total", out)
        self.assertIn("failed: test_total", self.sdd("check", code=1))        # what we broke is still ours


class Risk(Lab):
    def scan(self, code=0):
        out = self.sdd("risk", code=code)
        return next(l for l in out.split("\n") if l.startswith("flags: ")), out

    def test_everyday_code_has_no_flag(self):
        self.edit("shop/orders.py", "ORDERS[order_id] = list(items)", "ORDERS[order_id] = tuple(items)")
        self.assertEqual(self.scan()[0], "flags: none")

    def test_by_location(self):
        self.edit("shop/billing/payments.py", "if amount <= 0", "if amount < 0")
        self.assertEqual(self.scan()[0], "flags: money")

    def test_by_function_in_a_file_nobody_listed(self):
        self.edit("shop/orders.py", "    total = order_total(order_id)\n", "    total = order_total(order_id) + 1\n")
        flags, out = self.scan()
        self.assertEqual(flags, "flags: money")
        self.assertIn("checkout() calls charge", out)

    def test_a_helper_of_a_money_function_counts(self):
        self.edit("shop/orders.py", "price * qty", "price * qty * 1")
        self.assertIn("order_total() helper of checkout", self.scan()[1])

    def test_reading_money_is_fine(self):
        self.edit("shop/orders.py", "    return get_total(order_id)", "    return get_total(order_id) or 0")
        self.assertEqual(self.scan()[0], "flags: none")

    def test_a_removed_line_counts(self):
        self.edit("shop/orders.py", '    AUDIT.append(("checkout", order_id))\n', "")
        flags, out = self.scan()
        self.assertEqual(flags, "flags: money")
        self.assertIn("removed line", out)

    def test_a_new_file(self):
        self.files({"shop/jobs.py": "from shop.billing import payments\n\n\ndef nightly():\n    payments.charge(1, 2)\n"})
        self.assertIn("nightly() calls payments.charge", self.scan()[1])

    def test_dangerous_text(self):
        self.files({"shop/net.py": "import requests\n\n\ndef load(u):\n    return requests.get(u, verify=False)\n"})
        self.assertEqual(self.scan()[0], "flags: infra")

    def test_an_agent_can_not_widen_its_own_limits_quietly(self):
        self.files({".claude/settings.json": "{}"})
        self.assertEqual(self.scan()[0], "flags: infra")

    def test_explain_lists_what_counts(self):
        out = self.sdd("risk", "--explain")
        self.assertIn("checkout(): calls charge", out)
        self.assertNotIn("create_order()", out)


class RiskInCSharp(Lab):
    cfg_over = {"commands": {"check": "exit 0"}, "risk_paths": {"auth": [], "money": ["src/Billing/**"], "pii": [], "data": [], "integration": [], "infra": []}}
    extra = {"src/Billing/Order.cs": "namespace Shop;\npublic class Order {\n  public decimal Total { get; private set; }\n  public void SetTotal(decimal total) {\n    Total = total;\n  }\n}\n",
             "src/Web/Places.cs": """namespace Shop;
public class Places {
  private readonly IRepository<Order> _orderRepository;
  private readonly ShopContext _context;
  public async Task Repo(Order order) {
    await _orderRepository.AddAsync(order);
  }
  public void Ef(Order order) {
    _context.Orders.Add(order);
  }
  public void Entity(Order order) {
    order.SetTotal(5);
  }
  public async Task<Order> Read(int id) {
    return await _orderRepository.GetByIdAsync(id);
  }
}
"""}

    def test_the_usual_ways_to_save(self):
        out = self.sdd("risk", "--explain")
        for part in ("Repo(): writes _orderRepository.AddAsync", "Ef(): writes _context.Orders.Add", "Entity(): calls order.SetTotal"):
            self.assertIn(part, out)
        self.assertNotIn("Read()", out)


class Size(Lab):
    def test_only_product_lines_count(self):
        self.files({"tests/test_big.py": "x = 1\n" * 400, "docs/note.md": "a\n" * 400, "package-lock.json": "{}\n" * 400, "shop/new.py": "x = 1\n" * 10})
        out = self.sdd("size")
        self.assertIn("product: 1 files, 10 changed lines", out)
        self.assertIn("fits size: XS", out)


class Documents(Lab):
    def test_problems_are_found(self):
        self.files({"docs/architecture.md": "# A ‹blank›\n\nSee `shop/orders.py:7`, `orders.py:9999`, `gone.py:1` and `payments.py:2`.\n\n| a | b |\n|---|---|\n| x | y | z |\n| D-A-1 | 1 |\n| D-A-1 | 2 |\n\n[TO CONFIRM: who?]\n"})
        out = self.sdd("docs", "check", "docs/architecture.md", code=1)
        for part in ("blank left", "orders.py:9999, but it has", "gone.py, which is not", "row has 3 cells", "D-A-1 already defined"):
            self.assertIn(part, out)
        self.assertNotIn("payments.py", out)

    def test_evidence_by_name(self):
        self.files({"docs/architecture.md": "# A\n\n`shop/orders.py#checkout`, `orders.py#create_order()`, `payments.py#Payment.amount`, `shop/orders.py#refund`, `shop/gone.py#x`, `acme/shop#12`, `#12`, `C#`.\n"})
        out = self.sdd("docs", "check", "docs/architecture.md", code=1)
        self.assertIn("cites 'refund' in shop/orders.py, but that name isn't there", out)
        self.assertIn("shop/gone.py, which is not", out)
        self.assertIn("2 problem(s)", out)
    def test_questions_for_the_team(self):
        self.files({"docs/architecture.md": "# A\n\n[TO CONFIRM: who?]\n"})
        self.assertIn("1. who?", self.sdd("docs", "questions"))

    def test_templates_and_guides_print(self):
        self.assertIn("Acceptance criteria", self.sdd("template", "spec"))
        self.assertIn("no template", self.sdd("template", "x", code=2))
        self.assertNotIn("---\nname:", self.sdd("guide", "develop"))


class Detecting(Lab):
    setup = False
    extra = {"package.json": json.dumps({"scripts": {"test": "vitest run", "lint": "eslint .", "typecheck": "tsc", "build": "vite build"}, "devDependencies": {"vitest": "1"}}), "pnpm-lock.yaml": "",
             "src/auth/login.ts": "export function login() {}\n", "src/userProfile.ts": "export const x = 1\n", ".github/workflows/ci.yml": "", "ARCHITECTURE.md": "# A\n" + "It is built like this.\n" * 30, "docs/requirements.md": "# Wishes\n\nIt should be nice.\n", "docs/coding-standards.md": "Use tabs.\n", ".env": "SECRET=1\n"}

    def test_facts(self):
        self.git("commit", "-q", "--allow-empty", "-m", "docs: SHOP-1 a")
        d = json.loads(self.sdd("detect"))
        c = d["commands"]["package.json"]
        self.assertEqual((c["setup"], c["check"], c["test_one"]), ("pnpm install --frozen-lockfile", "pnpm typecheck && pnpm lint && pnpm test && pnpm build", "npx vitest run {}"))
        self.assertEqual(d["base_branch"], "main")
        self.assertEqual(d["docs"]["architecture"], ["ARCHITECTURE.md"])
        self.assertIn("src/auth/**", [g["glob"] for g in d["risk_paths"]["auth"]])
        self.assertIn("src/userProfile.ts", [g["glob"] for g in d["risk_paths"]["pii"]])
        self.assertIn(".github/workflows/**", [g["glob"] for g in d["risk_paths"]["infra"]])
        self.assertEqual(d["files_that_may_hold_secrets"], [".env"])
        self.assertNotIn("SECRET=1", json.dumps(d))

    def test_setup_starts_on_its_own_branch_and_uses_existing_documents(self):
        out = self.sdd("init", "start")
        wt = self.app / ".claude/worktrees/sdd-setup"
        self.assertIn("chore/2030-01-31/sdd-setup", out)
        self.assertEqual(self.git("status", "--porcelain"), "")
        text = (wt / ".sdd/config.json").read_text(encoding="utf-8")
        self.assertIn('"architecture": "ARCHITECTURE.md"', text)
        self.assertIn("can't do the job as they are (no ids, no evidence): docs/requirements.md, docs/coding-standards.md", text)
        self.assertNotIn('"prd"', text)
        self.sdd("config", "check", cwd=wt)
        self.assertIn("CLAUDE.md", self.sdd("init", "apply", cwd=wt))
        self.assertIn("nothing to update", self.sdd("init", "apply", cwd=wt))
        s = json.loads((wt / ".claude/settings.json").read_text(encoding="utf-8"))["permissions"]
        self.assertIn("Bash(pnpm lint)", s["allow"])                       # word for word: `pnpm lint *` could be anything
        self.assertIn("Bash(pnpm test *)", s["allow"])
        self.assertIn("PowerShell(sdd *)", s["allow"])
        self.assertIn("Bash(sdd config set *)", s["ask"])
        self.assertIn("Bash(git push * main)", s["deny"])

    def test_a_checkout_that_is_behind_is_told_so_and_keeps_the_rules(self):
        self.files({".sdd/config.json": json.dumps(config())})
        self.git("checkout", "-q", "-b", "setup")
        self.commit("chore: rules")
        self.git("push", "-q", "origin", "setup:main")
        self.git("checkout", "-q", "main")                                   # merged on the server, not pulled here
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.assertIn("set up already: its rules are on origin/main", self.sdd("init", "start", code=1))
        self.assertIn("Run: git pull", self.sdd("init", "status", code=1))
        self.assertIn("read from origin/main", self.sdd("doctor"))
        self.assertIn("Ticket 7", self.sdd("ticket", "show", "#7"))           # work goes on without it
        self.assertTrue(self.new_task("--ticket", "#7").is_dir())

    def test_other_long_lived_branches_are_protected_from_the_start(self):
        self.git("push", "-q", "origin", "main:staging")
        self.sdd("init", "start")
        wt = self.app / ".claude/worktrees/sdd-setup"
        self.assertEqual(json.loads(self.sdd("config", "get", "repo.protected", cwd=wt)), ["staging"])

    def test_existing_settings_and_notes_survive(self):
        self.files({".claude/settings.json": '{"model": "opus", "permissions": {"allow": ["Bash(ls)"]}}', "CLAUDE.md": "# Mine\n\nKeep me.\n", ".sdd/config.json": json.dumps(config())})
        self.sdd("init", "apply")
        s = json.loads((self.app / ".claude/settings.json").read_text(encoding="utf-8"))
        self.assertEqual((s["model"], s["permissions"]["allow"][0]), ("opus", "Bash(ls)"))
        text = (self.app / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Mine\n\nKeep me.\n"))
        self.assertEqual(text.count("## SDD workflow"), 1)


if __name__ == "__main__":
    unittest.main()
