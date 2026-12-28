import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import from_file, save, start  # noqa: E402

s, a = start("glab")
assert a[0] == "api", a
path, method, f, i = "", "GET", {}, 1
while i < len(a):
    if a[i] == "-X":
        method = a[i + 1]
        i += 2
    elif a[i] in ("-f", "-F"):
        k, v = a[i + 1].split("=", 1)
        f[k] = from_file(v) if a[i] == "-F" else v
        i += 2
    else:
        path = a[i]
        i += 1
if path == "user":
    out = {"username": "gil"}
elif "/protected_branches" in path:
    out = [{"name": "main"}] if s.get("protected") else []
elif re.fullmatch(r"projects/[^/]+", path):
    out = {"id": 1}
elif "merge_requests?" in path:
    out = [p for p in s["prs"] if p["source_branch"] in path.replace("%2F", "/")]
elif path.endswith("/merge_requests") and method == "POST":
    n = len(s["prs"]) + 1
    out = {"iid": n, "web_url": f"https://gitlab.com/acme/shop/-/merge_requests/{n}", "draft": f["title"].startswith("Draft: "), **f}
    s["prs"].append(out)
    save(s)
elif path.endswith("/notes") and method == "POST":
    s.setdefault("answers", []).append(f["body"])
    save(s)
    out = {}
elif "/merge_requests/" in path:
    out = next(p for p in s["prs"] if p["iid"] == int(path.rsplit("/", 1)[1]))
    out.update(f)
    out["draft"] = out["title"].startswith("Draft: ")
    save(s)
elif path.endswith("notes?per_page=100&sort=asc"):
    out = [{"author": {"username": "sam"}, "created_at": "2030-01-02", "body": "ok", "system": False}]
elif "/issues/" in path:
    out = {"web_url": "https://gitlab.com/acme/shop/-/issues/5", "title": "Issue 5", "issue_type": "issue", "state": "opened", "labels": [], "description": "text"}
else:
    sys.exit(f"fake glab: unexpected call {a}")
print(json.dumps(out))
