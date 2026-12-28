"""Which sensitive areas does this change touch? Decided from the diff, not from what anyone said it would be.

Three looks, all driven by the project's config:
1. Location: a changed path matches one of `risk_paths`.
2. Function: a changed line sits in a function that WRITES a flag's data, in any file. What counts as that data
   (the vocabulary) is read from the types and functions declared in the flag's own risk_paths files, so nobody
   maintains a list. In `shared_files` every signal counts; elsewhere weak ones are reported for a person to decide.
3. Text: a changed line matches one of `risk_signals` (a disabled TLS check, a dropped table, ...).
"""
from __future__ import annotations

import re

from .config import tracked
from .core import Repo, matcher, natural, read, say
from .lang import alternatives, enclosing, for_path
from .tree import changed_lines, classify, numstat, show


OWN_LIMITS = matcher([".claude/settings*.json", ".claude/hooks/**", ".claude/agents/**", ".claude/skills/**", ".claude/commands/**", ".mcp.json", ".sdd/config.json", ".husky/**", "lefthook.y*ml", ".pre-commit-config.yaml"])


def words(name):
    """`payments`, `Payment`, `payment_s` -> `payment`: how ORMs and people vary one entity's name."""
    n = re.sub(r"[^a-z0-9]", "", name.lower())
    return n[:-1] if len(n) > 3 and n.endswith("s") and not n.endswith("ss") else n


class Vocabulary:
    """What belongs to one flag: types, functions, and the module names they live in."""

    def __init__(self, extra=()):
        self.types, self.functions, self.stems = set(extra), set(), set()

    def add_file(self, path, src):
        lang = for_path(path)
        if not lang:
            return
        t, f = lang.declared(src)
        self.types |= t
        self.functions |= f
        stem = re.sub(r"\.\w+$", "", path.rsplit("/", 1)[-1])
        self.stems.add(stem)
        if stem in ("index", "__init__", "mod") or path.endswith(".go"):
            self.stems.add(path.split("/")[-2] if "/" in path else stem)

    def done(self):
        self.entities = {words(t) for t in self.types}
        self.concrete = {t for t in self.types if not re.match(r"I[A-Z]", t)}
        return self


def is_read(name, prefixes):
    """True for getTotal, find_by_id, isPaid. Not for issueRefund or hashPassword: the prefix must be a whole word."""
    low = name.lower().lstrip("_")
    core = name.lstrip("_")
    for p in prefixes:
        if low.startswith(p.lower()):
            rest = core[len(p):]
            if not rest or rest[0].isupper() or rest[0] == "_" or rest[0].isdigit():
                return True
    return False


class Signals:
    """Finds the reason why a piece of one file touches a flag's data."""

    def __init__(self, src, lang, vocab, cfg, flag_cfg):
        self.vocab, self.lang = vocab, lang
        self.reads = cfg.get("read_prefixes", [])
        self.writes = [re.compile(p) for p in cfg.get("write_patterns", [])]
        self.creates = [re.compile(p) for p in flag_cfg.get("creates_patterns", [])]
        recv = set(lang.receivers(src, vocab.types)) if vocab.types else set()
        direct = set()
        for path, names in lang.imports(src):
            last = re.sub(r"\.\w+$", "", path.rstrip("/").rsplit("/", 1)[-1])
            if last not in vocab.stems:
                continue
            for local, original in names.items():
                if original == "*":
                    recv.add(local)
                elif original in vocab.functions:
                    direct.add(local)
        self.recv = {r for r in recv if r not in ("self", "this")}
        self.direct = direct
        alt = alternatives(self.recv)
        self.call_re = re.compile(r"(?<![\w$])(" + alt + r")\s*(?:\?\.|!\.|\.|->|::)\s*(\w+)\s*(?:<[^<>()]*>)?\s*\(") if self.recv else None
        self.set_re = re.compile(r"(?<![\w$])(" + alt + r")\s*(?:\?\.|\.|->)\s*\w+\s*=(?![=>])") if self.recv else None
        self.direct_re = re.compile(r"(?<![.\w$])(" + alternatives(direct) + r")\s*\(") if direct else None
        self.new_re = re.compile(r"\bnew\s+(" + alternatives(vocab.concrete) + r")\s*[({]") if vocab.concrete else None

    def reason(self, body):
        """(text, strong) for the first signal, strong ones first; None when there is none."""
        for rx in self.writes:
            for m in rx.finditer(body):
                target = m.groupdict().get("target")
                if target is None or words(target) in self.vocab.entities:
                    return "writes " + " ".join(m.group(0).split()).strip(" ("), True
        if self.call_re:
            for m in self.call_re.finditer(body):
                if not is_read(m.group(2), self.reads):
                    return f"calls {m.group(1)}.{m.group(2)}", True
        if self.direct_re:
            for m in self.direct_re.finditer(body):
                if not is_read(m.group(1), self.reads):
                    return f"calls {m.group(1)}", True
        for rx in self.creates:
            m = rx.search(body)
            if m:
                return f"creates {m.group(0).strip()}", False
        m = self.new_re.search(body) if self.new_re else None
        if m:
            return f"creates new {m.group(1)}", False
        m = self.set_re.search(body) if self.set_re else None
        if m:
            return f"sets {m.group(0).rstrip('= ')}", False
        return None


def flagged_functions(src, lang, functions, signals, every_signal):
    """({function: reason} that count, {function: reason} that a person should judge). Same-file helpers of a
    counting function count too: an amount worked out in a helper is part of the write."""
    lines = src.split("\n")
    bodies, strong, weak = {}, {}, {}
    for name, a, b in functions:
        body = lang.strip("\n".join(lines[a - 1:b]))
        bodies[name] = bodies.get(name, "") + "\n" + body
        r = signals.reason(body)
        if r and name not in strong:
            if r[1] or every_signal:
                strong[name] = r[0]
                weak.pop(name, None)
            else:
                weak.setdefault(name, r[0])
    frontier = list(strong)
    while frontier:
        nxt = []
        for n in frontier:
            for c in lang.calls(bodies[n]):
                if c in bodies and c not in strong and c != n:
                    strong[c] = f"helper of {n}"
                    weak.pop(c, None)
                    nxt.append(c)
        frontier = nxt
    return strong, weak


def trivial(text):
    s = text.strip()
    return not s or s in ("{", "}", "};", ")", ");", "},", "])", "]", "[", "(") or \
        s.startswith(("//", "/*", "*", "#!", "import ", "from ", "package ", "namespace ", "# ")) or bool(USING.match(s))


USING = re.compile(r"^(?:global\s+)?using\s+(?:static\s+)?[\w.]+(?:\s*=\s*[\w.<>,\s]+)?\s*;")      # an import; `using var x = ...` does something


def vocabularies(repo, files):
    """{flag: Vocabulary} for every flag the scan is configured for."""
    cfg = repo.cfg
    out = {}
    for flag, fcfg in cfg["risk_scan"].get("flags", {}).items():
        globs = cfg["risk_paths"].get(flag) or []
        v = Vocabulary(fcfg.get("extra_types", []))
        inside, shared = matcher(globs), matcher(cfg["risk_scan"].get("shared_files"))
        for p in files:
            if inside(p) and not shared(p):
                v.add_file(p, read(repo.top / p, default=""))
        if v.types or v.functions or fcfg.get("creates_patterns"):
            out[flag] = v.done()
    return out


PICTURES = re.compile(r"\.(?:png|jpe?g|gif|ico|webp|avif|bmp|woff2?|ttf|otf|eot|mp[34]|mov|pdf)$", re.I)
TESTING = re.compile(r"\b(?:describe|it|test|expect|assert\w*|should|unittest|pytest|setUp|beforeEach|Verify)\s*[(.\[]|@Test\b|\[(?:Fact|Theory|Test|TestMethod|TestCase)\b|^\s*(?:def|func|function|public function) [Tt]est|\bRSpec\b", re.M)


def tests_something(text):
    """A file can lie in a folder called `spec` or `test` and still be product code."""
    return not text.strip() or bool(TESTING.search(text))


def scan(repo, base=None, ref=None):
    """(flags, findings, uncertain): findings and uncertain are printable lines."""
    cfg = repo.cfg
    base = base or repo.merge_base(ref or "HEAD")
    kind = classify(cfg)
    every = changed_lines(repo, base, ref)
    names = [r[0] for r in numstat(repo, base, ref)]
    changed = {p: c for p, c in every.items() if kind(p) in ("product", "generated")}
    flags, findings, uncertain = set(), [], []

    where = {f: matcher(g) for f, g in cfg["risk_paths"].items() if g}
    for path in every:
        if OWN_LIMITS(path) and (path != ".sdd/config.json" or changed):  # an agent must never widen its own permissions unnoticed
            flags.add("infra")
            findings.append(f"path infra: {path} (what agents may do here)")
    for path in names:
        k = kind(path)
        for f, m in where.items():
            if not m(path) or k in ("process", "docs"):
                continue
            if k == "tests" and tests_something(read(repo.top / path, default="") if ref is None else show(repo, ref, path) or ""):
                continue
            flags.add(f)
            findings.append(f"path {f}: {path}")
        if path not in every and k in ("product", "generated") and not PICTURES.search(path):
            uncertain.append(f"not readable as text, so only its place was judged: {path}")

    signals = [(s, re.compile(s["pattern"]), matcher(s["files"]) if s.get("files") else None) for s in cfg.get("risk_signals", [])]
    for path, c in sorted(changed.items()):
        for s, rx, only in signals:
            if s["flag"] in flags and s["level"] == "weak" or only and not only(path):
                continue
            hit = next(((n, t, "") for n, t in c["added"] if rx.search(t)), None) or next(((n, t, ", removed line") for n, t in c["removed"] if rx.search(t)), None)
            if hit:
                line = f"text {s['flag']}: {path}:{hit[0]}{hit[2]}: {hit[1].strip()[:110]}"
                if s["level"] == "strong":
                    flags.add(s["flag"])
                    findings.append(line)
                else:
                    uncertain.append(line)

    vocab = vocabularies(repo, tracked(repo))
    shared = matcher(cfg["risk_scan"].get("shared_files"))
    for path, c in sorted(changed.items()):
        todo = {f: v for f, v in vocab.items() if not any(where.get(f, lambda p: False)(p) for p in {c["old"], c["new"]} if p)}
        lang = for_path(path)
        if not todo or not lang:
            continue
        for side, name, lines, src in (("", c["new"], c["added"], read(repo.top / c["new"], default="") if c["new"] and ref is None else show(repo, ref, c["new"]) if c["new"] else ""),
                                       (", removed line", c["old"], c["removed"], show(repo, base, c["old"]) if c["old"] else "")):
            lines = [(n, t) for n, t in lines if not trivial(t)]
            if not lines or not src:
                continue
            functions = lang.functions(src)
            for flag, v in todo.items():
                sig = Signals(src, lang, v, cfg["risk_scan"], cfg["risk_scan"]["flags"][flag])
                strong, weak = flagged_functions(src, lang, functions, sig, shared(path))
                seen = set()
                for n, text in lines:
                    fn = enclosing(functions, n)
                    key = fn[0] if fn else None
                    if key in seen:
                        continue
                    if key in strong:
                        seen.add(key)
                        flags.add(flag)
                        findings.append(f"function {flag}: {path}:{n} {key}() {strong[key]}{side}")
                    elif key in weak:
                        seen.add(key)
                        uncertain.append(f"function {flag}: {path}:{n} {key}() {weak[key]}{side}")
                    elif key is None:
                        r = sig.reason(lang.strip(text))
                        if r and (r[1] or shared(path)):
                            flags.add(flag)
                            findings.append(f"function {flag}: {path}:{n} (outside functions) {r[0]}{side}")
    return flags, findings, uncertain


def explain(repo):
    """What the scan would count today, without a diff: for tuning the config during setup."""
    files = tracked(repo)
    vocab = vocabularies(repo, files)
    cfg, kind = repo.cfg, classify(repo.cfg)
    for flag, globs in cfg["risk_paths"].items():
        inside = matcher(globs)
        n = sum(1 for p in files if inside(p))
        say(f"{flag}: {n} files by location" + (f", vocabulary of {len(vocab[flag].types)} types and {len(vocab[flag].functions)} functions" if flag in vocab else ""))
    shared = matcher(cfg["risk_scan"].get("shared_files"))
    for flag, v in vocab.items():
        inside = matcher(cfg["risk_paths"].get(flag))
        for p in files:
            lang = for_path(p)
            if not lang or inside(p) or kind(p) != "product":
                continue
            src = read(repo.top / p, default="")
            sig = Signals(src, lang, v, cfg["risk_scan"], cfg["risk_scan"]["flags"][flag])
            strong, _ = flagged_functions(src, lang, lang.functions(src), sig, shared(p))
            if strong:
                say(f"\n{p} [{flag}]" + (" (shared file)" if shared(p) else ""))
                for name, why in sorted(strong.items()):
                    say(f"  {name}(): {why}")


def cmd_risk(a):
    repo = Repo()
    if a.explain:
        explain(repo)
        return 0
    from . import task
    t = task.current(repo, a.name, required=False)
    flags, findings, uncertain = scan(repo)
    for line in findings:
        say(line)
    for line in uncertain:
        say("decide: " + line)
    order = [f for f in repo.cfg["risk_paths"] if f in flags] + sorted(flags - set(repo.cfg["risk_paths"]))
    say("flags: " + (", ".join(order) if order else "none"))
    if t:
        missing = [f for f in order if f not in t["risk"]]
        if missing:
            say(f"not planned for in this task: {natural(missing)}. Record it with: sdd task escalate --risk {','.join(missing)} --why \"<what the change does there>\"")
            return 1
    return 0
