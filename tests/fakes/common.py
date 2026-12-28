import json
import os
import sys


def load():
    p = os.environ["FAKE_STATE"]
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"prs": [], "calls": [], "issues": {}, "fail": ""}


def save(s):
    json.dump(s, open(os.environ["FAKE_STATE"], "w", encoding="utf-8"), indent=1)


def start(tool):
    s = load()
    s["calls"].append({"tool": tool, "args": sys.argv[1:]})
    save(s)
    if s.get("fail"):
        sys.stderr.write(s["fail"] + "\n")
        sys.exit(1)
    return s, sys.argv[1:]


def from_file(value):
    return open(value[1:], encoding="utf-8").read() if value.startswith("@") else value
