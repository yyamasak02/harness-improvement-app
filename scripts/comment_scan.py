import os
import re
import subprocess
import sys

LANGS = {".go": "go", ".ts": "ts", ".tsx": "ts", ".sh": "sh", ".py": "py"}
EXCLUDED = re.compile(r"(^|/)(node_modules|testdata)/|^frontend/(wailsjs|dist)/|^build/")
GENERATED = re.compile(r"^// Code generated .* DO NOT EDIT\.$", re.M)
REGEX_BEFORE_WORDS = {"return", "typeof", "case", "in", "of", "delete", "void", "throw", "new",
                      "instanceof", "else", "do", "yield", "await"}
REGEX_BEFORE_CHARS = set("(,=:[!&|?{;+-*%<>~^")
GO_DIRECTIVE = re.compile(r"^//(go:(build|embed|generate)\b|\s*\+build\b|\s*nolint\b)")
GO_TOP_DECL = re.compile(r"^(package\s|(func\s+(\([^)]*\)\s*)?|type\s+|var\s+|const\s+)[A-Z]\w*)")
GO_MEMBER_DECL = re.compile(r"^\s+[A-Z]\w*\b")
GO_GROUP_WORDS = {"type", "var", "const"}
GO_TYPE_WORDS = {"struct", "interface"}
TS_DIRECTIVE = re.compile(r"eslint-(disable|enable)|@ts-expect-error|^///\s*<reference\s")
HASH_DIRECTIVE = {"py": re.compile(r"^#\s*(noqa\b|type:\s*ignore\b)"), "sh": re.compile(r"^#\s*shellcheck\s")}
HEREDOC = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
REASON = re.compile(r"^(//|#)\s*理由[:：]\s*\S")
LINE_COMMENT = re.compile(r"^(//(?!/)|#)")
DECL_COMMENT_MAX = 60
GO_DECL = re.compile(r"^(func|type)\s")
GO_IFACE_METHOD = re.compile(r"^\s+[A-Za-z_]\w*\s*\(")
GO_GROUP_TYPE = re.compile(r"^\s+[A-Za-z_]\w*(\[[^\]]*\])?\s*=?\s*\S")
GO_PRAGMA = re.compile(r"^//(?!\s)\S")
TS_DECL = re.compile(r"^\s*(export\s+)?(default\s+)?(declare\s+)?(abstract\s+)?(async\s+)?"
                     r"(function\b|class\b|interface\b|enum\b|type\s+[\w$]+[^=]*=|"
                     r"(const|let)\s+[\w$]+\s*(:[^=]+)?=\s*(async\s+)?"
                     r"(function\b|(<[^>]*>\s*)?\([^)]*\)\s*(:\s*[^=]+)?=>|[\w$]+\s*=>))")
TS_METHOD = re.compile(r"^\s*((public|private|protected|static|readonly|async|override|get|set)\s+)*"
                       r"(?!(if|for|while|switch|catch|return|function)\b)[\w$#]+\s*(<[^>]*>)?\s*\([^()]*\)"
                       r"\s*(:\s*[^={]+)?\{\s*$")
PY_DECL = re.compile(r"^\s*(@[A-Za-z_][\w.]*(\(.*)?\s*$|(async\s+)?def\s|class\s)")
TS_SIGNATURE = re.compile(r"^\s*(readonly\s+)?[\w$]+\??\s*(<[^>]*>)?\s*\([^()]*\)\s*:\s*[^=;{]+;?\s*$")
SH_DECL = re.compile(r"^\s*(function\s+[\w-]+|[\w-]+\s*\(\)\s*)")
GUIDE = ("このコメントは許可されていません（#242・#292）。許可: 関数・メソッド・型・クラスの宣言の直前の 1 行コメント"
         f"（{DECL_COMMENT_MAX} 文字以内・処理の概要だけ。Go は // の後に空白を入れる）、`理由:` で始まるコメント（仕様上の理由）、"
         "Go のエクスポート識別子・package の doc コメント、指示子"
         "（//go:build・//go:embed・//go:generate・//nolint・eslint-disable・@ts-expect-error・/// <reference>・"
         "# noqa・# type: ignore・# shellcheck）、シバン、privacy-allow:。仕様は docs/spec.md に書くこと")


def lang_of(path):
    if EXCLUDED.search(path):
        return None
    return LANGS.get(os.path.splitext(path)[1])


def skip_quoted(src, i, quote, multiline):
    n = len(src)
    i += 1
    while i < n:
        c = src[i]
        if c == "\\":
            i += 2
            continue
        if c == quote:
            return i + 1
        if c == "\n" and not multiline:
            return i
        i += 1
    return n


def skip_regex(src, i):
    n = len(src)
    j = i + 1
    in_class = False
    while j < n:
        c = src[j]
        if c == "\n":
            return None
        if c == "\\":
            j += 2
            continue
        if c == "[":
            in_class = True
        elif c == "]":
            in_class = False
        elif c == "/" and not in_class:
            return j + 1
        j += 1
    return None


def scan_template(src, i, stack):
    n = len(src)
    while i < n:
        c = src[i]
        if c == "\\":
            i += 2
            continue
        if c == "`":
            return i + 1
        if src.startswith("${", i):
            stack.append(0)
            return i + 2
        i += 1
    return n


def add_comment(out, src, start, end):
    line = src.count("\n", 0, start) + 1
    for k, part in enumerate(src[start:end].split("\n")):
        out.append((line + k, part.strip()))


def go_block_kind(blocks, opener, prev_word, line_text):
    parent = blocks[-1] if blocks else "top"
    if parent == "top" and opener == "(" and prev_word in GO_GROUP_WORDS:
        return "decl:type" if prev_word == "type" else "decl:value"
    if opener == "{" and prev_word in GO_TYPE_WORDS:
        if is_decl_kind(parent) or (parent == "top" and line_text.lstrip().startswith("type ")):
            return "decl:" + prev_word
    return "other"


def is_decl_kind(kind):
    return kind.startswith("decl")


def scan_c_like(src, lang, line_kinds=None):
    out = []
    i, n = 0, len(src)
    prev_char, prev_word = "", ""
    stack = []
    blocks = []
    seen_i, seen_line = 0, 1
    while i < n:
        c = src[i]
        if lang == "go" and line_kinds is not None and c in "\n{}()":
            seen_line += src.count("\n", seen_i, i)
            seen_i = i
            if c == "\n":
                line_kinds[seen_line + 1] = blocks[-1] if blocks else "top"
            elif c in "{(":
                line_start = src.rfind("\n", 0, i) + 1
                blocks.append(go_block_kind(blocks, c, prev_word, src[line_start:i]))
            elif blocks:
                blocks.pop()
        if src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            add_comment(out, src, i, j)
            i = j
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            add_comment(out, src, i, j)
            i = j
            continue
        if c in "\"'":
            i = skip_quoted(src, i, c, False)
            prev_char, prev_word = "x", ""
            continue
        if c == "`":
            if lang == "go":
                j = src.find("`", i + 1)
                i = n if j < 0 else j + 1
            else:
                i = scan_template(src, i + 1, stack)
            prev_char, prev_word = "x", ""
            continue
        if lang == "ts":
            if c == "{" and stack:
                stack[-1] += 1
            elif c == "}" and stack:
                if stack[-1] == 0:
                    stack.pop()
                    i = scan_template(src, i + 1, stack)
                    prev_char, prev_word = "x", ""
                    continue
                stack[-1] -= 1
            elif c == "/" and prev_char != "<" and (prev_char in REGEX_BEFORE_CHARS or prev_char == ""
                                                    or prev_word in REGEX_BEFORE_WORDS):
                j = skip_regex(src, i)
                if j is not None:
                    i = j
                    prev_char, prev_word = "x", ""
                    continue
        if c.isalnum() or c in "_$":
            m = re.match(r"[\w$]+", src[i:i + 64])
            prev_word, prev_char = m.group(0), "x"
            i += len(m.group(0))
            continue
        if not c.isspace():
            prev_char, prev_word = c, ""
        i += 1
    return out


def scan_hash(src, lang):
    out = []
    i, n = 0, len(src)
    pending = []
    while i < n:
        c = src[i]
        if c == "\n":
            i += 1
            for strip_tabs, word in pending:
                while i < n:
                    j = src.find("\n", i)
                    j = n if j < 0 else j
                    body = src[i:j]
                    i = j + 1
                    if (body.lstrip("\t") if strip_tabs else body).rstrip() == word:
                        break
            pending = []
            continue
        if c == "\\":
            i += 2
            continue
        if lang == "py" and c in "\"'":
            triple = src.startswith(c * 3, i)
            if triple:
                j = i + 3
                while j < n and not src.startswith(c * 3, j):
                    j += 2 if src[j] == "\\" else 1
                i = min(n, j + 3)
            else:
                i = skip_quoted(src, i, c, False)
            continue
        if lang == "sh" and c == "'":
            j = src.find("'", i + 1)
            i = n if j < 0 else j + 1
            continue
        if lang == "sh" and c == '"':
            i = skip_quoted(src, i, c, True)
            continue
        if lang == "sh" and src.startswith("<<", i) and not src.startswith("<<<", i):
            m = HEREDOC.match(src, i)
            if m:
                pending.append((m.group(1) == "-", m.group(3)))
                i = m.end()
                continue
        if c == "#" and (lang == "py" or i == 0 or src[i - 1] in " \t\n;|&()"):
            j = src.find("\n", i)
            j = n if j < 0 else j
            add_comment(out, src, i, j)
            i = j
            continue
        i += 1
    return out


def line_kind(line_kinds, line):
    while line > 1 and line not in line_kinds:
        line -= 1
    return line_kinds.get(line, "top")


def go_doc_allowed(line, lines, comment_lines, line_kinds):
    k = line
    while k < len(lines) and k + 1 in comment_lines:
        k += 1
    if k >= len(lines):
        return False
    kind = line_kind(line_kinds, k + 1)
    if kind == "top":
        return bool(GO_TOP_DECL.match(lines[k]))
    return is_decl_kind(kind) and bool(GO_MEMBER_DECL.match(lines[k]))


def is_decl_line(lang, line, lines, line_kinds):
    if line > len(lines):
        return False
    src = lines[line - 1]
    if lang == "go":
        kind = line_kind(line_kinds, line)
        if kind == "top":
            return bool(GO_DECL.match(src))
        if kind == "decl:interface":
            return bool(GO_IFACE_METHOD.match(src))
        return kind == "decl:type" and bool(GO_GROUP_TYPE.match(src))
    if lang == "ts":
        return bool(TS_DECL.match(src) or TS_METHOD.match(src) or TS_SIGNATURE.match(src))
    if lang == "py":
        return bool(PY_DECL.match(src))
    return bool(SH_DECL.match(src))


def is_directive(lang, text):
    if lang == "go":
        return bool(GO_DIRECTIVE.match(text))
    if lang == "ts":
        return bool(TS_DIRECTIVE.search(text))
    return bool(HASH_DIRECTIVE[lang].match(text))


def exempt_prev(lang, line, lines):
    text = lines[line - 1].strip()
    return (line == 1 and text.startswith("#!")) or is_directive(lang, text)


def decl_comment_allowed(lang, line, text, lines, comment_lines, line_kinds):
    m = LINE_COMMENT.match(text)
    if lang == "go" and GO_PRAGMA.match(text):
        return False
    if not m or line not in comment_lines or (line - 1 in comment_lines and not exempt_prev(lang, line - 1, lines)):
        return False
    body = text[len(m.group(0)):].strip()
    if not body or len(body) > DECL_COMMENT_MAX:
        return False
    return is_decl_line(lang, line + 1, lines, line_kinds)


def allowed(lang, line, text, lines, comment_lines, line_kinds):
    if "privacy-allow:" in text or REASON.match(text):
        return True
    if decl_comment_allowed(lang, line, text, lines, comment_lines, line_kinds):
        return True
    if lang in ("sh", "py") and line == 1 and text.startswith("#!"):
        return True
    if is_directive(lang, text):
        return True
    return lang == "go" and line in comment_lines and go_doc_allowed(line, lines, comment_lines, line_kinds)


def find_violations(path, src, only_lines=None):
    lang = lang_of(path)
    if lang is None or (lang == "go" and GENERATED.search(src)):
        return []
    line_kinds = {}
    comments = scan_c_like(src, lang, line_kinds) if lang in ("go", "ts") else scan_hash(src, lang)
    lines = src.split("\n")
    comment_lines = {ln for ln, text in comments if text and lines[ln - 1].strip() == text}
    out = []
    for ln, text in comments:
        if not text or (only_lines is not None and ln not in only_lines):
            continue
        if not allowed(lang, ln, text, lines, comment_lines, line_kinds):
            out.append((path, ln, lang, text))
    return out


def git(*args):
    r = subprocess.run(["git", "-c", "core.quotePath=false", *args], capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stderr)
        sys.exit(2)
    return r.stdout


def added_lines(diff_args):
    result, path = {}, None
    for row in git("diff", "-U0", "--no-color", "--no-ext-diff", "--diff-filter=ACMR", *diff_args).splitlines():
        if row.startswith("+++ "):
            path = row[6:].rstrip("\t") if row.startswith("+++ b/") else None
            if path is not None:
                result.setdefault(path, set())
        elif row.startswith("@@") and path is not None:
            m = re.search(r"\+(\d+)(?:,(\d+))?", row)
            start, count = int(m.group(1)), int(m.group(2) or "1")
            result[path].update(range(start, start + count))
    return result


def scan_diff(diff_args, rev):
    found = []
    for path, nums in sorted(added_lines(diff_args).items()):
        if nums and lang_of(path):
            found += find_violations(path, git("show", f"{rev}:{path}"), nums)
    return found


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def report(found):
    for path, ln, lang, text in found:
        print(f"{path}:{ln}: [{lang}] {text[:80]}")


def main(argv):
    mode = argv[1] if len(argv) > 1 else ""
    if mode == "staged":
        found = scan_diff(["--cached"], "")
    elif mode == "range" and len(argv) == 3:
        found = scan_diff([f"{argv[2]}...HEAD"], "HEAD")
    elif mode == "files" and len(argv) > 2:
        found = [v for p in argv[2:] for v in find_violations(p, read_text(p))]
    elif mode == "--all":
        found = [v for p in git("ls-files").splitlines() if lang_of(p) and os.path.isfile(p)
                 for v in find_violations(p, read_text(p))]
        counts = {}
        for _, _, lang, _ in found:
            counts[lang] = counts.get(lang, 0) + 1
        report(found)
        summary = " / ".join(f"{k}: {v} 行" for k, v in sorted(counts.items())) or "なし"
        print(f"残っている禁止コメント: 合計 {len(found)} 行（{summary}）")
        return 1 if found else 0
    else:
        print("使い方: check-comments.sh staged | range <base> | files <path>... | --all", file=sys.stderr)
        return 2
    if found:
        report(found)
        print(GUIDE)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
