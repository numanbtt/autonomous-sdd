import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import from_file, save, start  # noqa: E402

s, a = start("gh")
if a[:2] == ["auth", "git-credential"]:
    if a[2] == "get":
        print("username=octo\npassword=token-of-" + os.environ.get("GH_CONFIG_DIR", "the machine").replace("\\", "/"))
    sys.exit(0)
if a[:2] == ["pr", "ready"]:
    next(p for p in s["prs"] if str(p["number"]) == a[2])["draft"] = False
    save(s)
    sys.exit(0)
assert a[0] == "api", a
path, method, fields, i = "", "GET", {}, 1
while i < len(a):
    if a[i] == "-X":
        method = a[i + 1]
        i += 2
    elif a[i] in ("-f", "-F"):
        k, v = a[i + 1].split("=", 1)
        fields[k] = from_file(v) if a[i] == "-F" else v
        i += 2
    elif a[i] == "--hostname":
        i += 2
    else:
        path = a[i]
        i += 1
if path == "user":
    out = {"login": "octo"}
elif re.fullmatch(r"repos/[^/]+/[^/]+", path):
    out = {"permissions": {"push": True}}
elif re.search(r"/pulls\?", path):
    q = dict(x.split("=") for x in path.split("?")[1].split("&"))
    out = [p for p in s["prs"] if p["head"] == q["head"].split("%3A")[1].replace("%2F", "/") and p["base"] == q["base"].replace("%2F", "/")]
elif path.endswith("/pulls") and method == "POST":
    if fields["draft"] == "true" and s.get("no_drafts") if "draft" in fields else False:
        sys.stderr.write("gh: Draft pull requests are not supported in this repository. (HTTP 422)\n")
        sys.exit(1)
    n = len(s["prs"]) + 1
    out = {"number": n, "html_url": f"https://github.com/acme/shop/pull/{n}", "draft": fields.get("draft") == "true", "title": fields["title"], "body": fields["body"], "head": fields["head"], "base": fields["base"]}
    s["prs"].append(out)
    save(s)
elif re.search(r"/branches/[^/]+$", path):
    out = {"name": path.rsplit("/", 1)[1], "protected": bool(s.get("protected"))}
elif re.search(r"/pulls/\d+$", path) and method == "GET":
    out = next(p for p in s["prs"] if p["number"] == int(path.rsplit("/", 1)[1]))
    out = dict(out, state="closed" if s.get("merged") else "open", merged_at="2030-02-01T00:00:00Z" if s.get("merged") else None)
elif "/pulls/" in path and method == "PATCH":
    out = next(p for p in s["prs"] if p["number"] == int(path.rsplit("/", 1)[1]))
    out.update(title=fields["title"], body=fields["body"])
    save(s)
elif re.search(r"/issues/\d+/comments", path) and method == "POST":
    s.setdefault("answers", []).append(fields["body"])
    save(s)
    out = {}
elif re.search(r"/issues/\d+/comments", path):
    out = [{"user": {"login": "sam"}, "created_at": "2030-01-02T00:00:00Z", "body": "Also for guests, please."}]
elif re.search(r"/issues/\d+$", path):
    n = path.rsplit("/", 1)[1]
    out = {"number": int(n), "html_url": f"https://github.com/acme/shop/issues/{n}", "title": f"Ticket {n}", "state": "open", "labels": [{"name": "bug"}], "body": "It is broken.", "comments": 1}
    if n == "404":
        sys.stderr.write("gh: Not Found (HTTP 404)\n")
        sys.exit(1)
elif path == "graphql":
    out = {"data": {"repository": {"pullRequest": {"reviews": {"nodes": [{"author": {"login": "eve"}, "submittedAt": "2030-02-01T00:00:00Z", "body": "Please rename this"}]}, "comments": {"nodes": [{"author": {"login": "me"}, "createdAt": "2030-02-02T00:00:00Z", "body": x} for x in s.get("answers", [])]},
           "reviewThreads": {"nodes": [{"isResolved": True, "path": "a", "line": 1, "comments": {"nodes": [{"author": None, "createdAt": "2030-02-01T00:00:00Z", "body": "old"}]}},
                                       {"isResolved": False, "path": "shop/orders.py", "line": 9, "comments": {"nodes": [{"author": {"login": "eve"}, "createdAt": "2030-02-01T00:00:00Z", "body": "why?"}]}}]}}}}}
else:
    sys.exit(f"fake gh: unexpected call {a}")
print(json.dumps(out))
