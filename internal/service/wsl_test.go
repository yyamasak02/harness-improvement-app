package service

import (
	"errors"
	"path/filepath"
	"strings"
	"testing"

	"harness-app/internal/config"
	"harness-app/internal/testutil"
)

func wslList(rows string) func(string, ...string) ([]byte, error) {
	return func(string, ...string) ([]byte, error) {
		return []byte("NAME STATE VERSION\n" + rows), nil
	}
}

func newWSLService(t *testing.T, goos string, exec func(string, ...string) ([]byte, error)) *Service {
	t.Helper()
	root := t.TempDir()
	svc, err := New(Env{Home: root, ClaudeDir: filepath.Join(root, "claude"), DataDir: filepath.Join(root, "data"),
		GOOS: goos, Exec: exec, WSLExe: testutil.FakeClaude(t),
		ToWSLPath:   func(p string) (string, error) { return "/mnt/c/" + filepath.Base(p), nil },
		ShellLookup: func() string { return "" }})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { svc.Close() })
	return svc
}

func TestWSLStatusAndCheckClaude(t *testing.T) {
	tests := []struct {
		name      string
		goos      string
		exec      func(string, ...string) ([]byte, error)
		distro    string
		supported bool
		found     bool
		errPart   string
	}{
		{"WSL 無し", "windows", func(string, ...string) ([]byte, error) { return nil, errors.New("x") }, "Ubuntu", false, false, "wsl.exe"},
		{"WSL 1 のみ", "windows", wslList("* Debian Running 1\n"), "Debian", false, false, "WSL 1 のみ"},
		{"複数ディストロで選択済み", "windows", wslList("* Ubuntu Running 2\n  Alpine Stopped 2\n"), "Alpine", true, true, ""},
		{"選択したディストロが無い", "windows", wslList("* Ubuntu Running 2\n  Alpine Stopped 2\n"), "Gone", true, false, "見つかりません"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			svc := newWSLService(t, tt.goos, tt.exec)
			c := svc.Settings()
			c.ClaudeRuntime, c.WSLDistro = "wsl", tt.distro
			if err := svc.SaveSettings(c); err != nil {
				t.Fatal(err)
			}
			if got := svc.WSLStatus().Supported; got != tt.supported {
				t.Fatalf("Supported=%v", got)
			}
			st := svc.CheckClaude()
			if st.Found != tt.found || !strings.Contains(st.Error, tt.errPart) {
				t.Fatalf("%+v", st)
			}
		})
	}
}

func TestNewRunnerWSL(t *testing.T) {
	svc := newWSLService(t, "windows", wslList("* Ubuntu Running 2\n"))
	c := svc.Settings()
	c.ClaudeRuntime, c.WSLDistro = "wsl", "Ubuntu"
	if err := svc.SaveSettings(c); err != nil {
		t.Fatal(err)
	}
	r, err := svc.newRunner()
	if err != nil || r.WSLDistro != "Ubuntu" || r.ClaudePath != svc.env.WSLExe || r.ClaudePath == "" {
		t.Fatalf("%+v %v", r, err)
	}

	c.WSLDistro = "Gone"
	if err := svc.SaveSettings(c); err != nil {
		t.Fatal(err)
	}
	if _, err := svc.newRunner(); err == nil {
		t.Fatal("存在しないディストロはエラー")
	}
}

func TestNewRunnerWindowsIgnoresWSLWhenNotSelected(t *testing.T) {
	svc := newWSLService(t, "windows", wslList("* Ubuntu Running 2\n"))
	c := svc.Settings()
	c.ClaudeRuntime, c.ClaudePath = "windows", testutil.FakeClaude(t)
	if err := svc.SaveSettings(c); err != nil {
		t.Fatal(err)
	}
	r, err := svc.newRunner()
	if err != nil || r.WSLDistro != "" {
		t.Fatalf("%+v %v", r, err)
	}
}

func TestNonWindowsIgnoresWSLRuntime(t *testing.T) {
	for _, goos := range []string{"linux", "darwin"} {
		t.Run(goos, func(t *testing.T) {
			svc := newWSLService(t, goos, wslList("* Ubuntu Running 2\n"))
			fake := testutil.FakeClaude(t)
			c := svc.Settings()
			c.ClaudeRuntime, c.WSLDistro, c.ClaudePath = "wsl", "Ubuntu", fake
			if err := svc.SaveSettings(c); err != nil {
				t.Fatal(err)
			}
			if svc.WSLStatus().Supported {
				t.Fatal("Windows 以外では WSL を選べない")
			}
			if st := svc.CheckClaude(); !st.Found || st.Path != fake {
				t.Fatalf("通常の claude を使う: %+v", st)
			}
			r, err := svc.newRunner()
			if err != nil || r.WSLDistro != "" || r.ClaudePath != fake {
				t.Fatalf("%+v %v", r, err)
			}
		})
	}
}

func TestSaveSettingsRejectsUnknownClaudeRuntime(t *testing.T) {
	tests := []struct {
		name  string
		value string
	}{
		{"未知の値", "docker"},
		{"大文字", "WSL"},
		{"前後の空白", " wsl"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			svc := newWSLService(t, "windows", wslList("* Ubuntu Running 2\n"))
			c := svc.Settings()
			c.ClaudeRuntime = "wsl"
			if err := svc.SaveSettings(c); err != nil {
				t.Fatal(err)
			}
			c.ClaudeRuntime = tt.value
			if err := svc.SaveSettings(c); !errors.Is(err, config.ErrInvalidClaudeRuntime) {
				t.Fatalf("未知の値は保存しない: %v", err)
			}
			if got := svc.Settings().ClaudeRuntime; got != "wsl" {
				t.Fatalf("拒否した値がメモリ上の設定に残った: %q", got)
			}
			saved, err := config.Load(svc.env.DataDir)
			if err != nil {
				t.Fatal(err)
			}
			if saved.ClaudeRuntime != "wsl" {
				t.Fatalf("拒否した値が設定ファイルに書かれた: %q", saved.ClaudeRuntime)
			}
		})
	}
}
