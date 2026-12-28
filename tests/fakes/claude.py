"""Stands in for `claude -p "/sdd:autopilot <task> --unattended"`: reports like a session, then ends the way the task's name says."""
import json
import os
import subprocess
import sys
import time

prompt = sys.argv[sys.argv.index("-p") + 1]
name = prompt.split()[1]
say = lambda text: print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": text}, {"type": "tool_use", "name": "Bash", "input": {"command": "sdd next"}}]}}), flush=True)  # noqa: E731
assert prompt.endswith("--unattended") and os.path.basename(os.getcwd()) == name, (prompt, os.getcwd())
assert not os.environ.get("CLAUDECODE") and os.environ["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"] == "0"
say(f"working on {name}")
marks = os.path.join(os.environ["FAKE_DIR"], name)
open(marks + ".start", "w").write(str(time.time()))
time.sleep(1.5)
sdd = [sys.executable, "-I", "-B", os.environ["FAKE_SDD"]]
if name.startswith("good"):
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], stdout=subprocess.PIPE, encoding="utf-8").stdout.strip()
    os.makedirs(os.path.join(common, "sdd", "prs"), exist_ok=True)
    json.dump([{"stage": "", "target": "main", "source": name, "id": 5, "url": f"https://example.com/{name}", "draft": False}], open(os.path.join(common, "sdd", "prs", name + ".json"), "w"))
elif name.startswith("stuck"):
    subprocess.run([*sdd, "task", "block", "--why", "money: which rate applies?"], check=True, stdout=subprocess.DEVNULL)
elif name.startswith("slow"):
    time.sleep(60)
open(marks + ".end", "w").write(str(time.time()))
say("I am done, everything is perfect")
sys.exit(1 if name.startswith("bad") else 0)
