package updatecheck

import (
	"context"
	"errors"
	"io"
	"net/http"
	"strings"
	"testing"
	"time"
)

type fakeDoer struct {
	status int
	body   string
	err    error
	got    *http.Request
}

func (f *fakeDoer) Do(r *http.Request) (*http.Response, error) {
	f.got = r
	if f.err != nil {
		return nil, f.err
	}
	return &http.Response{StatusCode: f.status, Body: io.NopCloser(strings.NewReader(f.body))}, nil
}

const page = ReleasePagePrefix + "tag/"

func rel(tag string, pre, draft bool) string {
	b := func(v bool) string {
		if v {
			return "true"
		}
		return "false"
	}
	return `{"tag_name":"` + tag + `","html_url":"` + page + tag + `","prerelease":` + b(pre) + `,"draft":` + b(draft) + `}`
}

func list(items ...string) string { return "[" + strings.Join(items, ",") + "]" }

func TestLatest(t *testing.T) {
	tests := []struct {
		name    string
		current string
		body    string
		want    string
	}{
		{"新しい rc がある", "0.1.0-rc.3", list(rel("v0.1.0-rc.4", true, false), rel("v0.1.0-rc.3", true, false)), "v0.1.0-rc.4"},
		{"rc 番号は数値で比べる", "0.1.0-rc.9", list(rel("v0.1.0-rc.10", true, false)), "v0.1.0-rc.10"},
		{"正式版は rc より新しい", "0.1.0-rc.4", list(rel("v0.1.0", false, false), rel("v0.1.0-rc.5", true, false)), "v0.1.0"},
		{"最新と同じなら無し", "0.1.0-rc.3", list(rel("v0.1.0-rc.3", true, false)), ""},
		{"古いものしか無ければ無し", "0.2.0", list(rel("v0.1.0", false, false)), ""},
		{"下書きは無視", "0.1.0", list(rel("v0.2.0", false, true)), ""},
		{"正式版の利用者には pre-release を案内しない", "0.1.0", list(rel("v0.2.0-rc.1", true, false)), ""},
		{"pre-release の利用者には新しい pre-release を案内する", "0.1.0-rc.1", list(rel("v0.2.0-rc.1", true, false)), "v0.2.0-rc.1"},
		{"解釈できないタグは無視", "0.1.0", list(`{"tag_name":"nightly","html_url":"`+page+`nightly"}`, rel("v0.1.1", false, false)), "v0.1.1"},
		{"リポジトリ外のリンクは無視", "0.1.0", list(`{"tag_name":"v9.0.0","html_url":"https://evil.invalid/x"}`), ""},
		{"複数から最大を選ぶ", "0.1.0", list(rel("v0.1.2", false, false), rel("v0.3.0", false, false), rel("v0.2.5", false, false)), "v0.3.0"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			d := &fakeDoer{status: 200, body: tt.body}
			got, err := Checker{Client: d}.Latest(context.Background(), tt.current)
			if err != nil {
				t.Fatal(err)
			}
			switch {
			case tt.want == "" && got != nil:
				t.Fatalf("案内なしのはずが %+v", got)
			case tt.want != "" && (got == nil || got.Version != tt.want || got.URL != page+tt.want):
				t.Fatalf("got %+v, want %s", got, tt.want)
			}
		})
	}
}

func TestLatestRequestSendsNoUserInfo(t *testing.T) {
	d := &fakeDoer{status: 200, body: "[]"}
	if _, err := (Checker{Client: d}).Latest(context.Background(), "0.1.0"); err != nil {
		t.Fatal(err)
	}
	r := d.got
	if r.Method != http.MethodGet || r.URL.String() != ReleasesEndpoint || r.Body != nil {
		t.Fatalf("リクエストが想定外: %s %s", r.Method, r.URL)
	}
	if ua := r.Header.Get("User-Agent"); ua != userAgent || strings.Contains(ua, "0.1.0") {
		t.Fatalf("User-Agent にバージョン等を含めない: %q", ua)
	}
	for k := range r.Header {
		if k != "User-Agent" && k != "Accept" {
			t.Fatalf("余計なヘッダ: %s", k)
		}
	}
}

func TestLatestErrors(t *testing.T) {
	tests := []struct {
		name    string
		d       *fakeDoer
		current string
	}{
		{"通信失敗", &fakeDoer{err: errors.New("offline")}, "0.1.0"},
		{"200 以外", &fakeDoer{status: 403, body: "rate limited"}, "0.1.0"},
		{"JSON でない", &fakeDoer{status: 200, body: "<html>"}, "0.1.0"},
		{"大きすぎる応答", &fakeDoer{status: 200, body: "[" + strings.Repeat(" ", maxBody) + "]"}, "0.1.0"},
		{"現在のバージョンが解釈できない", &fakeDoer{status: 200, body: "[]"}, "unknown"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if _, err := (Checker{Client: tt.d}).Latest(context.Background(), tt.current); err == nil {
				t.Fatal("エラーになるべき")
			}
		})
	}
}

func TestParseAndCompare(t *testing.T) {
	tests := []struct {
		a, b string
		want int
	}{
		{"1.0.0", "1.0.0", 0},
		{"v1.0.0", "1.0.0", 0},
		{"1.0.0-rc.1", "1.0.0", -1},
		{"1.0.0-rc.2", "1.0.0-rc.10", -1},
		{"1.0.0-alpha", "1.0.0-beta", -1},
		{"1.0.0-rc.1", "1.0.0-rc", 1},
		{"1.0.0-1", "1.0.0-alpha", -1},
		{"2.0.0", "1.9.9", 1},
		{"1.10.0", "1.9.0", 1},
	}
	for _, tt := range tests {
		a, okA := parse(tt.a)
		b, okB := parse(tt.b)
		if !okA || !okB {
			t.Fatalf("parse 失敗: %s %s", tt.a, tt.b)
		}
		if got := compare(a, b); got != tt.want {
			t.Errorf("compare(%s, %s) = %d, want %d", tt.a, tt.b, got, tt.want)
		}
	}
	for _, bad := range []string{"", "1.0", "a.b.c", "1.0.0-", "1.0.0+x", "01.0.0"} {
		if _, ok := parse(bad); ok {
			t.Errorf("parse(%q) は失敗すべき", bad)
		}
	}
}

func TestIsNewer(t *testing.T) {
	tests := []struct {
		a, b string
		want bool
	}{
		{"v0.1.0-rc.4", "0.1.0-rc.3", true},
		{"v0.1.0-rc.3", "0.1.0-rc.3", false},
		{"v0.1.0", "0.2.0", false},
		{"nightly", "0.1.0", false},
		{"v0.2.0", "unknown", false},
	}
	for _, tt := range tests {
		if got := IsNewer(tt.a, tt.b); got != tt.want {
			t.Errorf("IsNewer(%s, %s) = %v", tt.a, tt.b, got)
		}
	}
}

func TestNewRestrictsRedirects(t *testing.T) {
	c, ok := New(time.Second).Client.(*http.Client)
	if !ok || c.Timeout != time.Second || c.CheckRedirect == nil {
		t.Fatal("タイムアウトとリダイレクト制限が必要")
	}
	mk := func(raw string) *http.Request {
		r, err := http.NewRequest(http.MethodGet, raw, nil)
		if err != nil {
			t.Fatal(err)
		}
		return r
	}
	if err := c.CheckRedirect(mk("https://api.github.com/x"), nil); err != nil {
		t.Fatalf("同じホームへのリダイレクトは許可: %v", err)
	}
	for _, raw := range []string{"https://evil.invalid/x", "http://api.github.com/x"} {
		if err := c.CheckRedirect(mk(raw), nil); err == nil {
			t.Errorf("%s へのリダイレクトは拒否すべき", raw)
		}
	}
	via := []*http.Request{mk(ReleasesEndpoint), mk(ReleasesEndpoint), mk(ReleasesEndpoint)}
	if err := c.CheckRedirect(mk("https://api.github.com/x"), via); err == nil {
		t.Error("リダイレクトの回数に上限が必要")
	}
}
