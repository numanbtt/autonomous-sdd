"""Pull requests on GitHub, Azure Repos and GitLab, or by hand. No adapter can approve, merge or auto-complete."""
from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.parse
from contextlib import contextmanager

from ..accounts import call
from ..core import SddError


NOT_YET = "[do not merge yet] "
ANSWER = "<!-- answered with sdd -->"     # marks our own comments, so the next round of comments starts after them


@contextmanager
def text_files(**parts):
    """Long texts go through files: no shell, code page or argument limit can change them."""
    paths = {}
    try:
        for key, text in parts.items():
            fd, paths[key] = tempfile.mkstemp(prefix=f"sdd-{key}-", suffix=".md")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        yield paths
    finally:
        for p in paths.values():
            if os.path.exists(p):
                os.unlink(p)


class Host:
    limit = 60000          # characters a description may have
    needs = None           # command-line tool

    def __init__(self, repo):
        self.repo, self.cfg = repo, repo.cfg["host"]

    def account(self):
        """Who is signed in, or an SddError that says how to sign in."""
        raise NotImplementedError

    def find(self, source, target):
        """The open pull request between two branches, or None: {id, url, draft}"""
        raise NotImplementedError

    def create(self, title, body, source, target, draft, tickets):
        raise NotImplementedError

    def update(self, pr, title, body):
        raise NotImplementedError

    def current(self, pr):
        """(title, description) as they are now, with whatever people changed."""
        return "", ""

    def protected(self, branch):
        """Does the server itself protect this branch? None when it can't be asked."""
        return None

    def publish(self, pr):
        raise NotImplementedError

    def comments(self, pr):
        """What reviewers wrote and nobody resolved yet: [{by, at, where, text}]"""
        raise SddError("comments can't be read from this host; copy them into the conversation", 10)

    def state(self, pr):
        """open, merged, closed, or unknown when the host can't be asked"""
        return "unknown"

    def answer(self, pr, text):
        """Post one comment."""
        raise SddError("this host can't be written to; a person posts the answer", 10)

    def reference(self, ticket, closing):
        """How the description mentions a ticket so that the host links it."""
        return ticket["key"]


class GitHub(Host):
    needs = "gh"

    def api(self, path, *args, what="GitHub"):
        host = ["--hostname", self.cfg["hostname"]] if self.cfg.get("hostname") else []
        out = call(self.repo, "gh", ["api", *host, path, *args], what)
        return json.loads(out) if out.strip() else {}

    def account(self):
        who = self.api("user", what="reading the GitHub account")["login"]
        r = self.api(f"repos/{self.cfg['repository']}", what=f"opening {self.cfg['repository']}")
        if not (r.get("permissions") or {}).get("push"):
            raise SddError(f"{who} can read {self.cfg['repository']} but not push to it", 1)
        return who

    @staticmethod
    def row(d):
        return {"id": d["number"], "url": d["html_url"], "draft": bool(d.get("draft"))}

    def find(self, source, target):
        q = urllib.parse.urlencode({"state": "open", "head": f"{self.cfg['repository'].split('/')[0]}:{source}", "base": target})
        rows = self.api(f"repos/{self.cfg['repository']}/pulls?{q}", what="listing pull requests")
        return self.row(rows[0]) if rows else None

    def create(self, title, body, source, target, draft, tickets):
        with text_files(title=title, body=body) as f:
            args = ["-X", "POST", "-F", f"title=@{f['title']}", "-F", f"body=@{f['body']}", "-f", f"head={source}", "-f", f"base={target}"]
            path = f"repos/{self.cfg['repository']}/pulls"
            try:
                return self.row(self.api(path, *args, "-F", f"draft={'true' if draft else 'false'}", what="opening the pull request"))
            except SddError as e:
                if not draft or "draft" not in str(e).lower():
                    raise
        # Some plans have no drafts for private repositories. Say it in the title instead.
        with text_files(title=NOT_YET + title, body=body) as f:
            args[3], args[5] = f"title=@{f['title']}", f"body=@{f['body']}"
            return dict(self.row(self.api(path, *args, what="opening the pull request")), no_drafts=True)

    def update(self, pr, title, body):
        with text_files(title=title, body=body) as f:
            return self.row(self.api(f"repos/{self.cfg['repository']}/pulls/{pr['id']}", "-X", "PATCH", "-F", f"title=@{f['title']}", "-F", f"body=@{f['body']}",
                                     what="updating the pull request"))

    def current(self, pr):
        d = self.api(f"repos/{self.cfg['repository']}/pulls/{pr['id']}", what="reading the pull request")
        return d.get("title") or "", d.get("body") or ""

    def protected(self, branch):
        return bool(self.api(f"repos/{self.cfg['repository']}/branches/{urllib.parse.quote(branch, safe='')}", what="reading the branch").get("protected"))

    def publish(self, pr):
        call(self.repo, "gh", ["pr", "ready", str(pr["id"]), "--repo", self.cfg["repository"]], "publishing the pull request")

    def comments(self, pr):
        owner, name = self.cfg["repository"].split("/")
        query = ("query($o:String!,$n:String!,$p:Int!){repository(owner:$o,name:$n){pullRequest(number:$p){"
                 "reviews(last:50){nodes{author{login} submittedAt body}} comments(last:50){nodes{author{login} createdAt body}}"
                 "reviewThreads(last:100){nodes{isResolved path line comments(first:20){nodes{author{login} createdAt body}}}}}}}")
        d = self.api("graphql", "-f", f"query={query}", "-f", f"o={owner}", "-f", f"n={name}", "-F", f"p={pr['id']}", what="reading the comments")["data"]["repository"]["pullRequest"]
        who = lambda x: (x.get("author") or {}).get("login", "someone")  # noqa: E731
        out = [{"by": who(x), "at": x.get("submittedAt") or x.get("createdAt") or "", "where": "", "text": x["body"]} for x in d["reviews"]["nodes"] + d["comments"]["nodes"] if x["body"].strip()]
        for th in d["reviewThreads"]["nodes"]:
            if not th["isResolved"]:
                out += [{"by": who(x), "at": x["createdAt"], "where": f"{th['path']}:{th.get('line') or ''}", "text": x["body"]} for x in th["comments"]["nodes"]]
        return out

    def state(self, pr):
        d = self.api(f"repos/{self.cfg['repository']}/pulls/{pr['id']}", what="reading the pull request")
        return "merged" if d.get("merged_at") else d["state"]

    def answer(self, pr, text):
        with text_files(body=text) as f:
            self.api(f"repos/{self.cfg['repository']}/issues/{pr['id']}/comments", "-X", "POST", "-F", f"body=@{f['body']}", what="posting the answer")

    def reference(self, ticket, closing):
        if self.repo.cfg["tracker"]["kind"] != "github-issues":
            return ticket["key"]
        other = self.repo.cfg["tracker"]["repository"]
        ref = f"#{str(ticket['id']).lstrip('#')}" if other == self.cfg["repository"] else f"{other}#{str(ticket['id']).lstrip('#')}"
        return ("Closes " if closing else "Refs ") + ref


class AzureRepos(Host):
    needs, limit = "az", 4000

    def az(self, *args, what="Azure DevOps"):
        out = call(self.repo, "az", [*args, "--org", self.cfg["org_url"], "--detect", "false", "-o", "json"], what)
        return json.loads(out) if out.strip() else {}

    def where(self):
        return ["--project", self.cfg["project"], "--repository", self.cfg["repository"]]

    def account(self):
        self.az("repos", "show", *self.where(), what=f"opening {self.cfg['repository']}")
        try:
            who = json.loads(call(self.repo, "az", ["account", "show", "-o", "json"], "reading the Azure account"))
            return who.get("user", {}).get("name", "signed in")
        except (SddError, ValueError):
            return "signed in with a token"

    def row(self, d):
        q = urllib.parse.quote
        url = f"{self.cfg['org_url'].rstrip('/')}/{q(self.cfg['project'])}/_git/{q(self.cfg['repository'])}/pullrequest/{d['pullRequestId']}"
        return {"id": d["pullRequestId"], "url": url, "draft": bool(d.get("isDraft"))}

    def find(self, source, target):
        rows = self.az("repos", "pr", "list", *self.where(), "--source-branch", source, "--target-branch", target, "--status", "active", what="listing pull requests")
        return self.row(rows[0]) if rows else None

    def create(self, title, body, source, target, draft, tickets):
        items = [str(k["id"]) for k in tickets] if self.repo.cfg["tracker"]["kind"] == "azure-boards" else []
        with text_files(title=title, body=body) as f:  # az reads a value that starts with @ from that file
            return self.row(self.az("repos", "pr", "create", *self.where(), "--source-branch", source, "--target-branch", target, f"--title=@{f['title']}",
                                    f"--description=@{f['body']}", "--draft", "true" if draft else "false", *(["--work-items", *items] if items else []),
                                    what="opening the pull request"))

    def update(self, pr, title, body):
        with text_files(title=title, body=body) as f:
            return self.row(self.az("repos", "pr", "update", "--id", str(pr["id"]), f"--title=@{f['title']}", f"--description=@{f['body']}", what="updating the pull request"))

    def current(self, pr):
        d = self.az("repos", "pr", "show", "--id", str(pr["id"]), what="reading the pull request")
        return d.get("title") or "", d.get("description") or ""

    def protected(self, branch):
        r = self.az("repos", "show", *self.where(), what="reading the repository")
        rows = self.az("repos", "policy", "list", "--project", self.cfg["project"], "--repository-id", r["id"], "--branch", branch, what="reading the branch policies")
        return any(x.get("isEnabled") and x.get("isBlocking") for x in rows)

    def publish(self, pr):
        self.az("repos", "pr", "update", "--id", str(pr["id"]), "--draft", "false", what="publishing the pull request")

    def comments(self, pr):
        d = self.az("devops", "invoke", "--area", "git", "--resource", "pullRequestThreads", "--http-method", "GET", "--api-version", "7.1", "--route-parameters",
                    f"project={self.cfg['project']}", f"repositoryId={self.cfg['repository']}", f"pullRequestId={pr['id']}", what="reading the comments")
        out = []
        for th in d.get("value", []):
            ours = any(ANSWER in (c.get("content") or "") for c in th.get("comments", []))
            if th.get("isDeleted") or th.get("status") in ("fixed", "closed", "wontFix", "byDesign") and not ours:
                continue
            at = th.get("threadContext") or {}
            where = f"{at.get('filePath', '').lstrip('/')}:{(at.get('rightFileStart') or {}).get('line', '')}" if at.get("filePath") else ""
            out += [{"by": (c.get("author") or {}).get("displayName", "someone"), "at": c.get("publishedDate", ""), "where": where, "text": c["content"]}
                    for c in th.get("comments", []) if c.get("commentType") == "text" and c.get("content")]
        return out

    def state(self, pr):
        d = self.az("repos", "pr", "show", "--id", str(pr["id"]), what="reading the pull request")
        return {"active": "open", "completed": "merged", "abandoned": "closed"}.get(d.get("status"), "unknown")

    def answer(self, pr, text):
        thread = {"comments": [{"parentCommentId": 0, "content": text, "commentType": 1}], "status": 4}
        with text_files(thread=json.dumps(thread)) as f:
            self.az("devops", "invoke", "--area", "git", "--resource", "pullRequestThreads", "--http-method", "POST", "--api-version", "7.1", "--in-file", f["thread"], "--route-parameters",
                    f"project={self.cfg['project']}", f"repositoryId={self.cfg['repository']}", f"pullRequestId={pr['id']}", what="posting the answer")

    def reference(self, ticket, closing):
        return f"AB#{ticket['id']}" if self.repo.cfg["tracker"]["kind"] == "azure-boards" else ticket["key"]


class GitLab(Host):
    needs = "glab"

    def api(self, path, *args, what="GitLab"):
        host = ["--hostname", self.cfg["hostname"]] if self.cfg.get("hostname") else []
        out = call(self.repo, "glab", ["api", *host, path, *args], what)
        return json.loads(out) if out.strip() else {}

    @property
    def project(self):
        return "projects/" + urllib.parse.quote(self.cfg["repository"], safe="")

    def account(self):
        who = self.api("user", what="reading the GitLab account")["username"]
        self.api(self.project, what=f"opening {self.cfg['repository']}")
        return who

    @staticmethod
    def row(d):
        return {"id": d["iid"], "url": d["web_url"], "draft": bool(d.get("draft", d.get("work_in_progress")))}

    def find(self, source, target):
        q = urllib.parse.urlencode({"state": "opened", "source_branch": source, "target_branch": target})
        rows = self.api(f"{self.project}/merge_requests?{q}", what="listing merge requests")
        return self.row(rows[0]) if rows else None

    def create(self, title, body, source, target, draft, tickets):
        with text_files(title=("Draft: " if draft else "") + title, body=body) as f:
            return self.row(self.api(f"{self.project}/merge_requests", "-X", "POST", "-F", f"title=@{f['title']}", "-F", f"description=@{f['body']}",
                                     "-f", f"source_branch={source}", "-f", f"target_branch={target}", what="opening the merge request"))

    def update(self, pr, title, body):
        with text_files(title=("Draft: " if pr.get("draft") else "") + title, body=body) as f:
            return self.row(self.api(f"{self.project}/merge_requests/{pr['id']}", "-X", "PUT", "-F", f"title=@{f['title']}", "-F", f"description=@{f['body']}",
                                     what="updating the merge request"))

    def current(self, pr):
        d = self.api(f"{self.project}/merge_requests/{pr['id']}", what="reading the merge request")
        return re.sub(r"^(?:Draft|WIP): ", "", d.get("title") or ""), d.get("description") or ""

    def protected(self, branch):
        return any(re.fullmatch(re.escape(x["name"]).replace(r"\*", ".*"), branch) for x in self.api(f"{self.project}/protected_branches?per_page=100", what="reading the protected branches"))

    def publish(self, pr):
        d = self.api(f"{self.project}/merge_requests/{pr['id']}", what="reading the merge request")
        with text_files(title=d["title"].replace("Draft: ", "", 1)) as f:
            self.api(f"{self.project}/merge_requests/{pr['id']}", "-X", "PUT", "-F", f"title=@{f['title']}", what="publishing the merge request")

    def comments(self, pr):
        rows = self.api(f"{self.project}/merge_requests/{pr['id']}/discussions?per_page=100", what="reading the comments")
        out = []
        for d in rows:
            for n in d.get("notes", []):
                if not n.get("system") and not n.get("resolved"):
                    p = n.get("position") or {}
                    out.append({"by": n["author"]["username"], "at": n["created_at"], "where": f"{p.get('new_path')}:{p.get('new_line') or ''}" if p.get("new_path") else "", "text": n["body"]})
        return out

    def state(self, pr):
        d = self.api(f"{self.project}/merge_requests/{pr['id']}", what="reading the merge request")
        return {"opened": "open"}.get(d["state"], d["state"])

    def answer(self, pr, text):
        with text_files(body=text) as f:
            self.api(f"{self.project}/merge_requests/{pr['id']}/notes", "-X", "POST", "-F", f"body=@{f['body']}", what="posting the answer")

    def reference(self, ticket, closing):
        return ("Closes " if closing else "Related to ") + f"#{str(ticket['id']).lstrip('#')}" if self.repo.cfg["tracker"]["kind"] == "gitlab-issues" else ticket["key"]


class Manual(Host):
    """No supported host: the branch is pushed and a person opens the pull request with the text we wrote."""

    def account(self):
        return "not needed"

    def find(self, source, target):
        return None

    def create(self, title, body, source, target, draft, tickets):
        path = self.repo.state / "pull-request.md"
        path.write_text(f"{title}\n\n{body}\n", encoding="utf-8")
        return {"id": 0, "url": str(path), "draft": draft, "manual": True}

    update = None

    def publish(self, pr):
        raise SddError("this pull request was opened by hand; publish it there")


HOSTS = {"github": GitHub, "azure-repos": AzureRepos, "gitlab": GitLab, "manual": Manual}


def for_repo(repo):
    return HOSTS[repo.cfg["host"]["kind"]](repo)
