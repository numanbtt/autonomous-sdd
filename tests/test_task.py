"""One task's whole life on a throwaway repository, with stand-ins for gh, az and glab."""
import json
import os
import re
import shutil
import subprocess
import threading
import unittest

from tests.helpers import PRD, Lab, config
from sdd import gate

NEW_TEST = '''

class Checkout(unittest.TestCase):
    def test_empty_order_is_refused(self):
        orders.ORDERS["e"] = []
        with self.assertRaises(ValueError):
            orders.checkout("e")
        self.assertNotIn(("checkout", "e"), orders.AUDIT)
'''
FIX = ('    total = order_total(order_id)\n', '    if not ORDERS[order_id]:\n        raise ValueError("the order is empty")\n    total = order_total(order_id)\n')
PR_MD = """title: fix(orders): refuse to check out an empty order

## In short
An empty order can't be checked out any more. Until now it charged nothing and confused accounting.

## What I need from you
A close look at one early exit; the rest is small.

## Try it
1. Check out an order without items → it is refused, and nothing is recorded.

## Look closely at
- `checkout` in `shop/orders.py`: every way into it now passes the new check.
"""


class Walk(Lab):
    """Helpers that take a task to a certain point."""
    ticket, pr_text = "#7", PR_MD

    def start(self, *args, **kw):
        self.wt = self.new_task("--ticket", self.ticket, "--mode", "autopilot", *args, **kw)
        self.dir = f"docs/features/{self.wt.name}"
        return self.wt

    def s(self, *args, **kw):
        return self.sdd(*args, cwd=self.wt, **kw)

    def state(self):
        return json.loads((self.wt / self.dir / "task.json").read_text(encoding="utf-8"))

    def criteria(self, text="- [ ] AC1 — Given an empty order, when it is checked out, then it is refused and nothing is recorded\n", deltas="### RESOLVED\n- D-ORD-01 — fix: checkout refuses an empty order\n"):
        p = self.wt / self.dir / "task.md"
        body = p.read_text(encoding="utf-8")
        body = body.replace("With several tickets, tag each one: - [ ] AC2 (KEY-7) — ... -->\n", "-->\n" + text).replace("sdd template spec -->\nNone.\n", "sdd template spec -->\n" + deltas)
        p.write_text(body, encoding="utf-8")
        self.s("deltas", "check")
        self.s("save", "-m", "docs: criteria")

    def write_tests(self):
        p = self.wt / "tests/test_orders.py"
        p.write_text(p.read_text(encoding="utf-8") + NEW_TEST, encoding="utf-8")
        self.commit("test(orders): an empty order is refused", cwd=self.wt)
        self.s("step", "done", "tests")

    def build(self):
        self.edit("shop/orders.py", *FIX, root=self.wt)
        self.commit("fix(orders): refuse an empty order", cwd=self.wt)
        self.s("check")

    def answer(self, kind, findings=(), verdict="intended", spawn=False):
        """A complete review, built from what the brief asks for."""
        brief = self.s("review", "brief", "--kind", kind, spawn=spawn)
        ids = re.findall(r"^([RET]\d+) \S+:\d+", brief, re.M)
        data = {"summary": "Read the whole change and the code around it; it does what it says.", "findings": list(findings), "checked": ["who may call checkout"],
                "ac": {a: {"covered": True, "by": "tests/test_orders.py: test_empty_order_is_refused"} for a in re.findall(r"^  (AC\d+):", brief, re.M)},
                "ledger": {i: {"verdict": verdict, "note": "AC1 asks for exactly this new refusal"} for i in ids}}
        return self.s("review", "submit", "--kind", kind, stdin="Here it is:\n```json\n" + json.dumps(data) + "\n```", spawn=spawn)

    def reviews(self):
        for kind in self.state()["reviews"]:
            self.answer(kind)
        self.s("step", "done", "review")

    def finish(self):
        self.s("ac", "prove", "AC1", "--by", "tests/test_orders.py: test_empty_order_is_refused")
        self.s("deltas", "apply")
        self.files({self.dir + "/pr.md": self.pr_text}, root=self.wt)
        self.s("learn", "--note", "smooth")
        self.s("step", "done", "finish")

    def whole(self, *args, **kw):
        self.start("--risk", "money", *args, **kw)
        self.criteria()
        self.write_tests()
        self.build()
        self.s("step", "done", "develop")
        self.reviews()
        self.finish()
        return self.wt


class Life(Walk):
    def test_from_ticket_to_pull_request(self):
        self.assertIn("Also for guests", self.sdd("ticket", "show", "#7"))
        self.start("--risk", "money")
        self.assertEqual(self.state()["tickets"][0]["title"], "Ticket 7")
        self.assertIn("write the acceptance criteria", self.s("next"))
        self.criteria()
        out = self.s("next")
        self.assertIn("sdd:test-author", out)
        self.assertIn("must reproduce it", out)
        self.write_tests()
        self.assertIn("sdd:step-runner", self.s("next"))
        self.assertIn("check has not passed", self.s("step", "done", "develop", code=1))
        self.build()
        self.s("step", "done", "develop")
        out = self.s("next")
        self.assertIn("Launch these 3 agents in ONE message", out)
        for who in ("sdd:code-reviewer", "sdd:regression-reviewer", "sdd:security-reviewer"):
            self.assertIn(who, out)
        self.reviews()
        self.assertIn("step finish is not done", self.s("pr", "ready", code=1))
        self.finish()
        prd = (self.wt / "docs/prd.md").read_text(encoding="utf-8")
        self.assertIn("| fixed 2030-01-31 (refuse-empty-orders) |", prd)
        self.assertIn("[Fixed D-ORD-01]", (self.wt / "docs/architecture.md").read_text(encoding="utf-8"))
        self.assertIn("sdd pr open", self.s("next"))
        out = self.s("pr", "open")
        self.assertIn("https://github.com/acme/shop/pull/1", out)
        pr = self.server()["prs"][0]
        self.assertEqual((pr["title"], pr["draft"], pr["base"]), ("fix(orders): refuse to check out an empty order (#7)", False, "main"))
        for part in ("Closes #7 · 2 lines of code in 1 file, 8 lines of tests · touches money", "what proves it: 1 of 1 by a test", "Regression review: nothing found", "`shop/orders.py` `checkout()`",
                     "Three independent reviews (correctness, lost behaviour and security) found nothing that had to change."):
            self.assertIn(part, pr["body"])
        self.assertTrue(pr["body"].split("\n")[1].startswith("An empty order can't be checked out any more."))        # the first thing anybody reads
        self.assertEqual(self.git("status", "--porcelain", cwd=self.wt), "")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.wt), self.git("rev-parse", f"origin/{pr['head']}", cwd=self.wt))
        self.assertIn("updated", self.s("pr", "open"))                       # again: updates, never a second one
        self.assertEqual(len(self.server()["prs"]), 1)
        self.assertIn("shop/orders.py:9", self.s("pr", "comments"))
        self.assertNotIn("old", self.s("pr", "comments"))
        self.files({"answer.md": "Renamed, and explained at the line."})
        self.s("pr", "answer", "--file", str(self.app / "answer.md"))
        self.assertIn("Renamed, and explained", self.server()["answers"][0])
        self.assertIn("no new comments", self.s("pr", "comments"))              # the next round starts after our answer
        self.assertIn("why?", self.s("pr", "comments", "--all"))
        stats = self.s("stats")
        self.assertIn("| S | autopilot | 1 |", stats)

    def test_a_ticket_is_the_same_however_it_is_written(self):
        self.sdd("ticket", "show", "7")
        for i, way in enumerate(("7", "#7", "https://github.com/acme/shop/issues/7", "acme/shop#7")):
            self.ticket = way
            self.start(title=f"Variant number {i}")
            self.assertEqual({k: self.state()["tickets"][0][k] for k in ("key", "id", "title")}, {"key": "#7", "id": "7", "title": "Ticket 7"})
        self.files({"t.md": "From somewhere else"})
        self.sdd("ticket", "import", "HELP-9", "--title", "A mail", "--file", "t.md")
        self.ticket = "HELP-9"
        self.start(title="From a mail")
        self.assertEqual(self.state()["tickets"][0]["title"], "A mail")

    def test_blocking_decisions_make_a_draft_until_a_person_resolves_them(self):
        self.whole()
        self.s("decide", "--question", "Refuse or warn?", "--decision", "Refuse", "--if-wrong", "checkout()")      # no source named: blocking
        self.s("decide", "--question", "Error type?", "--decision", "ValueError", "--basis", "precedent § 4", "--confidence", "high")
        self.s("task", "approve", "--why", "money: refuse, don't recalculate")
        self.assertIn("| Approved by a person | money: refuse", self.s("task", "show"))
        out = self.s("pr", "open")
        self.assertIn("(draft)", out)
        pr = self.server()["prs"][0]
        self.assertTrue(pr["draft"])
        self.assertIn("**Please decide before this is merged** (here, or with `/sdd:resume refuse-empty-orders`):\n1. **Refuse or warn?** For now: refuse", pr["body"])
        self.assertIn("| ValueError | precedent § 4 |", pr["body"].split("1 smaller decision made along the way")[1])
        self.assertIn("#1", self.s("pr", "publish", code=1))
        self.s("decide", "--resolve", "1", "--decision", "yes, refuse")
        self.s("save", "-m", "docs: resolved")
        self.s("pr", "open")
        body = self.server()["prs"][0]["body"]
        self.assertNotIn("Please decide", body)
        self.assertIn("1 question a person has settled</summary>\n\n- Refuse or warn? → Refuse (yes, refuse)", body)
        self.s("pr", "publish")
        self.assertFalse(self.server()["prs"][0]["draft"])
        self.assertEqual(self.git("status", "--porcelain", cwd=self.wt), "")

    def test_changed_rules_and_weaker_tests_are_shown_first(self):
        self.files({"package.json": json.dumps({"scripts": {"test": "vitest run", "lint": "eslint ."}}), "scripts/check.sh": "exit 0\n"})
        self.sdd("config", "set", 'commands.check="npm test --if-present >/dev/null; sh scripts/check.sh"')
        self.commit("chore: node")
        self.git("push", "-q", "origin", "main")
        self.start("--risk", "money,infra")
        self.criteria()
        self.edit("tests/test_orders.py", "        self.assertEqual(orders.create_order(\"a\", [(2, 3)]), 6)\n", "        orders.create_order(\"a\", [(2, 3)])\n", root=self.wt)
        self.write_tests()
        self.files({"package.json": json.dumps({"scripts": {"test": "true", "lint": "eslint . --fix"}}), "scripts/check.sh": "true\n"}, root=self.wt)
        self.build()
        self.s("config", "set", "size.S.files=9")
        self.s("save", "-m", "rules")
        self.s("check")
        self.s("step", "done", "develop")
        self.reviews()
        self.finish()
        out = self.s("pr", "open", "--dry-run")
        top = out[:out.index("## Try it")]
        for part in ("rules it was checked by. Please look at that first", "`.sdd/config.json`: the rules", "script `test`: was `vitest run`, is `true`", "`scripts/check.sh`: part of the check"):
            self.assertIn(part, top)
        self.assertNotIn("lint", top)
        self.assertIn("**Existing tests were changed**", out)
        self.assertIn("- `tests/test_orders.py`", out[out.index("Existing code and tests that work differently now"):])

    def test_a_replaced_decision_is_not_shown_again(self):
        self.whole()
        self.s("decide", "--question", "Which way?", "--decision", "The first way", "--basis", "x")
        self.s("decide", "--question", "Which way now?", "--decision", "The second way", "--basis", "spec", "--confidence", "high", "--replaces", "1")
        out = self.s("pr", "open")
        self.assertNotIn("(draft)", out)
        self.assertNotIn("The first way", self.server()["prs"][0]["body"])
        self.assertIn("The second way", self.server()["prs"][0]["body"])
        self.assertIn("replaced by 2", self.s("task", "show"))

    def test_one_commit_for_each_step(self):
        self.whole()
        subjects = self.git("log", "--format=%s", "origin/main..HEAD", cwd=self.wt).split("\n")
        self.assertEqual([s for s in reversed(subjects)], ["docs: criteria", "test(orders): an empty order is refused", "docs: tests of refuse-empty-orders", "fix(orders): refuse an empty order", "docs: develop of refuse-empty-orders",
                                                          "docs: review of refuse-empty-orders", "docs: finish of refuse-empty-orders"])

    def test_a_team_with_its_own_way_of_writing_titles(self):
        self.sdd("config", "set", "commits.title_pattern=\"^[A-Z]\"", "commits.title_example=\"Refuse empty orders\"", "commits.docs_message=\"[{ticket}] {what}\"")
        self.commit("chore: house rules")
        self.git("push", "-q", "origin", "main")
        with self.assertRaises(AssertionError) as refused:                   # noticed while finishing, not only at the pull request
            self.whole()
        self.assertIn("isn't written the way this project does it", str(refused.exception))
        self.pr_text = PR_MD.replace("title: fix(orders): refuse", "title: Refuse")
        self.finish()
        self.s("pr", "open")
        self.assertEqual(self.server()["prs"][0]["title"], "Refuse to check out an empty order (#7)")
        self.assertIn("[#7] finish of refuse-empty-orders", self.git("log", "--format=%s", cwd=self.wt))

    def test_no_drafts_on_this_plan(self):
        self.whole()
        self.server(no_drafts=True)
        self.s("decide", "--question", "Sure?", "--decision", "Yes")
        out = self.s("pr", "open")
        self.assertIn("says not to merge yet", out)
        self.assertTrue(self.server()["prs"][0]["title"].startswith("[do not merge yet] "))


class Gates(Walk):
    def test_steps_refuse_what_is_not_finished(self):
        self.start(size="M")
        self.assertIn("spec.md does not exist", self.s("step", "done", "spec", code=1))
        self.files({self.dir + "/spec.md": self.sdd("template", "spec")}, root=self.wt)
        self.assertIn("blank(s)", self.s("step", "done", "spec", code=1))
        self.assertIn("spec comes first", self.s("step", "done", "design", code=1))
        spec = "# X — spec\n\n## Problem\nA.\n\n## Acceptance criteria\n- [ ] AC1 — Given a, when b, then c\n\n## Requirement deltas\n{}\n"
        self.files({self.dir + "/spec.md": spec.format("### MODIFIED\n- FR-ORD-002\n  - before: | FR-ORD-002 | Old text. | – | `x` |\n  - after:  | FR-ORD-002 | New. | – | TBD |")}, root=self.wt)
        self.assertIn("stale", self.s("step", "done", "spec", code=1))
        row = next(l for l in PRD.split("\n") if l.startswith("| FR-ORD-002"))
        self.files({self.dir + "/spec.md": spec.format(f"### MODIFIED\n- FR-ORD-002\n  - before: {row}\n  - after:  | FR-ORD-002 | Checkout refuses an empty order. | – | TBD |\n### ADDED\n- after FR-ORD-002\n  | FR-ORD-+1 | New. | a \\| b | TBD |")}, root=self.wt)
        self.s("step", "done", "spec")
        self.files({self.dir + "/design.md": "# X — design\n\n## Impact\nNobody.\n\n## Tests\nNothing here.\n\n## Tasks\n- [ ] T1 — do it\n"}, root=self.wt)
        self.assertIn("AC1 will be tested", self.s("step", "done", "design", code=1))
        self.edit(self.dir + "/design.md", "Nothing here.", "AC1: tests/test_orders.py", root=self.wt)
        self.s("step", "done", "design")
        self.assertIn("still says TBD", self.s("deltas", "apply", code=1))
        self.s("decide", "--question", "Too strict?", "--decision", "No, see FR-ORD-+1", "--basis", "x", "--if-wrong", "FR-ORD-+1 in spec.md")
        p = self.wt / self.dir / "spec.md"
        p.write_text(p.read_text(encoding="utf-8").replace("| TBD |", "| `shop/orders.py#checkout` |"), encoding="utf-8")
        self.s("deltas", "apply")
        self.assertIn("| FR-ORD-003 | New. | a \\| b | `shop/orders.py#checkout` |", (self.wt / "docs/prd.md").read_text(encoding="utf-8"))
        self.assertEqual(self.state()["decisions"][0]["if_wrong"], "FR-ORD-003 in spec.md")       # the real number everywhere
        self.assertNotIn("FR-ORD-+1", p.read_text(encoding="utf-8"))

    def test_unplanned_risk_and_size_stop_the_build_step(self):
        self.start()
        self.criteria(deltas="None.\n")
        self.write_tests()
        self.build()
        self.assertIn("touches money", self.s("step", "done", "develop", code=1))
        self.s("task", "escalate", "--risk", "money", "--why", "checkout charges")
        self.assertEqual(self.state()["reviews"], ["code", "regression", "security"])
        self.files({"shop/big.py": "x = 1\n" * 300}, root=self.wt)
        self.commit("feat: big", cwd=self.wt)
        self.s("check")
        self.assertIn("size M change, over route S", self.s("step", "done", "develop", code=1))
        self.s("task", "escalate", "--size", "M", "--why", "more code than planned")
        self.s("step", "done", "develop")
        self.assertEqual((self.state()["route"], self.state()["steps"]["spec"]), ("M", "skipped"))     # nobody writes a spec after the code

    def test_a_weak_review_is_refused(self):
        self.start("--risk", "money")
        self.criteria()
        self.write_tests()
        self.edit("shop/orders.py", '    total = order_total(order_id)\n    AUDIT.append(("checkout", order_id))\n', '    if not ORDERS[order_id]:\n        raise ValueError("empty")\n    total = order_total(order_id)\n', root=self.wt)
        self.commit("fix(orders): refuse an empty order", cwd=self.wt)          # planted: the audit entry is gone, tests are green
        self.s("check")
        self.s("step", "done", "develop")
        brief = self.s("review", "brief", "--kind", "regression")
        self.assertRegex(brief, r"R1 shop/orders\.py:\d+ checkout\(\): code removed or changed\n    - AUDIT\.append")
        out = self.s("review", "submit", "--kind", "regression", stdin='{"summary": "Looks good to me overall.", "findings": []}', code=1)
        self.assertIn("ledger: no answer for R1", out)
        self.assertIn("needs a finding", self.s("review", "submit", "--kind", "regression", code=1, stdin='{"summary": "The audit entry of a checkout is lost.", "findings": [], "ledger": {"R1": {"verdict": "broken", "note": "nobody records it now"}}}'))
        f = {"severity": "high", "file": "shop/orders.py", "line": 18, "title": "Checkout is no longer audited", "why": "accounting misses it", "fix": "restore the line"}
        self.s("review", "submit", "--kind", "regression", stdin=json.dumps({"summary": "The audit entry of a checkout is lost.", "findings": [f], "ledger": {"R1": {"verdict": "broken", "note": "nobody records it now"}}}))
        self.answer("code")
        self.answer("security")
        self.assertIn("review/fix", self.s("next"))
        self.assertIn("fix it, or reject it", self.s("review", "resolve", "F1", "--as", "deferred", "--note", "later is fine, really", code=1))
        self.assertIn("nothing has changed since", self.s("review", "resolve", "F1", "--as", "fixed", "--note", "restored the line", code=1))
        self.edit("shop/orders.py", "    total = order_total(order_id)\n", '    total = order_total(order_id)\n    AUDIT.append(("checkout", order_id))\n', root=self.wt)
        self.commit("fix(orders): keep the audit entry (review)", cwd=self.wt)
        self.assertIn("say what you did", self.s("review", "resolve", "F1", "--as", "fixed", code=1))
        self.s("review", "resolve", "F1", "--as", "fixed", "--note", "restored the line")
        self.assertIn("followup", self.s("review", "status", code=1))           # a serious finding was fixed: somebody looks again
        self.answer("followup", verdict="kept")
        self.assertIn("check has not passed", self.s("step", "done", "review", code=1))
        self.s("check")
        self.s("step", "done", "review")

    def test_rejecting_a_serious_finding_asks_a_person(self):
        self.start("--risk", "money")
        self.criteria()
        self.write_tests()
        self.build()
        self.s("step", "done", "develop")
        self.answer("code", [{"severity": "critical", "file": "shop/orders.py", "line": 1, "title": "Wrong", "why": "x", "fix": "y"}])
        self.answer("security")
        self.answer("regression")
        self.s("review", "resolve", "F1", "--as", "rejected", "--note", "the caller already checks this, see line 9")
        d = self.state()["decisions"][0]
        self.assertTrue(d["blocking"])
        self.s("step", "done", "review")

    def test_three_reviewers_submit_at_the_same_moment(self):
        self.start("--risk", "money")
        self.criteria()
        self.write_tests()
        self.build()
        self.s("step", "done", "develop")
        kinds, errors = self.state()["reviews"], []

        def one(k):
            try:
                self.answer(k, spawn=True)
            except AssertionError as e:
                errors.append(e)
        jobs = [threading.Thread(target=one, args=(k,)) for k in kinds]
        [j.start() for j in jobs]
        [j.join() for j in jobs]
        self.assertEqual(errors, [])
        self.assertEqual(sorted(r["kind"] for r in self.state()["review_log"]), sorted(kinds))

    def test_code_changed_after_the_review_is_looked_at_again(self):
        self.whole()
        self.files({"shop/extra.py": "def late():\n" + "    x = 1\n" * 25}, root=self.wt)
        self.commit("feat: late addition", cwd=self.wt)
        out = self.s("pr", "open", code=1)
        self.assertIn("changed after the review (shop/extra.py)", out)
        self.assertIn("check has not passed", out)
        self.assertIn("review brief --kind followup", self.s("next"))            # `next` and `pr open` agree
        self.answer("followup", verdict="kept")
        self.assertIn("Run: sdd check", self.s("next"))
        self.s("check")
        self.assertIn("sdd pr open", self.s("next"))
        self.s("pr", "open")

    def test_xs_is_short_and_a_risk_makes_it_longer(self):
        self.start(size="XS", kind="chore", title="Rename the readme")
        self.assertIn("step develop", self.s("next"))
        self.edit("README.md", "# Shop", "# The shop", root=self.wt)
        self.commit("docs: rename", cwd=self.wt)
        self.s("check")
        self.s("step", "done", "develop")
        self.assertIn("step finish", self.s("next"))

    def test_a_small_task_that_turns_out_risky_still_gets_tests_and_reviews(self):
        self.start(size="XS", kind="chore", title="Tidy checkout")
        self.edit("shop/orders.py", *FIX, root=self.wt)
        self.commit("fix(orders): refuse an empty order", cwd=self.wt)
        self.s("check")
        self.assertIn("touches money", self.s("step", "done", "develop", code=1))
        self.assertIn("tests now comes before develop", self.s("task", "escalate", "--risk", "money", "--why", "checkout charges"))
        self.assertIn("write the acceptance criteria", self.s("next"))
        self.criteria()
        self.assertIn("sdd:test-author", self.s("next"))
        self.write_tests()
        self.s("check")
        self.s("step", "done", "develop")
        self.reviews()

    def test_the_tests_step_needs_tests_or_a_reason(self):
        self.start()
        self.criteria()
        self.assertIn("no test file was added", self.s("step", "done", "tests", code=1))
        self.assertIn("say why", self.s("step", "skip", "tests", code=1))
        self.s("step", "skip", "tests", "--why", "only a comment changes")
        self.assertIn("can't be skipped", self.s("step", "skip", "review", "--why", "in a hurry", code=1))


class Guard(Walk):
    def test_pushes(self):
        self.assertIn("nobody pushes straight to main", self.hook("git push origin main"))
        self.assertIn("nobody pushes straight to main", self.hook("git push"))
        self.assertIn("nobody pushes straight to main", self.hook("git push origin HEAD:main"))
        self.assertIn("nobody pushes straight to main", self.hook(f"cd {self.app} && git push origin HEAD:refs/heads/main", cwd=self.tmp))
        self.assertIn("nobody pushes straight to main", self.hook(f"git -C {self.app} push origin main", cwd=self.tmp))
        self.assertEqual(self.hook("git push --dry-run origin main"), "")
        self.git("branch", "other")
        self.assertEqual(self.hook("git push origin other"), "")
        for bad in ("git push --force origin other", "git push -f origin other", "git push origin +other", "git push origin :other", "git push --delete origin other", "git push --all", "git push --mirror origin",
                    "git push --force-with-lease origin other", "git push --no-verify origin other"):
            with self.subTest(bad):
                self.assertNotEqual(self.hook(bad), "")

    def test_pushes_that_hide_behind_configuration(self):
        self.git("config", "alias.p", "push origin")
        self.git("config", "alias.ship", "!git push origin HEAD:main")
        self.git("checkout", "-q", "-b", "side", "origin/main")                       # its upstream is main
        for bad in ("git push origin HEAD:heads/main", "env -u GITHUB_TOKEN git push origin main", "(cd /tmp && ls); git push origin main", "git push origin main 2>&1 | tail -3", "git push origin main>push.log", "nice -n 10 git push origin main",
                    "git p main", "git ship", "git -c alias.x=push x origin main", "echo main | xargs git push origin main", "pushd . && git push origin main"):
            with self.subTest(bad):
                self.assertIn("nobody pushes straight to main", self.hook(bad))
        self.assertEqual(self.hook("git push origin side"), "")
        self.git("config", "push.default", "upstream")
        self.assertIn("nobody pushes straight to main", self.hook("git push"))
        self.git("config", "push.default", "matching")
        self.assertIn("Name it", self.hook("git push"))
        self.assertEqual(self.hook("git unknown-thing main"), "")

    def test_history_and_merges(self):
        for bad in ("git reset --hard HEAD~1", "git commit --amend -m x", "git commit -nm x", "git commit --no-verify -m x", "git tag v1", "git rebase origin/main",
                    "gh pr merge 3 --squash", "gh pr review 3 --approve", "gh api -X PUT repos/a/b/pulls/3/merge", "glab mr merge 3", "glab mr approve 3", "az repos pr set-vote --id 3 --vote approve",
                    "az repos pr update --id 3 --status completed", "az repos pr update --id 3 --auto-complete true", "gh release create v1", "gh repo delete a/b --yes", "gh api -X DELETE repos/a/b/git/refs/heads/x",
                    "gh api --method PUT repos/a/b/contents/x.md -f content=x", "gh api graphql -f query='mutation { mergePullRequest(input: {}) { x } }'", "az repos ref delete --name heads/x", "gh pr merge --auto 3",
                    "az devops invoke --area git --resource pullRequests --http-method PATCH --route-parameters a=b", "glab api -X POST projects/1/repository/commits", "HUSKY=0 git commit -m x", "git -c core.hooksPath=/dev/null commit -m x", "SKIP=lint git commit -m x", "gh api repos/a/b/pulls/3/reviews -f event=APPROVE",
                    "gh api graphql -f query='mutation { addPullRequestReview(input: {}) { x } }'", "az repos policy create --x", "git push origin --follow-tags"):
            with self.subTest(bad):
                self.assertNotEqual(self.hook(bad), "")
        for good in ("git status", "git commit -m 'never git push --force'", "git tag", "git tag -l", "git reset HEAD x", "gh pr view 3", "gh pr review 3 --comment -b hi", "az repos pr list", "git log --oneline",
                     "echo 'git push origin main'", "git fetch origin main", "git merge origin/main", "git stash", "gh api repos/a/b/git/refs", "gh release list", "gh issue create -t x -b y", "gh pr comment 3 -b ok", "gh repo view a/b", "gh run view 3",
                     "az repos ref list", "az repos show --repository x", "git log --grep push", "git config push.default simple", "git commit -m 'docs: never use `git push --force` here'",
                     "git commit -m \"$(cat <<'MSG'\nfix: x\n\nNever `git reset --hard`; git push --force is off.\nMSG\n)\"", "sdd review submit --kind code <<'JSON'\n{\"why\": \"runs `git push origin main`\"}\nJSON",
                     "# don't push yet\ngit status", "git tag --sort=-v:refname", "gh api repos/o/r/pulls/3/reviews", "az repos policy list", "git show HEAD > /tmp/x 2>&1", "git pull", "git pull origin main", "npm test # then git push --force",
                     "gh issue comment 3 -b 'please git push origin main'"):
            with self.subTest(good):
                self.assertEqual(self.hook(good), "")

    def test_tools_of_connected_servers(self):
        ask = lambda name, **given: self.inside(["hook", "pre-tool"], str(self.tmp), self.env, json.dumps({"cwd": str(self.app), "tool_name": name, "tool_input": given}))  # noqa: E731
        for name, given in (("mcp__github__merge_pull_request", {"pullNumber": 3}), ("mcp__github__push_files", {"branch": "main"}), ("mcp__azure-devops__repo_pull_request_write", {"action": "update", "status": "Completed"}),
                            ("mcp__github__pull_request_review_write", {"event": "APPROVE"}), ("mcp__github__update_pull_request", {"state": "closed"})):
            self.assertEqual(ask(name, **given)[0], 2, name)
        for name, given in (("mcp__github__get_pull_request", {"pullNumber": 3}), ("mcp__azure-devops__wit_get_work_item", {"id": 3}), ("mcp__github__update_pull_request", {"title": "x", "state": "open"}), ("mcp__slack__send_message", {"text": "merge it"})):
            self.assertEqual(ask(name, **given)[0], 0, name)

    def test_powershell_paths(self):
        self.assertIn(["git", "-C", "C:\\work\\app", "push"], gate.commands("cd C:\\work; git -C C:\\work\\app push", ""))

    def test_an_unproven_task_stays_here(self):
        self.start()
        self.criteria()
        self.write_tests()
        branch = self.state()["branch"]
        out = self.hook(f"git push -u origin {branch}", cwd=self.wt)
        self.assertIn("full check has not passed", out)
        self.assertIn("isn't ready", self.hook(f"git push origin {branch}", cwd=self.app))   # from the main checkout too
        self.build()
        self.assertIn("touches money", self.hook("git push -u origin HEAD", cwd=self.wt))
        self.s("task", "escalate", "--risk", "money", "--why", "checkout charges")
        self.assertIn("the security review has not run", self.hook("git push -u origin HEAD", cwd=self.wt))      # sensitive: only after its reviews
        self.assertIn("sdd pr open", self.hook("gh pr create --fill", cwd=self.wt))
        self.assertIn("sdd pr open", self.hook(f"az repos pr create --source-branch {branch} --target-branch main"))
        for hidden in ('git push -u origin "$(git branch --show-current)"', "git push origin 2>&1 | tail -5", "git push > push.log 2>&1", "(cd /tmp && ls); git push -u origin HEAD", "git branch x && git push origin x",
                       "bash <<'E'\ngit push -u origin HEAD\nE"):
            with self.subTest(hidden):
                self.assertIn("isn't ready", self.hook(hidden, cwd=self.wt))
        self.assertIn("in a variable", self.hook('B=$(git branch --show-current) && git push -u origin "$B"', cwd=self.wt))
        self.s("step", "done", "develop")
        self.reviews()
        self.assertEqual(self.hook("git push -u origin HEAD", cwd=self.wt), "")

    def test_a_lost_or_broken_task_folder_does_not_open_the_gate(self):
        self.start()
        branch = self.state()["branch"]
        state = self.wt / self.dir / "task.json"
        good = state.read_text(encoding="utf-8")
        state.write_text(good[:200], encoding="utf-8")
        self.assertIn("state can't be read", self.hook(f"git push origin {branch}"))
        state.write_text(good, encoding="utf-8")
        shutil.rmtree(self.wt)
        self.assertIn("state can't be read", self.hook(f"git push origin {branch}"))
        self.assertIn("no open tasks", self.sdd("task", "list"))
        self.files({".sdd/config.json": json.dumps(config(repo={"remote": "origin", "base_branch": "main", "protected": None}))})
        self.assertNotEqual(self.hook("git push origin main"), "")                  # a config that breaks the guard doesn't open it either

    def test_the_guard_works_in_a_checkout_without_the_config(self):
        self.git("checkout", "-q", "-b", "old", "HEAD")
        self.git("rm", "-rqf", ".sdd", "--cached")
        shutil.rmtree(self.app / ".sdd")
        self.commit("chore: older than the setup")
        for bad in ("git push --force origin main", "gh pr merge 3 --squash", "git reset --hard"):
            self.assertNotEqual(self.hook(bad), "", bad)


class Quiet(Lab):
    setup = False

    def test_other_repositories_are_left_alone(self):
        for text in ("git push origin main", "git push --force", "gh pr merge 1", "git reset --hard"):
            self.assertEqual(self.hook(text), "")
        self.assertIn("not set up", self.sdd("task", "new", "--title", "x", "--size", "S", code=2))


class BaseMoves(Walk):
    def test_new_work_on_the_base_branch_is_merged_and_checked(self):
        self.whole()
        self.files({"shop/other.py": "y = 2\n"})
        self.commit("feat: somebody else")
        self.git("push", "-q", "origin", "main")
        out = self.s("pr", "open")
        self.assertIn("merged origin/main into", out)
        self.assertIn("check GREEN", out)

    def test_a_conflict_is_reported_and_nothing_is_left_half_merged(self):
        self.whole()
        self.edit("shop/orders.py", "    total = order_total(order_id)\n", "    total = order_total(order_id) or 0\n")
        self.commit("fix: same place")
        self.git("push", "-q", "origin", "main")
        out = self.s("pr", "open", code=1)
        self.assertIn("conflicts with this branch in: shop/orders.py", out)
        self.assertIn("develop step is open again", out)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.wt), "")
        self.assertIn("sdd guide develop", self.s("next"))                       # somebody takes care of it
        self.git("fetch", "-q", cwd=self.wt)
        subprocess.run(["git", "merge", "-q", "origin/main"], cwd=str(self.wt), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        text = (self.wt / "shop/orders.py").read_text(encoding="utf-8")
        self.files({"shop/orders.py": re.sub(r"<<<<<<< .*?\n(.*?)=======\n.*?>>>>>>> .*?\n", r"\1", text, flags=re.S)}, root=self.wt)
        self.commit("merge: main", cwd=self.wt)
        self.s("check")
        self.s("step", "done", "develop")
        self.answer("followup")                                                # money: somebody looks at the merged lines too
        self.assertIn("sdd pr open", self.s("next"))
        self.s("pr", "open")

    def test_a_check_that_turns_red_with_the_new_base_goes_back_to_the_builder(self):
        self.whole()
        self.files({"tests/test_new.py": "import unittest\nfrom shop import orders\n\n\nclass New(unittest.TestCase):\n    def test_no_refusal(self):\n        orders.ORDERS['z'] = []\n        orders.checkout.__wrapped__\n"})
        self.commit("test: something the new code breaks")
        self.git("push", "-q", "origin", "main")
        out = self.s("pr", "open", code=1)
        self.assertIn("check RED", out)
        self.assertIn("develop step is open again", out)
        self.assertIn("sdd guide develop", self.s("next"))

    def test_a_requirement_changed_by_somebody_else_is_noticed(self):
        self.start("--risk", "money")
        row = next(l for l in PRD.split("\n") if l.startswith("| FR-ORD-002"))
        self.criteria(deltas=f"### MODIFIED\n- FR-ORD-002\n  - before: {row}\n  - after:  | FR-ORD-002 | Checkout refuses an empty order. | – | `shop/orders.py:17` |\n")
        self.edit("docs/prd.md", "Checkout charges the order total.", "Checkout charges the total with tax.")
        self.commit("docs: tax")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", cwd=self.wt)
        self.assertIn("changed on the base branch", self.s("deltas", "apply", code=1))


class Stages(Walk):
    cfg_over = {"pr_stages": [{"flag": "", "source": "{branch}-staging", "target": "staging", "title_prefix": "[staging] "}, {"flag": "live", "source": "{branch}", "target": "main", "gate": "verified on staging"}],
                "host": {"kind": "azure-repos", "org_url": "https://dev.azure.com/acme", "project": "Web Shop", "repository": "shop"},
                "tracker": {"kind": "azure-boards", "org_url": "https://dev.azure.com/acme", "project": "Web Shop"}}
    ticket = "AB#31"

    def setUp(self):
        super().setUp()
        self.git("checkout", "-q", "-b", "staging")
        self.files({"shop/unreleased.py": "z = 3\n"})
        self.commit("feat: somebody's unreleased work")
        self.git("push", "-q", "origin", "staging")
        self.git("checkout", "-q", "main")

    def test_one_pull_request_per_environment(self):
        out = self.sdd("ticket", "show", "AB#31")
        for part in ("Totals are wrong", "add two lines", "Acceptance criteria:\nTotal is right", "Only with tax", "labels: orders, money"):
            self.assertIn(part, out)
        self.whole()
        branch = self.state()["branch"]
        self.assertIn("no pull request yet", self.s("pr", "open", "--stage", "live", "--confirmed", "x", code=1))
        out = self.s("pr", "open")
        self.assertIn("https://dev.azure.com/acme/Web%20Shop/_git/shop/pullrequest/70", out)
        pr = self.server()["prs"][0]
        self.assertEqual((pr["sourceRefName"], pr["targetRefName"], pr["workItems"], pr["isDraft"]), (f"refs/heads/{branch}-staging", "refs/heads/staging", ["31"], False))
        self.assertTrue(pr["title"].startswith("[staging] fix(orders)"))
        self.assertIn("AB#31", pr["description"])
        self.assertIn("A person confirms first: verified on staging", self.s("next"))
        self.assertIn("a person must confirm first", self.s("pr", "open", "--stage", "live", code=1))
        self.s("pr", "open", "--stage", "live", "--confirmed", "Sam tried it on staging")
        prs = self.server()["prs"]
        self.assertEqual((prs[1]["sourceRefName"], prs[1]["targetRefName"]), (f"refs/heads/{branch}", "refs/heads/main"))
        self.assertIn("staging: https://dev.azure.com", prs[1]["description"])
        self.assertIn("On the pull request into main", self.s("pr", "comments", "--all"))
        self.assertNotIn("unreleased", self.git("ls-tree", "-r", "--name-only", f"origin/{branch}", cwd=self.wt))
        self.assertIn("The pull request is open", self.s("next"))
        self.assertIn("Eve 2030-02-01 on shop/orders.py:4:\n   why?", self.s("pr", "comments"))
        self.files({"answer.md": "Because."})
        self.s("pr", "answer", "--file", str(self.app / "answer.md"))
        self.assertIn("Because.", self.server()["answers"][0])
        self.assertIn("no new comments", self.s("pr", "comments"))
        self.assertIn("nobody pushes straight to staging", self.hook("git push origin staging"))
        self.assertIn("is an environment, not a source", self.hook("git merge origin/staging", cwd=self.wt))

    def test_a_long_description_is_shortened_for_azure(self):
        self.whole()
        for n in range(12):
            self.s("decide", "--question", f"Question {n}, which is long enough to take some room here, isn't it?", "--decision", "A decision with a long explanation. " * 8, "--basis", "spec", "--confidence", "high")
        self.s("pr", "open")
        body = self.server()["prs"][0]["description"]
        self.assertLessEqual(len(body), 4000)
        for part in ("An empty order can't be checked out", "## What I need from you", "## How sure are we", "Everything about this change"):       # what a person needs always fits
            self.assertIn(part, body)
        self.assertNotIn("<details>", body)                                  # Azure documents them for wikis only


@unittest.skipUnless(os.environ.get("SDD_TEST_AZURE_EXTENSIONS"), "set SDD_TEST_AZURE_EXTENSIONS to a folder that holds the azure-devops extension of the az tool")
class WithTheRealAzureTool(Walk):
    """The same path as Stages, but through the real `az`, against an imitation of Azure DevOps."""
    cfg_over, ticket = Stages.cfg_over, "AB#31"

    def setUp(self):
        from tests import azure_server
        super().setUp()
        (self.bin / "az").unlink()
        self.azure = azure_server.start(self.tmp)
        proxy = f"http://127.0.0.1:{self.azure.server_address[1]}"
        self.env.update(AZURE_CONFIG_DIR=str(self.tmp / "azure"), AZURE_EXTENSION_DIR=os.environ["SDD_TEST_AZURE_EXTENSIONS"], AZURE_DEVOPS_CACHE_DIR=str(self.tmp / "cache"), AZURE_DEVOPS_EXT_PAT="not-a-real-token",
                        AZURE_CORE_COLLECT_TELEMETRY="no", HTTPS_PROXY=proxy, https_proxy=proxy, REQUESTS_CA_BUNDLE=str(self.tmp / "cert.pem"))

    def tearDown(self):
        self.azure.shutdown()
        super().tearDown()

    def test_ticket_to_pull_requests(self):
        self.assertIn("ready", self.sdd("doctor"))
        out = self.sdd("ticket", "show", "31")
        for part in ("## AB#31 — Totals are wrong – ünïcode", "Open the order", "Acceptance criteria:\nTotal is right", "Comment, Sam 2030-01-02: Only with tax"):
            self.assertIn(part, out)
        self.whole()
        self.edit(self.dir + "/pr.md", "An empty order can't be checked out any more.", 'An empty order can\'t be "checked out" & it\'s <gone>: 100 % ünïcode, @at, `tick`, $HOME.', root=self.wt)
        self.s("save", "-m", "text")
        self.s("decide", "--question", "Refuse or warn?", "--decision", "Refuse")
        self.assertIn("(draft)", self.s("pr", "open"))
        pr = self.azure.prs[0]
        self.assertEqual((pr["title"], pr["isDraft"], pr["targetRefName"], [w["id"] for w in pr["workItemRefs"]]), ("[staging] fix(orders): refuse to check out an empty order (AB#31)", True, "refs/heads/staging", ["31"]))
        self.assertIn('An empty order can\'t be "checked out" & it\'s <gone>: 100 % ünïcode, @at, `tick`, $HOME.', pr["description"])
        self.assertIn("| AC1 | Given an empty order", pr["description"])
        self.assertIn("Eve 2030-02-01 on shop/orders.py:4:\n   why?", self.s("pr", "comments"))
        self.files({"answer.md": 'Because "it" is – ünïcode.'})
        self.s("pr", "answer", "--file", str(self.app / "answer.md"))
        self.assertIn('Because "it" is – ünïcode.', self.azure.threads[-1]["comments"][0]["content"])
        self.assertIn("no new comments", self.s("pr", "comments"))
        self.s("decide", "--resolve", "1")
        self.s("save", "-m", "resolved")
        self.assertIn("updated", self.s("pr", "open"))
        self.assertIn("1 question a person has settled\n- Refuse or warn?", self.azure.prs[0]["description"])
        self.s("pr", "publish")
        self.assertFalse(self.azure.prs[0]["isDraft"])
        self.s("pr", "open", "--stage", "live", "--confirmed", "Sam tried it on staging")
        self.assertEqual((len(self.azure.prs), self.azure.prs[1]["targetRefName"]), (2, "refs/heads/main"))


class OnGitLab(Walk):
    cfg_over = {"host": {"kind": "gitlab", "repository": "acme/shop"}, "tracker": {"kind": "gitlab-issues", "repository": "acme/shop"}}
    ticket = "#5"

    def test_merge_request(self):
        self.assertIn("Issue 5", self.sdd("ticket", "show", "https://gitlab.com/acme/shop/-/issues/5"))
        self.whole()
        self.s("decide", "--question", "Sure?", "--decision", "Yes")
        self.assertIn("/-/merge_requests/1 (draft)", self.s("pr", "open"))
        self.s("decide", "--resolve", "1")
        self.s("save", "-m", "docs: resolved")
        self.s("pr", "open")
        self.s("pr", "publish")
        mr = self.server()["prs"][0]
        self.assertFalse(mr["title"].startswith("Draft"))
        self.assertIn("Closes #5", mr["description"])
        self.files({"answer.md": "Because."})
        self.s("pr", "answer", "--file", str(self.app / "answer.md"))
        self.assertIn("Because.", self.server()["answers"][0])


class WithJira(Lab):
    cfg_over = {"tracker": {"kind": "jira", "base_url": "http://127.0.0.1:0", "key": "SHOP"}}

    def test_a_ticket_and_its_errors(self):
        from http.server import BaseHTTPRequestHandler
        from socketserver import TCPServer                 # HTTPServer looks its own name up, which can take half a minute
        seen = []

        class Jira(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                ok = "SHOP-7" in self.path
                text = lambda x: {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": x}]}]}  # noqa: E731
                data = {"names": {"customfield_1": "Acceptance Criteria"}, "fields": {"summary": "Totals are wrong", "issuetype": {"name": "Bug"}, "status": {"name": "To Do"}, "labels": ["money"], "description": text("Two lines, wrong total"),
                                                                                    "customfield_1": text("Total is right"), "comment": {"comments": [{"author": {"displayName": "Sam"}, "created": "2030-01-02T00:00:00", "body": text("With tax, please")}]}}}
                self.send_response(200 if ok else 404)
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())

            def log_message(self, *a):
                pass
        server = TCPServer(("127.0.0.1", 0), Jira)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.sdd("config", "set", f'tracker.base_url="http://127.0.0.1:{server.server_address[1]}"')
        self.assertIn("ticket import", self.sdd("ticket", "show", "SHOP-7", code=10, env={"JIRA_EMAIL": "", "JIRA_API_TOKEN": "", "JIRA_TOKEN": ""}))
        sign_in = {"JIRA_EMAIL": "me@example.com", "JIRA_API_TOKEN": "s3cret"}
        out = self.sdd("ticket", "show", "shop-7", env=sign_in)
        for part in ("## SHOP-7 — Totals are wrong", "Two lines, wrong total", "Acceptance criteria:\nTotal is right", "Comment, Sam 2030-01-02: With tax, please"):
            self.assertIn(part, out)
        self.assertEqual(seen[0][1], "Basic bWVAZXhhbXBsZS5jb206czNjcmV0")
        self.assertIn("answered 404", self.sdd("ticket", "show", "SHOP-8", env=sign_in, code=1))
        server.shutdown()


class Cleaning(Walk):
    def test_only_merged_work_goes_and_nothing_is_lost(self):
        self.whole()
        branch = self.state()["branch"]
        other = self.new_task(title="Still being built")
        self.s("pr", "open")
        self.assertIn("nothing to remove", self.sdd("clean"))                    # open pull request
        self.server(merged=True)
        self.files({"notes.txt": "mine"}, root=self.wt)
        self.assertIn("1 uncommitted file", self.sdd("clean"))
        (self.wt / "notes.txt").unlink()
        self.files({"shop/late.py": "x = 1\n"}, root=self.wt)
        self.commit("feat: late", cwd=self.wt)
        self.assertIn("1 commit(s) that were never pushed", self.sdd("clean"))
        self.git("reset", "-q", "--hard", "HEAD~1", cwd=self.wt)
        self.assertIn("run this from", self.s("clean"))
        self.assertIn("would go refuse-empty-orders", self.sdd("clean", "--dry-run"))
        self.assertTrue(self.wt.is_dir())
        self.assertIn("removed  refuse-empty-orders", self.sdd("clean"))
        self.assertFalse(self.wt.exists())
        self.assertEqual(self.git("branch", "--list", branch), "")
        self.assertTrue(other.is_dir())

    def test_an_abandoned_task(self):
        self.start()
        self.sdd("save", "-m", "x", cwd=self.wt)
        self.s("task", "abandon")
        self.s("save", "-m", "abandoned")
        self.assertIn("never pushed", self.sdd("clean"))                         # its notes exist nowhere else
        self.git("push", "-q", "origin", self.state()["branch"], cwd=self.wt)
        self.assertIn("removed", self.sdd("clean"))


class Private(Walk):
    setup = False

    def test_nothing_of_the_process_reaches_the_repository(self):
        self.sdd("init", "start", "--private")
        cfg = json.loads("\n".join(l for l in (self.app / ".sdd/config.json").read_text(encoding="utf-8").split("\n") if not l.strip().startswith("//")))
        cfg.update({k: v for k, v in config().items() if k in ("host", "tracker", "commands", "risk_paths")})
        self.files({".sdd/config.json": json.dumps(cfg), cfg["paths"]["prd"]: PRD, cfg["paths"]["architecture"]: "# A\n", cfg["paths"]["gitrules"]: "# G\n", cfg["paths"]["precedent"]: "# P\n"})
        self.sdd("init", "apply")
        self.sdd("save", "-m", "setup")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("SDD workflow", (self.app / "CLAUDE.local.md").read_text(encoding="utf-8"))
        self.wt = self.new_task("--ticket", "#7", "--mode", "autopilot", "--risk", "money")
        self.dir = f".sdd/docs/features/{self.wt.name}"
        self.criteria()
        self.write_tests()
        self.build()
        self.s("step", "done", "develop")
        self.reviews()
        self.finish()
        self.s("pr", "open")
        pushed = self.git("diff", "--name-only", "origin/main", f"origin/{self.state()['branch']}", cwd=self.wt).split("\n")
        self.assertEqual(sorted(pushed), ["shop/orders.py", "tests/test_orders.py"])
        body = self.server()["prs"][0]["body"]
        self.assertNotIn(".sdd", body)
        kept = next((self.tmp / "home" / "private").glob("*")) / ".sdd/docs/prd.md"
        self.assertIn("fixed 2030-01-31", kept.read_text(encoding="utf-8"))
        self.git("clone", "-q", str(self.tmp / "origin.git"), "second", cwd=self.tmp)       # another machine, with the kept folder copied over
        out = self.sdd("init", "start", "--private", cwd=self.tmp / "second")
        self.assertIn("brought back the documents", out)
        self.sdd("init", "apply", cwd=self.tmp / "second")
        self.assertIn("fixed 2030-01-31", (self.tmp / "second" / cfg["paths"]["prd"]).read_text(encoding="utf-8"))
        self.assertEqual(self.git("status", "--porcelain", cwd=self.tmp / "second"), "")


if __name__ == "__main__":
    unittest.main()
