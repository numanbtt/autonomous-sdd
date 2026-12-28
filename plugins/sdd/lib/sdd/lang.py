"""Finds functions, declared names and typed variables in source files, without a compiler.

Used to say which function a changed line belongs to and whether that function touches sensitive data.
It only has to be right about function boundaries and names; anything it cannot read is reported as
uncertain by the callers, never silently passed.
"""
from __future__ import annotations

import ast
import re

IDENT = r"[A-Za-z_$][\w$]*"


class Language:
    name = ""
    extensions = ()
    comment = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
    keywords = {"if", "for", "foreach", "while", "switch", "catch", "using", "return", "nameof", "typeof", "new", "lock", "sizeof",
                "default", "when", "await", "base", "this", "super", "checked", "unchecked", "fixed", "throw", "get", "set", "init",
                "do", "else", "try", "finally", "with", "function", "import", "export", "case", "delete", "void", "yield", "synchronized",
                "constructor", "in", "of", "instanceof", "elseif", "echo", "isset", "empty", "array", "match", "fn", "assert", "func", "go",
                "defer", "select", "range", "make", "append", "len", "cap", "panic", "recover", "print", "elif", "except", "lambda", "not", "and", "or"}
    # patterns that open a function; group 1 is its name
    starts = ()
    types = re.compile(r"(?!x)x")        # declared types; group 1
    callables = re.compile(r"(?!x)x")    # top-level functions other files can call; group 1
    raw_strings = ()                     # (open, close) pairs without escapes
    char_quote = True                    # 'x' is a character, not a string
    regex_literals = False

    def functions(self, src):
        """[(name, first_line, last_line)], 1-based. Functions nested in another belong to the outer one."""
        lines, offsets, pos = src.split("\n"), [], 0
        for l in lines:
            offsets.append(pos)
            pos += len(l) + 1
        blank = self.blank(src)
        blank_lines = blank.split("\n")
        found = []
        for i, line in enumerate(blank_lines):
            for rx in self.starts:
                m = rx.search(line)
                if not m or m.group(1) in self.keywords:
                    continue
                name = self.label(m, lines[i])
                if self.accepts(blank, offsets[i] + m.end(), m):
                    found.append((i, name))
                    break
        kept, last_end = [], -1
        for i, name in found:
            if i <= last_end:
                continue
            end = self.end(blank, offsets[i], len(blank))
            last = blank.count("\n", 0, end) if end is not None else len(lines) - 1
            kept.append((name, i + 1, last + 1))
            last_end = last
        return kept

    def label(self, m, line):
        return m.group(1)

    def accepts(self, src, after, m):
        return True

    def blank(self, src):
        """The source with comments and string contents replaced by spaces, so braces and names inside them don't count."""
        out, i, n = list(src), 0, len(src)

        def wipe(a, b):
            for k in range(a, min(b, n)):
                if out[k] != "\n":
                    out[k] = " "
        prev = ""
        while i < n:
            c = src[i]
            if src.startswith("//", i) or (c == "#" and self.hash_comment(src, i)):
                j = src.find("\n", i)
                j = n if j < 0 else j
                wipe(i, j)
                i = j
                continue
            if src.startswith("/*", i):
                j = src.find("*/", i + 2)
                j = n if j < 0 else j + 2
                wipe(i, j)
                i = j
                continue
            raw = next(((a, b) for a, b in self.raw_strings if src.startswith(a, i)), None)
            if raw:
                j = i + len(raw[0])
                while True:
                    j = src.find(raw[1], j)
                    if j < 0:
                        j = n
                        break
                    if raw[1] == '"' and src.startswith('""', j):  # doubled quote inside a C# verbatim string
                        j += 2
                        continue
                    break
                wipe(i + len(raw[0]), j)
                i = min(n, j + len(raw[1]))
                prev = '"'
                continue
            if c == "`" and self.name in ("typescript", "javascript"):
                i = self.template(src, i, wipe)
                prev = "`"
                continue
            if c == '"' or c == "'":
                j = i + 1
                limit = i + 12 if c == "'" and self.char_quote else n
                while j < limit and src[j] != c and src[j] != "\n":
                    j += 2 if src[j] == "\\" else 1
                wipe(i + 1, j)
                i = min(n, j + 1)
                prev = c
                continue
            if c == "/" and self.regex_literals and (prev in "(,=:[!&|?{};+\n" or prev == "" or re.search(r"\b(?:return|typeof|case)\s*$", src[max(0, i - 12):i])):
                j, cls = i + 1, False
                while j < n and src[j] != "\n" and (src[j] != "/" or cls):
                    cls = True if src[j] == "[" else False if src[j] == "]" else cls
                    j += 2 if src[j] == "\\" else 1
                if j < n and src[j] == "/":
                    wipe(i + 1, j)
                    i = j + 1
                    prev = "/"
                    continue
            if not c.isspace():
                prev = c
            i += 1
        return "".join(out)

    def hash_comment(self, src, i):
        return False

    @staticmethod
    def template(src, i, wipe):
        """A JavaScript template literal, with ${...} parts that may hold more templates."""
        j, n, start = i + 1, len(src), i + 1
        while j < n:
            if src[j] == "\\":
                j += 2
            elif src[j] == "`":
                wipe(start, j)
                return j + 1
            elif src.startswith("${", j):
                depth, j = 1, j + 2
                while j < n and depth:
                    if src[j] == "`":
                        j = Language.template(src, j, wipe)
                        continue
                    depth += {"{": 1, "}": -1}.get(src[j], 0)
                    j += 1
            else:
                j += 1
        wipe(start, n)
        return n

    def end(self, src, start, limit):
        """Offset where the function that starts here ends: its closing brace, or the end of a one-expression body."""
        depth, paren, opened, i, prev = 0, 0, False, start, ""
        while i < limit:
            c = src[i]
            if c in "([":
                paren += 1
            elif c in ")]":
                paren -= 1
            elif c == "{":
                if not opened and paren > 0:
                    i = self.skip_braces(src, i, limit)       # a type or default value inside the parameter list
                    prev = "}"
                    continue
                if not opened and prev in "<,:|&":
                    i = self.skip_braces(src, i, limit)       # an object type in the return type
                    prev = "}"
                    continue
                depth += 1
                opened = True
            elif c == "}":
                if not opened and paren <= 0:
                    return max(start, i - 1)                  # the enclosing block closed: a body-less member
                depth -= 1
                if opened and depth == 0:
                    return i
            elif c == ";" and not opened and paren <= 0:
                return i
            elif c == "\n" and not opened and paren <= 0 and self.newline_ends(src, start, i):
                return i
            if not c.isspace():
                prev = c
            i += 1
        return None

    def newline_ends(self, src, start, i):
        return False

    @staticmethod
    def skip_braces(src, i, limit):
        depth = 0
        while i < limit:
            depth += {"{": 1, "}": -1}.get(src[i], 0)
            i += 1
            if depth == 0:
                return i
        return limit

    @staticmethod
    def after_parens(src, i):
        """Offset just after the parenthesis group whose '(' is the last one before i."""
        i = src.rfind("(", 0, i)
        depth = 0
        while 0 <= i < len(src):
            depth += {"(": 1, ")": -1}.get(src[i], 0)
            i += 1
            if depth == 0:
                return i
        return len(src)

    def declared(self, src):
        """(types, functions) this file declares for others to use."""
        text = self.blank(src)
        return set(self.types.findall(text)), {f for f in self.callables.findall(text) if f not in self.keywords}

    def receivers(self, src, vocab):
        """Names of variables, fields and parameters whose declared type is in vocab."""
        return set()

    def imports(self, src):
        """[(module path, {local name: original name or '*'})]"""
        return []

    def calls(self, body):
        return [c for c in re.findall(r"(?<![.\w$])(?:this\.|self\.|\$this->)?(" + IDENT + r")\s*(?:<[^<>()]*>)?\s*\(", body) if c not in self.keywords]

    def strip(self, body):
        return self.comment.sub(" ", body)


def alternatives(names):
    return "|".join(sorted(map(re.escape, names), key=len, reverse=True)) or r"(?!x)x"


class CSharp(Language):
    name = "csharp"
    extensions = (".cs",)
    raw_strings = (('"""', '"""'), ('$@"', '"'), ('@$"', '"'), ('@"', '"'))
    types = re.compile(r"\b(?:class|interface|enum|record|struct)\s+([A-Z]\w*)")
    starts = (re.compile(
        r"^\s*(?:\[[^\]]*\]\s*)*(?:(?:public|private|protected|internal|static|async|virtual|override|sealed|abstract|new|partial|extern|unsafe)\s+)+"
        r"(?!(?:class|interface|enum|record|struct|delegate|event|readonly|const)\b)(?:[\w<>\[\],.?()\s]+?\s+)?([A-Za-z_]\w*)\s*(?:<[^<>()]*>)?\s*\((?!.*=\s*new\b)"),)

    def declared(self, src):
        found, _ = super().declared(src)
        return found | {"I" + t for t in found if not (t.startswith("I") and t[1:2].isupper())}, set()  # Foo is used through IFoo

    def receivers(self, src, vocab):
        alt = alternatives(vocab)
        names = set(re.findall(r"\b(?:" + alt + r")(?:<[^<>]*>)?\??\s+(_?[a-z]\w*)\s*[,);={]", src))
        return names | set(re.findall(r"\bvar\s+(\w+)\s*=\s*[^;]*?\bGet(?:Required)?Service<\s*(?:" + alt + r")\s*>", src)) \
            | set(re.findall(r"\bvar\s+(\w+)\s*=\s*new\s+(?:" + alt + r")\b", src))


class Java(Language):
    name = "java"
    extensions = (".java", ".kt")
    raw_strings = (('"""', '"""'),)
    types = re.compile(r"\b(?:class|interface|enum|record|object)\s+([A-Z]\w*)")
    starts = (
        re.compile(r"^\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:(?:public|private|protected|static|final|abstract|synchronized|native|default)\s+)+"
                   r"(?!(?:class|interface|enum|record)\b)(?:<[^>]+>\s+)?(?:[\w<>\[\],.?&\s]+?\s+)?([A-Za-z_]\w*)\s*\("),
        re.compile(r"^\s*(?:(?:public|private|protected|internal|override|open|suspend|inline|operator|abstract|final)\s+)*fun\s+(?:<[^>]+>\s*)?(?:[\w<>?.]+\.)?([A-Za-z_]\w*)\s*\("),
        re.compile(r"^\s*(?!return\b|new\b|else\b|throw\b)[\w<>\[\],.?]+\s+([a-z]\w*)\s*\([^;]*\)\s*(?:throws\s+[\w.,\s]+)?\{\s*$"),
    )

    def receivers(self, src, vocab):
        alt = alternatives(vocab)
        return set(re.findall(r"\b(?:" + alt + r")(?:<[^<>]*>)?\s+([a-z]\w*)\s*[,);=]", src)) \
            | set(re.findall(r"\b([a-z]\w*)\s*:\s*(?:" + alt + r")\b", src)) \
            | set(re.findall(r"\b(?:var|val)\s+(\w+)\s*=\s*(?:new\s+)?(?:" + alt + r")\s*\(", src))


class Go(Language):
    name = "go"
    extensions = (".go",)
    raw_strings = (("`", "`"),)
    types = re.compile(r"^type\s+([A-Z]\w*)\s", re.M)
    callables = re.compile(r"^func\s+([A-Z]\w*)\s*[\[(]", re.M)
    starts = (re.compile(r"^func\s+(?:\([^)]*\)\s*)?(\w+)\s*(?:\[[^\]]*\])?\("),)

    def receivers(self, src, vocab):
        alt = alternatives(vocab)
        return set(re.findall(r"\b([a-z]\w*)\s+\*?(?:\w+\.)?(?:" + alt + r")\b", src)) \
            | set(re.findall(r"\b(\w+)\s*:=\s*&?(?:\w+\.)?(?:" + alt + r")\s*\{", src))

    def imports(self, src):
        out = []
        for alias, path in re.findall(r'^\s*(?:import\s+)?(\w+\s+)?"([^"\n]+)"\s*$', src, re.M):
            out.append((path, {(alias.strip() or path.rsplit("/", 1)[-1]): "*"}))
        return out


class TypeScript(Language):
    name = "typescript"
    extensions = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte")
    char_quote = False
    regex_literals = True
    types = re.compile(r"\b(?:class|interface|enum|type)\s+([A-Z]\w*)")
    callables = re.compile(r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function\s*\*?\s*|const\s+|let\s+|var\s+)(" + IDENT + ")", re.M)
    ROUTE = re.compile(r"\b(?:app|server|fastify|api|\w*[Rr]outer?s?)\s*\.\s*(get|post|put|patch|delete|all|use)\s*\(\s*['\"`]")
    starts = (
        ROUTE,
        re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(" + IDENT + r")\s*(?:<[^>]*>)?\s*\("),
        re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+(" + IDENT + r")\s*(?::[^=]+)?=\s*(?:async\s+)?(?:function\b[^(]*\(|(?:<[^>]*>\s*)?\(|" + IDENT + r"\s*=>)"),
        re.compile(r"^\s*(?:(?:public|private|protected|static|readonly|override)\s+)*(" + IDENT + r")\s*(?::[^=(]+)?[=:]\s*(?:async\s+)?(?:function\b[^(]*\(|(?:<[^>]*>\s*)?\(|" + IDENT + r"\s*=>)"),
        re.compile(r"^\s*(?:(?:public|private|protected|static|async|get|set|override|abstract)\s+)*\*?\s*(#?" + IDENT + r")\s*(?:<[^>()]*>)?\s*\("),
    )

    def label(self, m, line):
        if m.re is self.ROUTE:
            path = re.search(r"\(\s*['\"`]([^'\"`]*)", line[m.start():])
            return f"{m.group(1).upper()} {path.group(1) if path else ''}".strip()
        return m.group(1)

    def accepts(self, src, after, m):
        if m.re is self.ROUTE:
            return True
        text = m.group(0)
        if text.rstrip().endswith("=>"):
            return True
        rest = src[self.after_parens(src, after):][:400]
        if "function" in text:
            return bool(re.match(r"\s*(?::[^;]*?)?\{", rest))
        if m.re in (self.starts[2], self.starts[3]):
            return bool(re.match(r"\s*(?::(?:[^={;]|\{[^{}]*\})+)?=>", rest))
        return bool(re.match(r"\s*(?::(?:[^={;]|\{[^{}]*\})+)?\{", rest))

    def newline_ends(self, src, start, i):
        """`const f = (x) => x + 1` without a semicolon ends with its line, unless the expression goes on."""
        head = src[start:i]
        if "=>" not in head or re.search(r"(?:=>|[=+\-*/%&|?:,.(<\[]|&&|\|\|)\s*$", head):
            return False
        return not re.match(r"\s*(?:[.?:+\-*/&|=),]|\{)", src[i:i + 200])

    def declared(self, src):
        types, funcs = super().declared(src)
        for block in re.findall(r"\bexport\s*\{([^}]*)\}", src) + re.findall(r"\bmodule\.exports\s*=\s*\{([^}]*)\}", src):
            for part in block.split(","):
                name = re.split(r"\s+as\s+|:", part.strip())
                if re.fullmatch(IDENT, name[-1].strip() if " as " in part else name[0].strip()):
                    funcs.add(name[-1].strip() if " as " in part else name[0].strip())
        funcs |= set(re.findall(r"\b(?:module\.)?exports\.(" + IDENT + r")\s*=", src))
        return types, funcs - types

    def receivers(self, src, vocab):
        alt = alternatives(vocab)
        return set(re.findall(r"\b(" + IDENT + r")\??\s*:\s*(?:" + alt + r")\b", src)) \
            | set(re.findall(r"\b(" + IDENT + r")\s*(?::[^=\n]+)?=\s*(?:await\s+)?(?:new\s+|inject\(\s*|\w+\.get\(\s*)(?:" + alt + r")\b", src))

    def imports(self, src):
        out = []
        for names, path in re.findall(r"^\s*import\s+(?:type\s+)?([^;'\"]+?)\s+from\s+['\"]([^'\"]+)['\"]", src, re.M):
            out.append((path, self.names(names)))
        for names, path in re.findall(r"\b(?:const|let|var)\s+(\{[^}]*\}|" + IDENT + r")\s*=\s*(?:await\s+)?(?:require|import)\(\s*['\"]([^'\"]+)['\"]\s*\)", src):
            out.append((path, self.names(names.replace(":", " as "))))
        return out

    @staticmethod
    def names(text):
        out = {}
        for block in re.findall(r"\{([^}]*)\}", text):
            for part in block.split(","):
                bits = re.split(r"\s+as\s+", re.sub(r"^\s*type\s+", "", part.strip()))
                if bits[0]:
                    out[bits[-1].strip()] = bits[0].strip()
        for bit in re.sub(r"\{[^}]*\}", "", text).split(","):
            bit = re.sub(r"^\*\s+as\s+", "", bit.strip())
            if re.fullmatch(IDENT, bit):
                out[bit] = "*"
        return out


class Php(Language):
    name = "php"
    extensions = (".php",)
    char_quote = False
    comment = re.compile(r"//[^\n]*|#(?!\[)[^\n]*|/\*.*?\*/", re.S)
    types = re.compile(r"\b(?:class|interface|trait|enum)\s+([A-Z]\w*)")
    starts = (re.compile(r"^\s*(?:(?:public|private|protected|static|final|abstract)\s+)*function\s+&?(\w+)\s*\("),)

    def hash_comment(self, src, i):
        return src[i + 1:i + 2] != "["

    def receivers(self, src, vocab):
        alt = alternatives(vocab)
        names = re.findall(r"\b(?:" + alt + r")\s+\$(\w+)", src) + re.findall(r"\$(?:this->)?(\w+)\s*=\s*new\s+(?:" + alt + r")\b", src)
        return set(names)


class Python(Language):
    name = "python"
    extensions = (".py",)
    comment = re.compile(r"#[^\n]*")
    types = re.compile(r"^class\s+([A-Za-z_]\w*)", re.M)
    callables = re.compile(r"^(?:async\s+)?def\s+([A-Za-z]\w*)", re.M)

    def blank(self, src):
        return re.sub(r"(?s)\"\"\".*?\"\"\"|'''.*?'''", lambda m: re.sub(r"[^\n]", " ", m.group(0)), src)

    def functions(self, src):
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError, RecursionError):
            return self.by_indent(src)
        out = []

        def visit(node):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    first = min([child.lineno] + [d.lineno for d in child.decorator_list])
                    out.append((child.name, first, child.end_lineno))
                else:
                    visit(child)
        visit(tree)
        return sorted(out, key=lambda f: f[1])

    @staticmethod
    def by_indent(src):
        lines, out, i = src.split("\n"), [], 0
        while i < len(lines):
            m = re.match(r"^(\s*)(?:async\s+)?def\s+(\w+)", lines[i])
            if not m:
                i += 1
                continue
            j, last = i + 1, i
            while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > len(m.group(1)) or lines[j].lstrip().startswith((")", "#"))):
                if lines[j].strip():
                    last = j
                j += 1
            out.append((m.group(2), i + 1, last + 1))
            i = j
        return out

    def receivers(self, src, vocab):
        alt = alternatives(vocab)
        return set(re.findall(r"\b(\w+)\s*:\s*(?:Optional\[)?[\"']?(?:\w+\.)*(?:" + alt + r")\b", src)) \
            | set(re.findall(r"\b(?:self\.)?(\w+)\s*(?::[^=\n]+)?=\s*(?:\w+\.)*(?:" + alt + r")\s*\(", src))

    def imports(self, src):
        out = []
        for path, names in re.findall(r"^\s*from\s+([\w.]+)\s+import\s+(\([^)]*\)|[^\n]+)", src, re.M):
            local = {}
            for part in re.sub(r"#[^\n]*", "", names).strip("()").split(","):
                bits = part.split(" as ")
                if re.fullmatch(r"\s*\w+\s*", bits[0]):
                    local[bits[-1].strip()] = bits[0].strip()
            out.append((path.replace(".", "/"), local))
            out += [(path.replace(".", "/") + "/" + orig, {name: "*"}) for name, orig in local.items()]
        for path, alias in re.findall(r"^\s*import\s+([\w.]+)(?:\s+as\s+(\w+))?", src, re.M):
            out.append((path.replace(".", "/"), {alias or path.split(".")[-1]: "*"}))
        return out


class Ruby(Python):
    name = "ruby"
    extensions = (".rb",)
    types = re.compile(r"^\s*(?:class|module)\s+(?:\w+::)*([A-Z]\w*)", re.M)
    callables = re.compile(r"(?!x)x")

    def functions(self, src):
        lines, out = src.split("\n"), []
        for i, line in enumerate(lines):
            m = re.match(r"^(\s*)def\s+(?:self\.)?([\w?!=]+)", line)
            if m and not (out and i < out[-1][2]):
                end = next((j for j in range(i + 1, len(lines)) if re.match(re.escape(m.group(1)) + r"end\b", lines[j])), len(lines) - 1)
                out.append((m.group(2), i + 1, end + 1))
        return out

    def receivers(self, src, vocab):
        return set(re.findall(r"\b@?(\w+)\s*=\s*(?:" + alternatives(vocab) + r")\.\w+", src))

    def imports(self, src):
        return []


LANGUAGES = [CSharp(), Java(), Go(), TypeScript(), Php(), Python(), Ruby()]


def for_path(path):
    lower = path.lower()
    return next((l for l in LANGUAGES if lower.endswith(l.extensions)), None)


def enclosing(functions, line):
    """The function a line belongs to, or None."""
    best = None
    for f in functions:
        if f[1] <= line <= f[2] and (best is None or f[1] >= best[1]):
            best = f
    return best
