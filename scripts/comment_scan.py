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
DECL_COMMENT_MAX = 60
GO_DECL = re.compile(r"^(func|type)\s")
GO_DECL_NAME = re.compile(r"^(?:func\s+(?:\([^)]*\)\s*)?|type\s+|\s+)([^\W\d]\w*)")
GO_GROUP_OPEN = re.compile(r"^(type|var|const)\s*\(")
GO_IFACE_METHOD = re.compile(r"^\s+[^\W\d]\w*\s*\(")
GO_GROUP_TYPE = re.compile(r"^\s+[^\W\d]\w*(\[[^\]]*\])?\s*=?\s*\S")
TS_DECL = re.compile(r"^\s*(export\s+)?(default\s+)?(declare\s+)?(abstract\s+)?(async\s+)?"
                     r"(function\b|class\b|interface\b|enum\b|type\s+[\w$]+[^=]*=|"
                     r"(const|let)\s+[\w$]+\s*(:[^=]+)?=\s*(async\s+)?"
                     r"(function\b|(<[^>]*>\s*)?\([^)]*\)\s*(:\s*[^=]+)?=>|[\w$]+\s*=>))")
TS_METHOD = re.compile(r"^\s*((public|private|protected|static|readonly|async|override|get|set)\s+)*"
                       r"(?!(if|for|while|switch|catch|return|function)\b)(?!case\s)[\w$#]+\s*(<[^>]*>)?\s*\([^()]*\)"
                       r"\s*(:\s*[^={]+)?\{\s*$")
TS_TYPE_BLOCK = re.compile(r"^\s*(export\s+)?(default\s+)?(declare\s+)?(abstract\s+)?(class|interface)\b|"
                           r"\btype\s+[\w$]+(<[^>]*>)?\s*=\s*$")
TS_SIGNATURE = re.compile(r"^\s*(readonly\s+)?[\w$]+\??\s*(<[^>]*>)?\s*\([^()]*\)\s*:\s*[^=;{]+;?\s*$")
TSDOC_TAG = re.compile(r"^@((param|typeParam)\s+[\w$.]+\s+-\s+\S|returns\s+\S|throws\s+\S)")
SH_DECL = re.compile(r"^\s*(function\s+[\w-]+|[\w-]+\s*\(\)\s*)")
SH_SECTION = re.compile(r"^#\s(Globals|Arguments|Outputs|Returns):\s*$")
SH_SECTION_BODY = re.compile(r"^#\s{2,}\S")
SH_RULER = re.compile(r"^#{3,}$")
GUIDE = ("このコメントは許可されていません（#242・#292・#301）。宣言コメントは各言語の標準の書式で、"
         "要約と引数・戻り値・エラーだけを書く（仕様は docs/spec.md）。"
         "Go: Go Doc Comments（宣言の直前の //、識別子の名前から書き始め、名前の直後に空白か句読点を置く）。"
         "TS: TSDoc（宣言の直前の /** */、2 行目以降は @param 名前 - 説明・@typeParam 名前 - 説明・@returns・@throws だけ）。"
         "Python: PEP 257 の docstring に書く（# の宣言コメントは不可）。"
         "sh: Google Shell Style Guide（関数の直前の # 行。要約と Globals:・Arguments:・Outputs:・Returns: の節）。"
         f"要約は {DECL_COMMENT_MAX} 文字以内。ほかに許可: `理由:` で始まるコメント、Go のエクスポート識別子・package の doc コメント、"
         "指示子（//go:build・//go:embed・//go:generate・//nolint・eslint-disable・@ts-expect-error・/// <reference>・"
         "# noqa・# type: ignore・# shellcheck）、シバン、privacy-allow:")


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


def ts_block_kind(opener, line_text):
    if opener == "{" and TS_TYPE_BLOCK.search(line_text):
        return "decl:type"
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
        closes_template = lang == "ts" and c == "}" and bool(stack) and stack[-1] == 0
        if line_kinds is not None and c in "\n{}()" and not closes_template:
            seen_line += src.count("\n", seen_i, i)
            seen_i = i
            if c == "\n":
                line_kinds[seen_line + 1] = blocks[-1] if blocks else "top"
            elif c in "{(":
                line_start = src.rfind("\n", 0, i) + 1
                text = src[line_start:i]
                blocks.append(go_block_kind(blocks, c, prev_word, text) if lang == "go" else ts_block_kind(c, text))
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
        if TS_DECL.match(src) or TS_METHOD.match(src):
            return True
        return line_kind(line_kinds, line) == "decl:type" and bool(TS_SIGNATURE.match(src))
    return lang == "sh" and bool(SH_DECL.match(src))


def is_directive(lang, text):
    if lang == "go":
        return bool(GO_DIRECTIVE.match(text))
    if lang == "ts":
        return bool(TS_DIRECTIVE.search(text))
    return bool(HASH_DIRECTIVE[lang].match(text))


def exempt_prev(lang, line, lines):
    text = lines[line - 1].strip()
    return (line == 1 and text.startswith("#!")) or is_directive(lang, text)


def is_block_boundary(lang, line, lines):
    return exempt_prev(lang, line, lines) or bool(REASON.match(lines[line - 1].strip()))


def decl_block(lang, line, lines, comment_lines):
    start = line
    while start - 1 in comment_lines and not is_block_boundary(lang, start - 1, lines):
        start -= 1
    end = line
    while end + 1 in comment_lines and not is_block_boundary(lang, end + 1, lines):
        end += 1
    target = end + 1
    while target in comment_lines and is_directive(lang, lines[target - 1].strip()):
        target += 1
    return target, [lines[k - 1].strip() for k in range(start, end + 1)]


def summary_ok(text):
    return bool(text) and len(text) <= DECL_COMMENT_MAX


def go_block_ok(block, decl_src):
    if not all(t == "//" or t.startswith("// ") for t in block):
        return False
    first = block[0][3:].strip()
    if GO_GROUP_OPEN.match(decl_src):
        return summary_ok(first)
    m = GO_DECL_NAME.match(decl_src)
    if not m or not first.startswith(m.group(1)):
        return False
    rest = first[len(m.group(1)):]
    return not (rest and (rest[0].isalnum() or rest[0] == "_")) and summary_ok(first)


def ts_block_ok(block):
    if not (block[0].startswith("/**") and block[-1].endswith("*/")) or block[0].startswith("/**/"):
        return False
    if any("*/" in t for t in block[:-1]) or any(t.startswith("//") for t in block):
        return False
    contents = []
    for i, t in enumerate(block):
        t = t[3:] if i == 0 else t
        t = t[:-2] if t.endswith("*/") else t
        t = t.strip()
        t = t[1:].strip() if i > 0 and t.startswith("*") else t
        if t:
            contents.append(t)
    if not contents or contents[0].startswith("@") or not summary_ok(contents[0]):
        return False
    return all(TSDOC_TAG.match(t) for t in contents[1:])


def sh_block_ok(block):
    body = [t for t in block if not SH_RULER.match(t)]
    if not body or not body[0].startswith("# ") or SH_SECTION.match(body[0]):
        return False
    if not summary_ok(body[0][2:].strip()):
        return False
    in_section = False
    for t in body[1:]:
        if t == "#":
            continue
        if SH_SECTION.match(t):
            in_section = True
        elif not (in_section and SH_SECTION_BODY.match(t)):
            return False
    return True


def decl_comment_verdict(lang, line, lines, comment_lines, line_kinds):
    if lang == "py" or line not in comment_lines:
        return None
    target, block = decl_block(lang, line, lines, comment_lines)
    if not is_decl_line(lang, target, lines, line_kinds):
        return None
    if lang == "go":
        return go_block_ok(block, lines[target - 1])
    if lang == "ts":
        return ts_block_ok(block)
    return sh_block_ok(block)


def allowed(lang, line, text, lines, comment_lines, line_kinds):
    if "privacy-allow:" in text or REASON.match(text):
        return True
    if lang in ("sh", "py") and line == 1 and text.startswith("#!"):
        return True
    if is_directive(lang, text):
        return True
    verdict = decl_comment_verdict(lang, line, lines, comment_lines, line_kinds)
    if verdict is not None:
        return verdict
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
