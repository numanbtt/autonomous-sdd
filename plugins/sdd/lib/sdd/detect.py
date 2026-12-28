"""What a repository can tell us about itself before anyone is asked: host, branches, languages, commands, documents.

Everything here is a suggestion with its source, for setup to confirm. It reads file names and a few manifests; it never
prints a value from a configuration file.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
from collections import Counter

from .core import Repo, SddError, matcher, read, say
from .lang import for_path

SKIP = matcher(["**/node_modules/**", "**/vendor/**", "**/dist/**", "**/build/**", "**/bin/**", "**/obj/**", "**/.venv/**", "**/*.min.*"])


def remote_facts(url):
    """{kind, ...} of the code host behind a remote URL."""
    u = urllib.parse.unquote(url or "").strip()
    m = re.search(r"dev\.azure\.com[:/](?:v3/)?([^/]+)/([^/]+)/(?:_git/)?([^/]+?)(?:\.git)?/?$", u)
    if m:
        return {"kind": "azure-repos", "org_url": f"https://dev.azure.com/{m.group(1)}", "project": m.group(2), "repository": m.group(3)}
    m = re.search(r"//(?:[^@/]*@)?([^./]+)\.visualstudio\.com/(?:DefaultCollection/)?([^/]+)/_git/([^/]+?)/?$", u)
    if m:
        return {"kind": "azure-repos", "org_url": f"https://dev.azure.com/{m.group(1)}", "project": m.group(2), "repository": m.group(3)}
    m = re.search(r"(?:@|//)(?:[^@/]*@)?([^/:]+)(?::\d+)?[:/](.+?)(?:\.git)?/?$", u)
    if not m:
        return {"kind": "manual"}
    name, path = m.group(1).lower(), m.group(2)
    if name == "github.com":
        return {"kind": "github", "repository": path}
    if name == "gitlab.com":
        return {"kind": "gitlab", "repository": path}
    if "github" in name:
        return {"kind": "github", "repository": path, "hostname": name}
    if "gitlab" in name:
        return {"kind": "gitlab", "repository": path, "hostname": name}
    return {"kind": "manual", "note": f"{name} is not a supported host: branches are pushed and the pull request is opened by hand"}


def base_branch(repo):
    head = repo.git("symbolic-ref", "--short", "refs/remotes/origin/HEAD", check=False)
    if head:
        return head.split("/", 1)[1]
    names = {b.split("/", 1)[1] for b in (repo.git("branch", "-r", "--format=%(refname:short)", check=False) or "").split("\n") if "/" in b}
    return next((b for b in ("main", "master", "trunk", "develop") if b in names), None) or repo.branch() or "main"


def node(repo, files, root=""):
    """Commands of one package.json."""
    path = (root + "/" if root else "") + "package.json"
    try:
        pkg = json.loads(read(repo.top / path))
    except ValueError:
        return {}
    have = lambda n: ((root + "/" if root else "") + n) in files or n in files  # noqa: E731
    if have("pnpm-lock.yaml"):
        pm, install = "pnpm", "pnpm install --frozen-lockfile"
    elif have("yarn.lock"):
        pm, install = "yarn", "yarn install --immutable" if have(".yarnrc.yml") else "yarn install --frozen-lockfile"
    elif have("bun.lockb") or have("bun.lock"):
        pm, install = "bun", "bun install --frozen-lockfile"
    else:
        pm, install = "npm", "npm ci" if have("package-lock.json") else "npm install"
    scripts = {k: v for k, v in (pkg.get("scripts") or {}).items() if "no test specified" not in v}
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    call = lambda s: f"{pm} {s}" if s == "test" or pm in ("yarn", "pnpm") else f"{pm} run {s}"  # noqa: E731
    pick = lambda *names: next((n for n in names if n in scripts), None)  # noqa: E731
    order = [pick("typecheck", "type-check", "types", "tsc"), pick("lint"), pick("test:ci", "test:unit", "test"), pick("build")]
    out = {"setup": install, "check": " && ".join(call(s) for s in order if s)}
    if order[3]:
        out["build"] = call(order[3])
    if order[2]:
        out["test"] = call(order[2])
    runner = scripts.get(order[2] or "", "")
    out["test_one"] = ("npx vitest run {}" if "vitest" in deps or "vitest" in runner else "npx jest {}" if "jest" in deps or "jest" in runner or "react-scripts" in deps
                       else "npx mocha {}" if "mocha" in deps else "node --test {}" if "node --test" in runner else "")
    if root:
        out = {k: f"cd {root} && {v}" if v else v for k, v in out.items()}
    return {k: v for k, v in out.items() if v}


def dotnet(repo, files):
    slns = sorted((f for f in files if f.endswith((".sln", ".slnx"))), key=lambda f: f.count("/"))
    tests = [f for f in files if f.endswith(".csproj") and re.search(r"Microsoft\.NET\.Test\.Sdk|TUnit", read(repo.top / f, default=""))]
    target = slns[0] if slns else next((f for f in files if f.endswith(".csproj") and f not in tests), "")
    if not target:
        return {}
    listed = read(repo.top / target, default="").replace("\\", "/") if slns else ""
    q = lambda p: f'"{p}"' if " " in p else p  # noqa: E731
    outside = [t for t in tests if t not in listed and t.rsplit("/", 1)[-1] not in listed]
    quiet = "-v q -clp:ErrorsOnly"  # warnings would flood the session; errors and failing tests still print
    test = [f"dotnet test {q(target)} {quiet}"] if len(outside) < len(tests) else []
    test += [f"dotnet test {q(t)} {quiet}" for t in outside]
    build = f"dotnet build {q(target)} {quiet}"
    one = outside[0] if outside else target
    return {"setup": f"dotnet restore {q(target)}", "build": build, "test": " && ".join(test), "check": " && ".join([build] + test),
            "test_one": f'dotnet test {q(one)} {quiet} --filter "FullyQualifiedName~{{}}"' if tests else ""}


def python(repo, files):
    text = " ".join(read(repo.top / f, default="") for f in files if re.fullmatch(r"pyproject\.toml|requirements[\w-]*\.txt|setup\.(?:py|cfg)|tox\.ini|Pipfile", f))
    tests = [f for f in files if re.search(r"(^|/)(test_\w+|\w+_test|tests)\.py$", f)]
    setup, prefix, exe = "", "", {"default": "python3", "windows": "python"}
    if "uv.lock" in files:
        setup, prefix = "uv sync --all-extras", "uv run "
    elif "poetry.lock" in files:
        setup, prefix = "poetry install", "poetry run "
    elif "Pipfile.lock" in files:
        setup, prefix = "pipenv sync --dev", "pipenv run "
    else:
        reqs = [f for f in ("requirements.txt", "requirements-dev.txt", "dev-requirements.txt") if f in files]
        what = " ".join(f"-r {r}" for r in reqs) or ("-e ." if "pyproject.toml" in files or "setup.py" in files else "")
        if what:
            exe = {"default": ".venv/bin/python", "windows": ".venv\\Scripts\\python"}
            setup = {"default": f"python3 -m venv .venv && {exe['default']} -m pip install -q {what}", "windows": f"python -m venv .venv && {exe['windows']} -m pip install -q {what}"}
    if prefix:
        exe = {"default": prefix + "python", "windows": prefix + "python"}
    pytest = "pytest" in text or any("import pytest" in read(repo.top / f, default="") for f in tests[:20])
    test = "manage.py test" if "manage.py" in files and not pytest else "-m pytest -q" if pytest else "-m unittest"
    parts = (["-m ruff check ."] if re.search(r"\bruff\b", text) else []) + (["-m mypy ."] if "[tool.mypy]" in text else []) + ([test] if tests else [])

    def full(args):
        out = {k: " && ".join(f"{v} {a}" for a in args) for k, v in exe.items()}
        return out["default"] if out["default"] == out["windows"] else out
    out = {"setup": setup}
    if parts:
        out["check"] = full(parts)
    if tests:
        out["test"], out["test_one"] = full([test]), full([test + " {}"])
    return {k: v for k, v in out.items() if v}


def commands(repo, files):
    """{source: {command key: command}} for every build system found."""
    out = {}
    if "package.json" in files:
        out["package.json"] = node(repo, files)
    else:
        for f in sorted(f for f in files if re.fullmatch(r"[\w.-]+/package\.json", f))[:3]:
            out[f] = node(repo, files, f.split("/")[0])
    if any(f.endswith((".sln", ".slnx", ".csproj")) for f in files):
        out["dotnet"] = dotnet(repo, files)
    if any(f.endswith(".py") for f in files):
        out["python"] = python(repo, files)
    if "pom.xml" in files:
        mvn = "./mvnw" if "mvnw" in files else "mvn"
        out["maven"] = {"build": f"{mvn} -q -B compile", "test": f"{mvn} -q -B test", "check": f"{mvn} -q -B verify", "test_one": f"{mvn} -q -B test -Dtest={{}}"}
    if any(f in files for f in ("build.gradle", "build.gradle.kts")):
        g = {"default": "./gradlew {}", "windows": "gradlew.bat {}"} if "gradlew" in files else {"default": "gradle {}"}
        each = lambda task: {k: v.replace("{}", task) for k, v in g.items()}  # noqa: E731
        out["gradle"] = {"build": each("-q assemble"), "test": each("test"), "check": each("check"), "test_one": each('test --tests "{}"')}
    if "go.mod" in files:
        out["go"] = {"setup": "go mod download", "build": "go build ./...", "test": "go test ./...", "check": "go vet ./... && go build ./... && go test ./...", "test_one": "go test ./... -run {}"}
    if "Cargo.toml" in files:
        out["cargo"] = {"build": "cargo build -q", "test": "cargo test -q", "check": "cargo clippy -q -- -D warnings && cargo test -q", "test_one": "cargo test -q {}"}
    if "composer.json" in files:
        out["composer"] = {"setup": "composer install --no-interaction -q", "test": "vendor/bin/phpunit", "check": "vendor/bin/phpunit", "test_one": "vendor/bin/phpunit --filter {}"}
    if "Gemfile" in files:
        rspec = any(f.startswith("spec/") for f in files)
        out["bundler"] = {"setup": "bundle install --quiet", "test": "bundle exec rspec" if rspec else "bin/rails test", "check": "bundle exec rspec" if rspec else "bin/rails test", "test_one": "bundle exec rspec {}" if rspec else "bin/rails test {}"}
    if "Makefile" in files:
        targets = re.findall(r"^([\w-]+)\s*:(?!=)", read(repo.top / "Makefile", default=""), re.M)
        good = [t for t in ("check", "lint", "test", "build", "ci") if t in targets]
        if good:
            out["Makefile"] = {t: f"make {t}" for t in good if t in ("check", "test", "build")} or {"check": " && ".join(f"make {t}" for t in good)}
    return {k: v for k, v in out.items() if v}


RISK_WORDS = {
    "auth": r"auth\w*|login|logout|signin|signup|sessions?|permissions?|rbac|acl|roles?|jwt|oauth\d?|passwords?|identity|guards?|tokens?|sso|mfa|otp",
    "money": r"payments?|billing|invoices?|charges?|pric(?:e|es|ing)|checkout|tax(?:es)?|ledger|payouts?|refunds?|subscriptions?|wallets?|expenses?|payables?|receivables?|accounting|orders?|carts?|quotes?|quotations?|payroll",
    "pii": r"users?|profiles?|customers?|contacts?|address(?:es)?|patients?|employees?|members?|people|persons?|kyc",
    "data": r"migrations?|migrate|alembic|flyway|liquibase|schema",
    "integration": r"integrations?|external|webhooks?|gateways?|providers?|connectors?|adapters?|stripe|paypal|twilio|sendgrid|salesforce|hubspot|thirdparty",
}
INFRA = [".github/workflows/**", ".gitlab-ci.yml", "**/azure-pipelines*.yml", "**/*pipeline*.yml", "**/Jenkinsfile", "**/Dockerfile*", "**/docker-compose*.yml", "**/*.tf", "**/k8s/**", "**/helm/**",
         "**/kubernetes/**", "**/.env*", "**/appsettings*.json", "**/web.config", "**/nginx*.conf", "**/serverless.yml", "**/Procfile", "**/vercel.json", "**/netlify.toml", "**/fly.toml"]


def risk_paths(files, tests):
    """Folders and files whose names suggest a sensitive area, as globs with how many files each covers."""
    out = {}
    code = [f for f in files if (for_path(f) or f.endswith((".sql", ".prisma", ".graphql"))) and not tests(f) and not SKIP(f)]
    for flag, rx in RISK_WORDS.items():
        word = re.compile(rf"(?i)(?:^|[^a-z])(?:{rx})(?:$|[^a-z])")
        split = lambda s: re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", s)  # noqa: E731
        globs = Counter()
        for f in code:
            parts = f.split("/")
            hit = next((i for i, p in enumerate(parts[:-1]) if word.search(split(p))), None)
            if hit is not None:
                globs["/".join(parts[:hit + 1]) + "/**"] += 1
            elif word.search(split(parts[-1].rsplit(".", 1)[0])):
                globs[f] += 1
        if flag == "data":
            globs.update(f for f in code if f.endswith((".sql", ".prisma")))
        out[flag] = [{"glob": g, "files": n} for g, n in globs.most_common(25)]
    out["infra"] = [{"glob": g, "files": n} for g in INFRA for n in [sum(1 for f in files if matcher([g])(f))] if n]
    return out


DOCS = {"readme": r"readme\.(?:md|rst|txt)", "claude": r"claude\.md", "agents": r"agents\.md", "contributing": r"(?:docs/|\.github/)?contributing\.md",
        "prd": r"(?:docs?/)?(?:.*/)?(?:prd|product[-_ ]?requirements?|requirements|spec(?:ification)?)\.md", "architecture": r"(?:docs?/)?(?:.*/)?architecture\.md",
        "gitrules": r"(?:docs?/)?(?:.*/)?(?:git[-_]?rules?|git[-_]?workflow|branching)\.md", "precedent": r"(?:docs?/)?(?:.*/)?(?:precedent|conventions?|code[-_]?style|coding[-_]?standards?|style[-_]?guide)\.md",
        "adr": r"(?:.*/)?(?:adrs?|decisions)/[^/]+\.md", "pr_template": r"(?:\.github/|docs/|\.azuredevops/|\.gitlab/.*/)?pull_request_template\.md"}


def detect(repo):
    files = [f for f in repo.git("ls-files", "-z").split("\0") if f]
    known = set(files)
    remotes = repo.git("remote", check=False) or ""
    remote = "origin" if "origin" in remotes.split() else (remotes.split() or [""])[0]
    url = repo.git("remote", "get-url", remote, check=False) if remote else ""
    host = remote_facts(url)
    base = base_branch(repo)
    log = (repo.git("log", "-200", "--format=%s", check=False) or "").split("\n")
    log = [s for s in log if s and not s.startswith("Merge")]
    conventional = sum(1 for s in log if re.match(r"^(?:feat|fix|chore|docs|refactor|test|perf|build|ci|style|revert)(?:\([^)]*\))?!?: ", s))
    keys = Counter(m for s in log for m in re.findall(r"\b([A-Z][A-Z0-9]{1,9})-\d+\b", s) if m not in ("UTF", "ISO", "SHA", "RFC", "CVE", "HTTP"))
    boards = sum(1 for s in log if "AB#" in s)
    tracker = {"kind": "azure-boards", "org_url": host["org_url"], "project": host["project"]} if host["kind"] == "azure-repos" or boards > 2 and "org_url" in host else \
        {"kind": "jira", "base_url": "", "key": keys.most_common(1)[0][0]} if keys and keys.most_common(1)[0][1] >= max(3, len(log) // 10) else \
        {"kind": "github-issues", "repository": host["repository"]} if host["kind"] == "github" else {"kind": "gitlab-issues", "repository": host["repository"]} if host["kind"] == "gitlab" else {"kind": "none"}
    from .config import defaults
    tests = matcher(defaults()["tests"])
    code = [f for f in files if for_path(f) and not SKIP(f)]
    lines = Counter()
    biggest = []
    for f in code:
        try:
            with open(repo.top / f, "rb") as fh:
                n = sum(1 for _ in fh)
        except OSError:
            continue
        lines[for_path(f).name] += n
        if not tests(f):
            biggest.append((n, f))
    areas = Counter()
    for n, f in biggest:
        parts = f.split("/")
        areas["/".join(parts[:2]) if len(parts) > 2 else parts[0] if len(parts) > 1 else "(root)"] += n
    branches = sorted({b.split("/", 1)[1] for b in (repo.git("branch", "-r", "--format=%(refname:short)", check=False) or "").split("\n") if "/" in b and not b.endswith("/HEAD")})
    docs = {}
    for key, rx in DOCS.items():
        hits = sorted((f for f in files if re.fullmatch(rx, f, re.I) and not SKIP(f)), key=lambda f: (f.count("/"), len(f)))
        if hits:
            docs[key] = hits[:5]
    secret = matcher(["**/.env", "**/.env.*", "**/*.pem", "**/*.pfx", "**/*.key", "**/id_rsa*", "**/*credentials*.json", "**/*service-account*.json",
                      "**/key-*.xml", "**/*.p12", "**/*.jks", "**/*.keystore", "**/*.ppk", "**/.npmrc", "**/.pypirc", "**/.netrc", "**/*.tfstate", "**/*.tfvars", "**/secrets.*"])
    return {
        "remote": remote, "url_host": host, "base_branch": base,
        "long_lived_branches": [b for b in branches if re.fullmatch(r"main|master|trunk|dev|develop|development|test|qa|uat|staging|stage|prod|production|preprod|release", b)],
        "branches": len(branches), "branch_examples": [b for b in branches if b != base][-8:], "tracker": tracker,
        "tracked_files": len(files), "code_lines": dict(lines.most_common()), "test_files": sum(1 for f in code if tests(f)),
        "test_examples": [f for f in code if tests(f)][:5], "commands": commands(repo, known),
        "ci": [f for f in files if re.match(r"\.github/workflows/.+\.ya?ml$|\.gitlab-ci\.yml$|.*pipelines?[\w.-]*\.ya?ml$|Jenkinsfile$|\.circleci/", f)][:10],
        "git_hooks": [f for f in files if re.match(r"\.husky/|lefthook\.ya?ml|\.pre-commit-config\.yaml", f)][:5],
        "docs": docs, "areas": [{"path": a, "lines": n} for a, n in areas.most_common(25)], "largest_files": [{"path": f, "lines": n} for n, f in sorted(biggest, reverse=True)[:12] if n > 400],
        "risk_paths": risk_paths(files, tests), "conventional_commits": f"{conventional} of the last {len(log)}",
        "files_that_may_hold_secrets": [f for f in files if secret(f) and not re.search(r"example|sample|template|\.pub$", f)][:10],
        "already_set_up": (repo.top / ".sdd" / "config.json").is_file(), "submodules": os.path.isfile(str(repo.top / ".gitmodules")),
    }


def cmd_detect(a):
    repo = Repo()
    if repo.git("rev-parse", "--verify", "--quiet", "HEAD", check=False) is None:
        raise SddError("this repository has no commits yet", hint="commit something first; setup compares every change with a base branch")
    say(json.dumps(detect(repo), indent=1, ensure_ascii=False))
    return 0
