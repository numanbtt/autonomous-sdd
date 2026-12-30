"""Several tasks side by side, and whether this machine is ready."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

from tests.helpers import PLUGIN, ROOT, Lab


class Batches(Lab):
    def plan(self, *names):
        self.env.update(SDD_CLAUDE=str(self.bin / ("claude.cmd" if os.name == "nt" else "claude")), FAKE_DIR=str(self.tmp), FAKE_SDD=str(PLUGIN / "lib" / "main.py"), CLAUDECODE="1", CLAUDE_CODE_SESSION_ID="parent", SDD_POLL="0.3")
        self.fake("claude")
        groups = []
        for n in names:
            wt = self.new_task("--mode", "autopilot", "--batch", "b1", "--name", n, title=n)
            groups.append({"name": wt.name, "worktree": str(wt)})
        self.files({".sdd/batches/b1/plan.json": json.dumps({"batch": "b1", "groups": groups})})
        return ".sdd/batches/b1/plan.json"

    def at(self, name, what):
        return float((self.tmp / f"{name}.{what}").read_text())

    def test_the_result_comes_from_the_task_not_from_what_the_session_says(self):
        plan = self.plan("good-one", "stuck-one", "bad-one")
        dry = self.sdd("batch", "run", plan, "--dry-run")
        self.assertIn("/sdd:autopilot good-one --unattended", dry)
        out = self.sdd("batch", "run", plan, code=1)
        self.assertIn("good-one: DONE https://example.com/good-one", out)
        self.assertIn("stuck-one: BLOCKED money: which rate applies?", out)
        self.assertIn("bad-one: FAILED the session ended (exit 1) without a pull request. Last message: I am done, everything is perfect", out)
        starts, ends = [self.at(n, "start") for n in ("good-one", "stuck-one", "bad-one")], [self.at(n, "end") for n in ("good-one", "stuck-one", "bad-one")]
        self.assertLess(max(starts), min(ends), "they did not run side by side")
        shown = self.sdd("batch", "status")
        self.assertIn("take over: cd", shown)
        again = self.sdd("batch", "run", plan, code=1)                         # the same plan continues, it doesn't start over
        self.assertIn("skip   good-one: already done", again)
        status = json.loads((self.app / ".sdd/batches/b1/status.json").read_text(encoding="utf-8"))
        self.assertEqual(len(status["groups"]["bad-one"]["attempts"]), 2)

    def test_one_at_a_time_when_asked(self):
        self.sdd("batch", "run", self.plan("good-a", "good-b"), "--parallel", "1")
        self.assertGreaterEqual(self.at("good-b", "start"), self.at("good-a", "end"))

    @unittest.skipIf(os.name == "nt", "signals")
    def test_stopping_the_batch_stops_its_sessions(self):
        plan = self.plan("slow-one")
        p = subprocess.Popen([sys.executable, "-I", "-B", str(PLUGIN / "lib" / "main.py"), "batch", "run", plan], cwd=str(self.app), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(80):
            if (self.tmp / "slow-one.start").exists():
                break
            time.sleep(0.1)
        p.send_signal(2)
        p.wait(15)
        left = subprocess.run(["pgrep", "-f", str(self.tmp)], stdout=subprocess.PIPE, encoding="utf-8").stdout.split()
        self.assertEqual(left, [])


class Machine(Lab):
    def test_doctor(self):
        out = self.sdd("doctor")
        self.assertNotIn("NO ", out)
        self.server(fail="HTTP 401: Bad credentials")
        out = self.sdd("doctor", code=1)
        self.assertIn("NO ", out)
        self.assertIn("sdd connect gh", out)

    def test_a_repository_can_have_its_own_sign_in(self):
        out = self.sdd("connect", "gh", "--isolate")
        self.assertIn("gh auth login", out)
        folder = self.git("config", "--local", "sdd.ghConfigDir")
        self.assertIn(str(self.tmp / "home"), folder)
        self.sdd("connect", "gh", "--isolate")                                # again: no second entry
        self.assertEqual(self.git("config", "--local", "--get-all", "credential.https://github.com.helper").count("git-credential"), 1)
        r = subprocess.run(["git", "credential", "fill"], cwd=str(self.app), env=self.env, input="protocol=https\nhost=github.com\n\n", stdout=subprocess.PIPE, encoding="utf-8")
        self.assertIn(f"password=token-of-{Path(folder).as_posix()}", r.stdout)     # git uses this repository's account, not the machine's


class Launchers(Lab):
    """The commands the way Claude Code starts them."""

    def test_the_command_and_the_hook(self):
        exe = [str(PLUGIN / "bin" / "sdd.cmd")] if os.name == "nt" else ["sh", str(PLUGIN / "bin" / "sdd")]
        run = lambda args, text="": subprocess.run([*exe, *args], cwd=str(self.app), env=self.env, input=text, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")  # noqa: E731
        self.assertIn("1.", run(["--version"]).stdout)
        r = run(["config", "get", "host.kind", "commits.title_example"])
        self.assertEqual(r.stdout.replace("\r", ""), "github\nfix(orders): keep the tax when an order is edited\n")
        self.assertEqual(run(["step", "done", "develop"]).returncode, 2)
        event = lambda c: json.dumps({"cwd": str(self.app), "tool_input": {"command": c}})  # noqa: E731
        self.assertEqual((run(["hook", "pre-tool"], event("ls -la")).returncode, run(["hook", "pre-tool"], event("git status")).returncode), (0, 0))
        r = run(["hook", "pre-tool"], event("git push origin main"))
        self.assertEqual((r.returncode, "nobody pushes straight to main" in r.stdout), (2, True))


class Everything(unittest.TestCase):
    """The texts and the program must agree: agents follow the texts literally."""

    def texts(self):
        base = PLUGIN
        return [p for d in ("skills", "agents", "templates") for p in (base / d).rglob("*.md")] + [p for p in (ROOT / "README.md", *(ROOT / "docs").glob("*.md")) if p.is_file()]

    def test_every_command_in_the_texts_exists(self):
        import re
        import shlex
        from contextlib import redirect_stderr
        from io import StringIO
        from sdd.cli import build
        seen, wrong = 0, []
        for p in self.texts():
            text = p.read_text(encoding="utf-8")
            for line in re.findall(r"`(?:\(cd [^&`]*&& )?(sdd [^`\n]+)`", text) + re.findall(r"^\s*(sdd [^\n`]+)$", text, re.M):
                for part in re.split(r"\s&&\s", line.rstrip(")")):
                    if not part.startswith("sdd "):
                        continue
                    plain = re.sub(r"\[[^\]]*\]", "", re.sub(r"<[^<>]+>", "x", re.split(r"<<|\s{2,}[#(]", part)[0]))
                    words = [w.split("|")[0] or w for w in shlex.split(re.sub(r"(\w) \| [\w |]+", r"\1", plain).replace("done …", "done develop"))]
                    words = [{"--resolve": "1", "--replaces": "1", "--size": "S", "--type": "bug"}.get(words[i - 1], w) if i else w for i, w in enumerate(words)]
                    err = StringIO()
                    try:
                        with redirect_stderr(err):
                            build().parse_args(words[1:])
                    except SystemExit:
                        why = err.getvalue().strip().splitlines()[-1]
                        if "arguments are required" not in why or len(words) > 3:      # `sdd step done` alone only names a command
                            wrong.append(f"{p.relative_to(ROOT)}: `{part}` → {why}")
                    seen += 1
        self.assertEqual(wrong, [])
        self.assertGreater(seen, 100)

    def test_every_guide_and_template_named_in_the_texts_exists(self):
        import re
        from sdd import docs
        names = set()
        for p in self.texts():
            names |= {(m.group(1), m.group(2)) for m in re.finditer(r"`sdd (guide|template) ([a-z/-]+)", p.read_text(encoding="utf-8"))}
        for kind, name in names:
            with self.subTest(name):
                if kind == "template":
                    self.assertTrue((PLUGIN / "templates" / f"{name}.md").is_file())
                else:
                    skill, _, ref = name.partition("/")
                    self.assertTrue((PLUGIN / "skills" / skill / (f"references/{ref}.md" if ref else "SKILL.md")).is_file())
        self.assertTrue(docs)

    def test_every_agent_named_by_the_plan_exists(self):
        from sdd import plan
        for who in {plan.RUNNER, plan.TESTS, *plan.REVIEWERS.values()}:
            self.assertTrue((PLUGIN / "agents" / f"{who.split(':')[1]}.md").is_file(), who)

    def test_the_version_is_the_same_everywhere(self):
        import sdd
        self.assertEqual(json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"], sdd.VERSION)
        self.assertIn(f"## {sdd.VERSION}", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
