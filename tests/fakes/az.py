import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import from_file, save, start  # noqa: E402

# The options the real commands accept, copied from `az ... --help` (azure-devops extension 1.0.12).
COMMON = {"--org", "--detect", "-o"}
OPTIONS = {
    "repos show": {"--project", "--repository"}, "account show": set(),
    "repos pr list": {"--project", "--repository", "--source-branch", "--target-branch", "--status"},
    "repos pr create": {"--project", "--repository", "--source-branch", "--target-branch", "--title", "--description", "--draft", "--work-items"},
    "repos pr show": {"--id"}, "repos policy list": {"--project", "--repository-id", "--branch"},
    "repos pr update": {"--id", "--title", "--description", "--draft"},
    "boards work-item show": {"--id", "--expand"}, "boards iteration project list": {"--project"},
    "devops invoke": {"--area", "--resource", "--http-method", "--route-parameters", "--api-version", "--in-file"},
}
s, a = start("az")
words = []
while a and not a[0].startswith("-"):
    words.append(a.pop(0))
name = " ".join(words)
assert name in OPTIONS, f"unknown az command {name}"
opts, i = {}, 0
while i < len(a):
    key, eq, value = a[i].partition("=")
    assert key in COMMON | OPTIONS[name], f"az {name} has no option {key}"
    values = [from_file(value)] if eq else []
    i += 1
    while not eq and i < len(a) and not a[i].startswith("-"):
        values.append(a[i])
        i += 1
    opts[key] = values
get = lambda k: opts.get(k, [""])[0]  # noqa: E731
if name == "repos show":
    out = {"id": "r1"}
elif name == "repos policy list":
    out = [{"isEnabled": True, "isBlocking": True}] if s.get("protected") else []
elif name == "account show":
    out = {"user": {"name": "dev@example.com"}}
elif name == "repos pr list":
    out = [p for p in s["prs"] if p["sourceRefName"] == "refs/heads/" + get("--source-branch") and p["targetRefName"] == "refs/heads/" + get("--target-branch")]
elif name == "repos pr create":
    assert len(get("--description")) <= 4000, "Azure DevOps allows 4000 characters"
    out = {"pullRequestId": 70 + len(s["prs"]), "isDraft": get("--draft") == "true", "title": get("--title"), "description": get("--description"), "workItems": opts.get("--work-items", []),
           "sourceRefName": "refs/heads/" + get("--source-branch"), "targetRefName": "refs/heads/" + get("--target-branch")}
    s["prs"].append(out)
elif name == "repos pr show":
    out = dict(next(p for p in s["prs"] if str(p["pullRequestId"]) == get("--id")), status="completed" if s.get("merged") else "active")
elif name == "repos pr update":
    out = next(p for p in s["prs"] if str(p["pullRequestId"]) == get("--id"))
    for k, f in (("--title", "title"), ("--description", "description")):
        if k in opts:
            out[f] = get(k)
    if "--draft" in opts:
        out["isDraft"] = get("--draft") == "true"
elif name == "boards work-item show":
    out = {"id": int(get("--id")), "fields": {"System.Title": "Totals are wrong", "System.WorkItemType": "Bug", "System.State": "New", "System.Tags": "orders; money",
           "Microsoft.VSTS.TCM.ReproSteps": "<div>Open the <b>order</b></div><ul><li>add two lines</li><li>look at the total&nbsp;•</li></ul>", "Microsoft.VSTS.Common.AcceptanceCriteria": "<p>Total is right</p>"}}
elif name == "devops invoke" and get("--resource") == "comments":
    assert get("--api-version") == "7.1-preview"
    out = {"comments": [{"createdBy": {"displayName": "Sam"}, "createdDate": "2030-01-02T10:00:00Z", "text": "<div>Only with tax</div>"}]}
elif name == "devops invoke" and get("--http-method") == "POST":
    s.setdefault("answers", []).append(json.load(open(get("--in-file"), encoding="utf-8"))["comments"][0]["content"])
    out = {}
elif name == "devops invoke":
    out = {"value": [{"status": "closed", "comments": [{"commentType": "text", "author": {"displayName": "Me"}, "publishedDate": "2030-02-03T00:00:00Z", "content": x}]} for x in s.get("answers", [])] + [{"status": "active", "threadContext": {"filePath": "/shop/orders.py", "rightFileStart": {"line": 4}}, "comments": [{"commentType": "text", "author": {"displayName": "Eve"}, "publishedDate": "2030-02-01T00:00:00Z", "content": "why?"}]},
                     {"status": "fixed", "comments": [{"commentType": "text", "content": "old"}]}]}
else:
    out = {}
save(s)
if get("-o") != "none":
    print(json.dumps(out))
