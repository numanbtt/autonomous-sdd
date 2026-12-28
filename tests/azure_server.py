"""Imitates the part of Azure DevOps that the plugin uses, so the real `az` can be tested without an account.

`az` only talks to https://dev.azure.com, so this server is given to it as a proxy that answers for that address with a
throwaway certificate; every other address is refused. The server first tells `az` where each kind of thing lives (OPTIONS /_apis), then answers ordinary requests. Ids of the
locations are the ones built into the azure-devops extension.
"""
import json
import re
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer, ThreadingMixIn
from urllib.parse import parse_qs, unquote, urlparse

PLACES = [
    ("e81700f7-3be2-46de-8624-2eb35882fcaa", "Location", "ResourceAreas", "_apis/{resource}/{areaId}"),
    ("225f7195-f9c7-4d14-ab28-a83f7ff77e1f", "git", "repositories", "{project}/_apis/git/{resource}/{repositoryId}"),
    ("9946fd70-0d40-406e-b686-b4744cbbcc37", "git", "pullRequests", "{project}/_apis/git/repositories/{repositoryId}/{resource}/{pullRequestId}"),
    ("01a46dea-7d46-4d40-bc84-319e7c260d99", "git", "pullRequests", "{project}/_apis/git/{resource}/{pullRequestId}"),
    ("ab6e2e5d-a0b7-4153-b64a-a4efe0d49449", "git", "pullRequestThreads", "{project}/_apis/git/repositories/{repositoryId}/pullRequests/{pullRequestId}/threads/{threadId}"),
    ("72c7ddf8-2cdc-4f60-90cd-ab71c14a399b", "wit", "workItems", "{project}/_apis/wit/{resource}/{id}"),
    ("608aac0a-32e1-4493-a863-b9cf4566d257", "wit", "comments", "{project}/_apis/wit/workItems/{workItemId}/{resource}/{commentId}"),
    ("5a172953-1b41-49d3-840a-33f79c3ce89f", "wit", "classificationNodes", "{project}/_apis/wit/{resource}/{structureGroup}/{path}"),
]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_CONNECT(self):
        if not self.path.startswith("dev.azure.com:"):
            return self.send_error(502)
        self.send_response(200, "Connection established")
        self.end_headers()
        self.connection = self.server.tls.wrap_socket(self.connection, server_side=True)
        self.rfile, self.wfile = self.connection.makefile("rb", -1), self.connection.makefile("wb", 0)
        self.close_connection = False

    def finish(self):
        super().finish()
        self.connection.close()

    def reply(self, data, code=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.reply({"count": len(PLACES), "value": [{"id": i, "area": a, "resourceName": r, "routeTemplate": t, "resourceVersion": 1, "minVersion": "1.0", "maxVersion": "7.1", "releasedVersion": "7.1"} for i, a, r, t in PLACES]})

    def handle_any(self):
        s, url = self.server, urlparse(self.path)
        path, query = unquote(url.path), {k: v[0] for k, v in parse_qs(url.query).items()}
        size = int(self.headers.get("Content-Length") or 0)
        data = json.loads(self.rfile.read(size).decode("utf-8")) if size else None
        s.seen.append((self.command, path, data))
        pr = lambda n: next(p for p in s.prs if p["pullRequestId"] == int(n))  # noqa: E731
        m = re.search(r"/pullRequests/(\d+)/threads", path, re.I)
        if m:
            if self.command == "POST":
                s.threads.append({"id": len(s.threads) + 1, "status": "closed", "comments": [dict(c, commentType="text", author={"displayName": "Me"}, publishedDate="2030-02-03T00:00:00Z") for c in data["comments"]]})
                return self.reply(s.threads[-1])
            return self.reply({"count": len(s.threads), "value": s.threads})
        m = re.search(r"/pullRequests/(\d+)$", path, re.I)
        if m:
            if self.command == "PATCH":
                pr(m.group(1)).update({k: v for k, v in data.items() if v is not None})
            return self.reply(pr(m.group(1)))
        if re.search(r"/pullRequests/?$", path, re.I):
            if self.command == "POST":
                if len(data["description"]) > 4000:
                    return self.reply({"message": "description too long", "typeKey": "InvalidArgumentValueException"}, 400)
                s.prs.append(dict(data, pullRequestId=70 + len(s.prs), status="active", isDraft=bool(data.get("isDraft")), repository={"id": "r1", "name": "shop", "project": {"id": "p1", "name": "Web Shop"}}))
                return self.reply(s.prs[-1], 201)
            rows = [p for p in s.prs if p["sourceRefName"] == query.get("searchCriteria.sourceRefName") and p["targetRefName"] == query.get("searchCriteria.targetRefName")]
            return self.reply({"count": len(rows), "value": rows})
        if re.search(r"/repositories/[^/]+$", path):
            return self.reply({"id": "r1", "name": "shop", "project": {"id": "p1", "name": "Web Shop"}, "remoteUrl": "x"})
        m = re.search(r"/workItems/(\d+)/comments", path, re.I)
        if m:
            return self.reply({"totalCount": 1, "count": 1, "comments": [{"createdBy": {"displayName": "Sam"}, "createdDate": "2030-01-02T10:00:00Z", "text": "<div>Only with tax</div>"}]})
        m = re.search(r"/workItems/(\d+)$", path, re.I)
        if m:
            return self.reply({"id": int(m.group(1)), "rev": 1, "url": "x", "fields": {"System.Title": "Totals are wrong – ünïcode", "System.WorkItemType": "Bug", "System.State": "New", "System.Tags": "orders; money",
                               "Microsoft.VSTS.TCM.ReproSteps": "<div>Open the <b>order</b></div>", "Microsoft.VSTS.Common.AcceptanceCriteria": "<p>Total is right</p>"}})
        if "classificationNodes" in path:
            return self.reply({"id": 1, "name": "Web Shop", "structureType": "iteration", "hasChildren": False})
        if path.lower().endswith("/resourceareas"):
            return self.reply({"count": 0, "value": []})                  # like a server in a company's own network: everything is under one address
        self.reply({"message": f"not imitated: {self.command} {path}"}, 404)

    do_GET = do_POST = do_PATCH = handle_any

    def log_message(self, *a):
        pass


class Server(ThreadingMixIn, TCPServer):
    daemon_threads = True


def start(folder):
    """The running server; `folder` gets the certificate `az` has to trust (cert.pem)."""
    cert, key = str(folder / "cert.pem"), str(folder / "key.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "2", "-subj", "/CN=dev.azure.com", "-addext", "subjectAltName=DNS:dev.azure.com"],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    s = Server(("127.0.0.1", 0), Handler)
    s.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    s.tls.load_cert_chain(cert, key)
    s.prs, s.seen = [], []
    s.threads = [{"id": 1, "status": "active", "threadContext": {"filePath": "/shop/orders.py", "rightFileStart": {"line": 4, "offset": 1}}, "comments": [{"id": 1, "commentType": "text", "author": {"displayName": "Eve"}, "publishedDate": "2030-02-01T00:00:00Z", "content": "why?"}]},
                 {"id": 2, "status": "fixed", "comments": [{"id": 1, "commentType": "text", "content": "old"}]}]
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s
