"""Pure rules: routes, globs, comments in JSON, tables, failure parsing, language readers. No repository needed."""
import json
import unittest

from tests.helpers import PLUGIN  # noqa: F401  (puts the library on the path)
from sdd import check, config, core, deltas, detect, gate, lang, risk, trackers


class Routes(unittest.TestCase):
    cfg = config.normalise(config.defaults())

    def route(self, size, risk_=(), kind="feature", override=None):
        return config.route(self.cfg, size, risk_, kind, override)

    def test_size_decides_the_steps(self):
        self.assertEqual(self.route("XS")[1], ["develop", "finish"])
        self.assertEqual(self.route("S")[1], ["tests", "develop", "review", "finish"])
        self.assertEqual(self.route("M")[1][:2], ["spec", "design"])

    def test_any_risk_is_at_least_s_with_a_security_review(self):
        size, steps, reviews, _ = self.route("XS", ["auth"], "chore")
        self.assertEqual((size, "security" in reviews, "review" in steps), ("S", True, True))

    def test_money_and_data_get_a_second_look_for_lost_behaviour(self):
        self.assertIn("regression", self.route("S", ["money"])[2])
        self.assertIn("regression", self.route("S", ["data"])[2])
        self.assertNotIn("regression", self.route("S", ["pii"])[2])

    def test_a_person_can_choose_the_lightest_or_the_fullest_route(self):
        self.assertEqual(self.route("M", override="lite")[0], "XS")
        self.assertEqual(self.route("XS", override="full")[0], "L")
        self.assertIn("security", self.route("M", ["money"], override="lite")[2])

    def test_defaults_are_valid_apart_from_what_setup_fills(self):
        err, _ = config.problems(self.cfg)
        self.assertEqual(err, ["commands.check is empty: nothing would prove that a change works"])

    def test_broken_settings_are_named(self):
        cfg = config.normalise(config.merge(config.defaults(), {"host": {"kind": "azure-repos"}, "tracker": {"kind": "jira"}, "commands": {"check": "x"}, "pr_stages": [{"flag": "a"}, {"flag": "a"}],
                                                                "repo": {"branch_pattern": "x"}, "risk_scan": {"write_patterns": ["("]}}))
        text = "\n".join(config.problems(cfg)[0])
        for part in ("host.org_url", "tracker.base_url", "pr_stages", "{name}", "write_patterns[0]"):
            self.assertIn(part, text)

    def test_lists_replace_or_add(self):
        base = {"a": {"x": [1, 2]}, "b": [1]}
        self.assertEqual(config.merge(base, {"a": {"+x": [2, 3]}, "b": [9]}), {"a": {"x": [1, 2, 3]}, "b": [9]})
        self.assertEqual(config.merge(base, {"+b": [2], "b": [5]})["b"], [5, 2])

    def test_a_misspelled_setting_is_reported(self):
        cfg = config.normalise(config.merge(config.defaults(), {"command": {}, "commands": {"chek": "x"}}))
        text = "\n".join(config.problems(cfg)[1])
        self.assertIn("command: unknown", text)
        self.assertIn("commands.chek: unknown", text)

    def test_commands_can_differ_by_system(self):
        cfg = config.merge(config.defaults(), {"commands": {"check": {"default": "a", "windows": "b"}}})
        self.assertIn(config.command(cfg, "check"), ("a", "b"))


class Text(unittest.TestCase):
    def test_json_with_comments(self):
        text = '{ // note\n "a": "x // not a comment, \\" {", /* b */ "b": [1, 2, // last\n ], }'
        self.assertEqual(json.loads(core.strip_jsonc(text)), {"a": 'x // not a comment, " {', "b": [1, 2]})

    def test_globs(self):
        for pattern, path, want in (("**/*.test.*", "a/b.test.ts", True), ("src/{a,b}/*.ts", "src/b/x.ts", True), ("src/{a,b}/*.ts", "src/c/x.ts", False), ("docs/**", "docs/x/y.md", True),
                                    ("**/tests/**", "tests/x.py", True), ("*.md", "a/b.md", False), ("**/.env*", ".env.local", True), ("a?c", "abc", True), ("a.c", "abc", False)):
            self.assertEqual(bool(core.glob_regex(pattern).match(path)), want, (pattern, path))

    def test_task_names(self):
        self.assertEqual(core.slug("Add CSV export to the orders list!"), "add-csv-export-orders")
        self.assertEqual(core.slug("???"), "task")

    def test_table_cells_keep_pipes(self):
        row = r"| D-1 | a \| b | `x | y` | c |"
        self.assertEqual(deltas.cells(row), ["D-1", r"a \| b", r"`x \| y`", "c"])
        self.assertEqual(deltas.cells(deltas.row_text(deltas.cells(row))), deltas.cells(row))

    def test_ticket_html_and_jira_documents_become_text(self):
        self.assertEqual(trackers.plain("<div>Hello <b>x</b></div><ul><li>a&nbsp;b</li></ul>"), "Hello x\n\n- a b")
        self.assertEqual(trackers.plain("a < b and c > d"), "a < b and c > d")
        doc = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "hi"}]}, {"type": "bulletList", "content": [{"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "one"}]}]}]}]}
        self.assertEqual(trackers.adf(doc), "hi\n- one\n")

    def test_remotes(self):
        f = detect.remote_facts
        self.assertEqual(f("git@github.com:o/r.git"), {"kind": "github", "repository": "o/r"})
        self.assertEqual(f("https://me@dev.azure.com/org/My%20Project/_git/Repo"), {"kind": "azure-repos", "org_url": "https://dev.azure.com/org", "project": "My Project", "repository": "Repo"})
        self.assertEqual(f("git@ssh.dev.azure.com:v3/org/p/r")["repository"], "r")
        self.assertEqual(f("https://org.visualstudio.com/p/_git/r")["org_url"], "https://dev.azure.com/org")
        self.assertEqual(f("https://gitlab.com/g/s/r.git"), {"kind": "gitlab", "repository": "g/s/r"})
        self.assertEqual(f("https://bitbucket.org/o/r.git")["kind"], "manual")
        self.assertEqual(f("")["kind"], "manual")


class Failures(unittest.TestCase):
    SAMPLES = {
        "pytest": ("FAILED tests/test_a.py::test_x - assert 1 == 2\n1 failed, 3 passed in 0.1s", "tests/test_a.py::test_x"),
        "dotnet": ("  Failed My.OrderTests.Adds(rate: 5) [12 ms]\nFailed!  - Failed:     1, Passed:   149", "My.OrderTests.Adds(rate: 5)"),
        "jest": ("  ● cart › adds vat\n\nTests:       1 failed, 4 passed", "cart › adds vat"),
        "vitest": (" FAIL  test/cart.test.ts > cart > adds vat\n      Tests  1 failed | 3 passed (4)", "test/cart.test.ts > cart > adds vat"),
        "node": ("✖ adds vat (1.2ms)\nℹ fail 1", "adds vat"), "go": ("--- FAIL: TestVat (0.00s)", "TestVat"), "mocha": ("  1 failing\n\n  1) cart adds:\n", "cart adds"),
        "tsc": ("src/a.ts(3,5): error TS2322: Type", "src/a.ts: error TS2322"), "unittest": ("FAIL: test_x (tests.T)\nFAILED (failures=1)", "test_x (tests.T)"),
        "gradle": ("CartTest > addsVat() FAILED\n1 test completed, 1 failed", "CartTest > addsVat()"), "phpunit": ("1) Tests\\CartTest::testVat\nFailures: 1.", "Tests\\CartTest::testVat"),
        "cargo": ("test cart::vat ... FAILED\ntest result: FAILED. 0 passed; 1 failed;", "cart::vat"),
    }

    def test_every_tool_names_its_failing_test(self):
        for tool, (text, want) in self.SAMPLES.items():
            with self.subTest(tool):
                ids, total = check.failures("\x1b[31m" + text + "\x1b[0m")
                self.assertEqual(ids, {want})
                self.assertLessEqual(total, 1)

    def test_dotnet_with_several_projects_and_data_rows(self):
        text = """Passed!  - Failed:     0, Passed:    44, Skipped:     0, Total:    44, Duration: 45 ms - Unit.dll (net8.0)
  Failed ReturnsItem [641 ms]
  Error Message:
       Failed to determine the https port for redirect.
  Failed Parallel (catalog/1) [1 s]
  Failed Login (a@example.com,Pass@word1,True) [62 ms]
  Failed Adds [1 m 3 s]
  Failed Adds [< 1 ms]
Failed!  - Failed:     5, Passed:     3, Skipped:     0, Total:     8, Duration: 3 s - Api.dll (net8.0)
  Failed Other.Test [2 ms]
Failed!  - Failed:     1, Passed:     3, Skipped:     0, Total:     4, Duration: 3 s - Web.dll (net8.0)
"""
        self.assertEqual(check.failures(text), ({"ReturnsItem", "Parallel (catalog/1)", "Login (a@example.com,Pass@word1,True)", "Adds", "Adds (#2)", "Other.Test"}, 6))
        self.assertEqual(check.failures("failed My.Test(x: 1) (12ms)\nTest summary: total: 5, failed: 1, succeeded: 4"), ({"My.Test(x: 1)"}, 1))

    def test_failures_printed_twice_count_once(self):
        self.assertEqual(check.failures("  ● a › b\n  ● a › c\n\nSummary of all failing tests\n  ● a › b\n  ● a › c\nTests:  2 failed, 1 passed"), ({"a › b", "a › c"}, 2))

    def test_new_trouble_is_seen_whatever_the_numbers(self):
        before = check.suspects("app/a.py:12: error: bad\nok in 0.1s")
        self.assertEqual(check.suspects("/other/dir/a.py:99: error: bad"), before)
        self.assertTrue(check.suspects("./x.go:3:5: undefined: foo") - before)


class Languages(unittest.TestCase):
    TS = '''import { chargeCard, getRate as rate } from "../billing/charge";
const { refund } = require("./refund");
export async function createOrder(o: { id: string }): Promise<{ ok: boolean }> {
  const s = `x ${o.id ? `{ ${o.id}` : "}"} {`;
  if (o.id) { return { ok: true }; }
  return { ok: false };
}
const add = (a: number, b: number) => a + b
const total = (1 + 2)
export const pay = async ({ id }: { id: string }) => {
  const re = /[{}]/g;
  return refund(id);
};
class Cart {
  constructor(private readonly payments: PaymentService) { }
  async checkout(user: User): Promise<void> {
    items.forEach((x) => { this.payments.capture(x); });
  }
}
describe("cart", () => { it("works", () => { expect(1).toBe(1); }); });
app.post('/pay/:id', async (req, res) => {
  res.json({});
});
'''

    def test_typescript(self):
        ts = lang.for_path("a.tsx")
        self.assertEqual(ts.functions(self.TS), [("createOrder", 3, 7), ("add", 8, 8), ("pay", 10, 13), ("checkout", 16, 18), ("POST /pay/:id", 21, 23)])
        self.assertEqual(ts.imports(self.TS)[0], ("../billing/charge", {"chargeCard": "chargeCard", "rate": "getRate"}))
        self.assertEqual(ts.receivers(self.TS, {"PaymentService"}), {"payments"})

    def test_csharp(self):
        src = 'class A : IA {\n  private readonly IPay _pay;\n  public A(IPay pay) { _pay = pay; }\n  public async Task<int> Go(string s = "}{") {\n    var x = @"a "" {";\n    async Task Inner() { }\n    return 1;\n  }\n  public int Two => 2;\n  public string Say(int a) => $"x {a}";\n}'
        cs = lang.for_path("A.cs")
        self.assertEqual([f[0] for f in cs.functions(src)], ["A", "Go", "Say"])
        self.assertEqual(cs.functions(src)[1][1:], (4, 8))
        self.assertEqual(cs.receivers(src, {"IPay"}), {"_pay", "pay"})
        self.assertIn("IA", cs.declared(src)[0])

    def test_others(self):
        py = 'class S:\n    @route("/x")\n    async def pay(self, p: Payment):\n        """{"""\n        return 1\n\ndef top(a,\n        b):\n    return a\n'
        self.assertEqual(lang.for_path("a.py").functions(py), [("pay", 2, 5), ("top", 7, 9)])
        self.assertEqual(lang.for_path("a.py").functions(py + "def broken(:\n    x\n")[0][0], "pay")
        go = 'package x\nfunc (s *Svc) Pay(p *bill.Payment) error {\n\tfmt.Println("{")\n\treturn nil\n}\nfunc Free[T any](x T) T { return x }\n'
        self.assertEqual(lang.for_path("a.go").functions(go), [("Pay", 2, 5), ("Free", 6, 6)])
        java = "public class A {\n  @Override\n  public Order place(Order o) throws IOException {\n    return o;\n  }\n  void quiet(int a) {\n    x();\n  }\n}"
        self.assertEqual([f[0] for f in lang.for_path("A.java").functions(java)], ["place", "quiet"])
        self.assertEqual(lang.for_path("a.rb").functions("class A\n  def pay(x)\n    if x\n    end\n  end\nend"), [("pay", 2, 5)])
        self.assertEqual(lang.for_path("a.php").functions("<?php\nclass A {\n  public function pay(P $p): void { # {\n    x();\n  }\n}"), [("pay", 3, 5)])
        self.assertIsNone(lang.for_path("a.txt"))

    def test_reading_is_not_writing(self):
        got = [risk.is_read(n, ["get", "is", "has", "to", "check", "find", "list"]) for n in ("getTotal", "is_valid", "FindById", "list", "issueRefund", "hashPassword", "topUp", "checkout")]
        self.assertEqual(got, [True] * 4 + [False] * 4)


class ShellLines(unittest.TestCase):
    def test_commands_are_found_wherever_they_hide(self):
        for line in ("git push origin x", "cd a && git push origin x", "FOO=1 timeout 30 git push origin x", 'bash -lc "git push origin x"', "echo $(git push origin x)", "true; git push origin x",
                     "if true; then git push origin x; fi", "env A=b git push origin x", "echo `git push origin x`", "/usr/bin/git push origin x", "git.exe push origin x"):
            with self.subTest(line):
                self.assertIn(["git", "push", "origin", "x"], gate.commands(line))

    def test_text_is_not_a_command(self):
        for line in ("cat <<'E'\ngit push --force\nE", 'git commit -m "git push --force"', "echo 'git push'"):
            with self.subTest(line):
                self.assertNotIn("push", [w[1] for w in gate.commands(line) if w[0] == "git" and len(w) > 1])


if __name__ == "__main__":
    unittest.main()
