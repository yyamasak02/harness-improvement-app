// Package masking は AI に渡す前のテキストから秘密情報を伏せる。
package masking

import (
	"fmt"
	"regexp"
	"strings"
	"unicode"
)

type rule struct {
	kind        string
	re          *regexp.Regexp
	repl        string
	nameGroup   int
	prefixGroup int
}

// Masker はマスキング処理器。
type Masker struct{ rules []rule }

// Extra はユーザー追加パターン。
type Extra struct{ Name, Regex string }

func mask(kind string) string { return "[MASKED:" + kind + "]" }

const (
	secretName  = `(?:password|passwd|secret|token|(?:secret|private|access|api|auth|encryption|signing|client)[-_]?key)`
	quotedValue = `"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|"[^\r\n]*|'[^\r\n]*`
	flagPattern = `(?i)(^|\s)(--?((?:[a-z0-9]+[-_]?)*` + secretName + `)(?:=|\s+))(?:` + quotedValue + `|-?[^\s-]\S*)`
	kvPattern   = `(?i)(([A-Za-z0-9_\-]*` + secretName + `)\s*[:=]\s*)(?:` + quotedValue + `|\S+)`
	jsonPattern = `(?i)("([A-Za-z0-9_\-]*` + secretName + `)"\s*:\s*)(?:"(?:\\.|[^"\\])*"|"[^\r\n]*|-?\d[\d.eE+\-]*)`
)

var quantityWords = map[string]bool{
	"max": true, "min": true, "num": true, "count": true, "limit": true,
	"len": true, "length": true, "size": true, "total": true,
}

func builtin() []rule {
	mk := func(kind, re, repl string) rule {
		return rule{kind: kind, re: regexp.MustCompile(re), repl: repl}
	}
	named := func(re, repl string, nameGroup, prefixGroup int) rule {
		r := mk("secret", re, repl)
		r.nameGroup = nameGroup
		r.prefixGroup = prefixGroup
		return r
	}
	return []rule{
		mk("private-key", `(?s)-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\z)`, mask("private-key")),
		mk("anthropic-key", `sk-ant-[A-Za-z0-9_\-]+`, mask("anthropic-key")),
		mk("aws-key", `AKIA[0-9A-Z]{16}`, mask("aws-key")),
		mk("github-token", `(?:ghp_|github_pat_)[A-Za-z0-9_]{6,}`, mask("github-token")),
		mk("slack-token", `xox[baprs]-[A-Za-z0-9\-]{6,}`, mask("slack-token")),
		mk("bearer", `(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]{6,}`, mask("bearer")),
		mk("email", `[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}`, mask("email")),
		named(jsonPattern, `${1}"`+mask("secret")+`"`, 2, 1),
		named(flagPattern, "${1}${2}"+mask("secret"), 3, 2),
		named(kvPattern, "${1}"+mask("secret"), 2, 1),
	}
}

func startsWord(rs []rune, i int) bool {
	if i == 0 || !unicode.IsUpper(rs[i]) {
		return false
	}
	prev := rs[i-1]
	if unicode.IsLower(prev) || unicode.IsDigit(prev) {
		return true
	}
	return unicode.IsUpper(prev) && i+1 < len(rs) && unicode.IsLower(rs[i+1])
}

func nameWords(name string) []string {
	var words []string
	var cur []rune
	flush := func() {
		if len(cur) > 0 {
			words = append(words, strings.ToLower(string(cur)))
			cur = cur[:0]
		}
	}
	rs := []rune(name)
	for i, c := range rs {
		if !unicode.IsLetter(c) && !unicode.IsDigit(c) {
			flush()
			continue
		}
		if startsWord(rs, i) {
			flush()
		}
		cur = append(cur, c)
	}
	flush()
	return words
}

func isQuantityName(name string) bool {
	for _, w := range nameWords(name) {
		if quantityWords[w] {
			return true
		}
	}
	return false
}

func (r rule) apply(s string) string {
	if r.nameGroup == 0 {
		return r.re.ReplaceAllString(s, r.repl)
	}
	var b strings.Builder
	var buf []byte
	pos := 0
	for pos < len(s) {
		rest := s[pos:]
		m := r.re.FindStringSubmatchIndex(rest)
		if m == nil {
			break
		}
		if isQuantityName(rest[m[2*r.nameGroup]:m[2*r.nameGroup+1]]) {
			end := m[2*r.prefixGroup+1]
			b.WriteString(rest[:end])
			pos += end
			continue
		}
		b.WriteString(rest[:m[0]])
		buf = r.re.ExpandString(buf[:0], r.repl, rest, m)
		b.Write(buf)
		pos += m[1]
	}
	b.WriteString(s[pos:])
	return b.String()
}

// New は組み込みパターン＋ユーザー追加パターンの Masker を作る。不正な正規表現はエラー。
func New(extra []Extra) (*Masker, error) {
	m := &Masker{rules: builtin()}
	for _, e := range extra {
		re, err := regexp.Compile(e.Regex)
		if err != nil {
			return nil, fmt.Errorf("マスキングパターン %q: %w", e.Name, err)
		}
		name := e.Name
		if name == "" {
			name = "custom"
		}
		m.rules = append(m.rules, rule{kind: name, re: re, repl: mask(name)})
	}
	return m, nil
}

// Mask は秘密情報を [MASKED:<種別>] に置換する。
func (m *Masker) Mask(s string) string {
	for _, r := range m.rules {
		s = r.apply(s)
	}
	return s
}
