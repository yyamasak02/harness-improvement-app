// Package updatecheck は公開の GitHub Releases 情報から、新しいバージョンがあるかを調べる。
// アプリで唯一の HTTP 通信の出入口。送るのは固定の URL への GET だけで、利用者の情報（バージョンを含む）は送らない。
package updatecheck

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"strings"
	"time"
)

// ReleasesEndpoint は問い合わせ先（公開 API。認証なし）。
const ReleasesEndpoint = "https://api.github.com/repos/yyamasak02/harness-improvement-app/releases?per_page=30"

// ReleasePagePrefix は案内してよいリンクの接頭辞（このリポジトリの Release ページだけ）。
const ReleasePagePrefix = "https://github.com/yyamasak02/harness-improvement-app/releases/"

const (
	userAgent = "harness-app"
	apiHost   = "api.github.com"
	maxBody   = 1 << 20
)

// Doer は HTTP クライアント（テストでは差し替える）。
type Doer interface {
	Do(*http.Request) (*http.Response, error)
}

// Release は案内する新しいバージョン。
type Release struct {
	Version string `json:"version"`
	URL     string `json:"url"`
}

// Checker は新しいバージョンを調べる。タイムアウトは Client か ctx で与える。
type Checker struct {
	Client Doer
}

type ghRelease struct {
	TagName    string `json:"tag_name"`
	HTMLURL    string `json:"html_url"`
	Draft      bool   `json:"draft"`
	Prerelease bool   `json:"prerelease"`
}

// Latest は current より新しい最大のバージョンを返す（無ければ nil）。
// current が正式版なら pre-release は案内しない。下書き・解釈できないタグ・リポジトリ外のリンクは無視する。
func (c Checker) Latest(ctx context.Context, current string) (*Release, error) {
	cur, ok := parse(current)
	if !ok {
		return nil, fmt.Errorf("現在のバージョンを解釈できません: %q", current)
	}
	items, err := c.fetch(ctx)
	if err != nil {
		return nil, err
	}
	var best *Release
	var bestV version
	for _, it := range items {
		v, ok := parse(it.TagName)
		if !ok || it.Draft || !strings.HasPrefix(it.HTMLURL, ReleasePagePrefix) {
			continue
		}
		if (it.Prerelease || len(v.pre) > 0) && len(cur.pre) == 0 {
			continue
		}
		if compare(v, cur) <= 0 || (best != nil && compare(v, bestV) <= 0) {
			continue
		}
		best, bestV = &Release{Version: it.TagName, URL: it.HTMLURL}, v
	}
	return best, nil
}

func (c Checker) fetch(ctx context.Context) ([]ghRelease, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, ReleasesEndpoint, nil)
	if err != nil {
		return nil, fmt.Errorf("更新の確認のリクエスト作成: %w", err)
	}
	req.Header = http.Header{"User-Agent": {userAgent}, "Accept": {"application/vnd.github+json"}}
	res, err := c.Client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("更新の確認の通信: %w", err)
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("更新の確認の応答が異常です（HTTP %d）", res.StatusCode)
	}
	b, err := io.ReadAll(io.LimitReader(res.Body, maxBody+1))
	if err != nil {
		return nil, fmt.Errorf("更新の確認の応答の読み込み: %w", err)
	}
	if len(b) > maxBody {
		return nil, errors.New("更新の確認の応答が大きすぎます")
	}
	var items []ghRelease
	if err := json.Unmarshal(b, &items); err != nil {
		return nil, fmt.Errorf("更新の確認の応答の解析: %w", err)
	}
	return items, nil
}

type version struct {
	core [3]int
	pre  []string
}

func parse(s string) (version, bool) {
	s = strings.TrimPrefix(s, "v")
	core, pre, hasPre := strings.Cut(s, "-")
	parts := strings.Split(core, ".")
	if len(parts) != 3 || (hasPre && pre == "") {
		return version{}, false
	}
	var v version
	for i, p := range parts {
		n, ok := number(p)
		if !ok {
			return version{}, false
		}
		v.core[i] = n
	}
	if hasPre {
		v.pre = strings.Split(pre, ".")
		for _, id := range v.pre {
			if id == "" || strings.Trim(id, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-") != "" {
				return version{}, false
			}
		}
	}
	return v, true
}

func number(s string) (int, bool) {
	if s == "" || (len(s) > 1 && s[0] == '0') {
		return 0, false
	}
	n, err := strconv.Atoi(s)
	return n, err == nil && n >= 0
}

func compare(a, b version) int {
	for i := range a.core {
		if a.core[i] != b.core[i] {
			return sign(a.core[i] - b.core[i])
		}
	}
	switch {
	case len(a.pre) == 0 && len(b.pre) == 0:
		return 0
	case len(a.pre) == 0:
		return 1
	case len(b.pre) == 0:
		return -1
	}
	for i := 0; i < len(a.pre) && i < len(b.pre); i++ {
		if c := compareID(a.pre[i], b.pre[i]); c != 0 {
			return c
		}
	}
	return sign(len(a.pre) - len(b.pre))
}

func compareID(a, b string) int {
	na, okA := number(a)
	nb, okB := number(b)
	switch {
	case okA && okB:
		return sign(na - nb)
	case okA:
		return -1
	case okB:
		return 1
	}
	return strings.Compare(a, b)
}

func sign(n int) int {
	switch {
	case n > 0:
		return 1
	case n < 0:
		return -1
	}
	return 0
}

// IsNewer は candidate が current より新しいバージョンか（どちらかが解釈できなければ false）。
func IsNewer(candidate, current string) bool {
	a, okA := parse(candidate)
	b, okB := parse(current)
	return okA && okB && compare(a, b) > 0
}

// New は既定の Checker（タイムアウト付き。リダイレクトは api.github.com 内だけ追う）を作る。
func New(timeout time.Duration) Checker {
	return Checker{Client: &http.Client{Timeout: timeout, CheckRedirect: sameHostOnly}}
}

func sameHostOnly(req *http.Request, via []*http.Request) error {
	if len(via) >= 3 || req.URL.Scheme != "https" || req.URL.Host != apiHost {
		return errors.New("更新の確認で想定外のリダイレクトです")
	}
	return nil
}
