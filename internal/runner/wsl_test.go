package runner

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
	"unicode/utf16"

	"harness-app/internal/testutil"
)

func TestToWSLPath(t *testing.T) {
	t.Parallel()
	tests := []struct {
		name, in, want string
		wantErr        bool
	}{
		{"ドライブ文字", `C:\work\job`, "/mnt/c/work/job", false},
		{"小文字のドライブ", `d:\x`, "/mnt/d/x", false},
		{"空白を含む", `C:\Program Files\app data\job`, "/mnt/c/Program Files/app data/job", false},
		{"スラッシュ区切り", "E:/a/b", "/mnt/e/a/b", false},
		{"末尾の区切り", `C:\a\`, "/mnt/c/a", false},
		{"ドライブ直下", `C:\`, "/mnt/c", false},
		{"UNC は拒否", `\\server\share\x`, "", true},
		{"スラッシュ UNC は拒否", "//server/share", "", true},
		{"相対パスは拒否", `work\job`, "", true},
		{"ドライブ無しは拒否", `\work\job`, "", true},
		{"ドライブ相対は拒否", `C:work`, "", true},
		{".. は拒否", `C:\a\..\b`, "", true},
		{"空は拒否", "", "", true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Parallel()
			got, err := ToWSLPath(tt.in)
			if tt.wantErr {
				if !errors.Is(err, ErrWSLPath) {
					t.Fatalf("エラーのはずが %q, %v", got, err)
				}
				return
			}
			if err != nil || got != tt.want {
				t.Fatalf("got %q, %v want %q", got, err, tt.want)
			}
		})
	}
}

func TestWSLCommand(t *testing.T) {
	t.Parallel()
	got := WSLCommand("Ubuntu", "/mnt/c/a b", buildArgs("p", "m1"))
	want := []string{"-d", "Ubuntu", "--cd", "/mnt/c/a b", "--exec", "claude", "-p", "p", "--allowedTools", "Read,Write", "--output-format", "json", "--model", "m1"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %q want %q", got, want)
	}
}

func utf16le(s string) []byte {
	b := []byte{0xFF, 0xFE}
	for _, u := range utf16.Encode([]rune(s)) {
		b = append(b, byte(u), byte(u>>8))
	}
	return b
}

func TestDetectWSL(t *testing.T) {
	t.Parallel()
	header := "  NAME      STATE           VERSION\r\n"
	tests := []struct {
		name    string
		goos    string
		out     []byte
		err     error
		want    []string
		support bool
		reason  string
	}{
		{"Windows 以外", "linux", nil, nil, nil, false, "Windows 版でのみ"},
		{"wsl.exe 無し", "windows", nil, errors.New("not found"), nil, false, "wsl.exe が見つからない"},
		{"ディストロ無し", "windows", utf16le(header), nil, nil, false, "ディストロがありません"},
		{"WSL 1 のみ", "windows", utf16le(header + "* Debian    Running         1\r\n"), nil, nil, false, "WSL 1 のみ"},
		{"1 つの WSL 2", "windows", utf16le(header + "* Ubuntu    Running         2\r\n"), nil, []string{"Ubuntu"}, true, ""},
		{"複数（WSL 1 と docker-desktop を除く）", "windows", utf16le(header + "* Ubuntu-22.04 Running 2\r\n  Debian Stopped 1\r\n  Alpine Stopped 2\r\n  docker-desktop Running 2\r\n"), nil, []string{"Ubuntu-22.04", "Alpine"}, true, ""},
		{"UTF-8 でも読める", "windows", []byte("NAME STATE VERSION\n* Ubuntu Running 2\n"), nil, []string{"Ubuntu"}, true, ""},
		{"名前に空白を含むディストロ", "windows", utf16le(header + "* My Distro   Running 2\r\n  Old Box Stopped 1\r\n"), nil, []string{"My Distro"}, true, ""},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			t.Parallel()
			got := DetectWSL(tt.goos, func(name string, args ...string) ([]byte, error) {
				if name != "wsl.exe" || !reflect.DeepEqual(args, []string{"-l", "-v"}) {
					t.Errorf("想定外の呼び出し: %s %q", name, args)
				}
				return tt.out, tt.err
			})
			if got.Windows != (tt.goos == "windows") || got.Supported != tt.support || !strings.Contains(got.Reason, tt.reason) {
				t.Fatalf("%+v", got)
			}
			if tt.want != nil && !reflect.DeepEqual(got.Distros, tt.want) {
				t.Fatalf("distros %q want %q", got.Distros, tt.want)
			}
			if got.Distros == nil {
				t.Fatal("Distros は nil にしない")
			}
		})
	}
}

func TestRunViaWSL(t *testing.T) {
	t.Parallel()
	argsFile := filepath.Join(t.TempDir(), "args")
	r := &Runner{ClaudePath: fake(t), WorkDir: t.TempDir(), Model: "m1", Timeout: 5 * time.Second, WSLDistro: "Ubuntu",
		Env:       []string{"FAKE_CLAUDE_ARGS_FILE=" + argsFile},
		ToWSLPath: func(p string) (string, error) { return "/mnt/c/job/" + filepath.Base(p), nil }}
	res, err := r.Run(context.Background(), Input{Digest: "d", TargetKind: "global"})
	if err != nil {
		t.Fatal(err)
	}
	b, _ := os.ReadFile(argsFile)
	joined := strings.ReplaceAll(strings.ReplaceAll(string(b), "\r\n", " "), "\n", " ")
	want := "arg=-d arg=Ubuntu arg=--cd arg=/mnt/c/job/" + res.JobID + " arg=--exec arg=claude arg=-p"
	if !strings.Contains(joined, want) || !strings.Contains(joined, "arg=--allowedTools arg=Read,Write") {
		t.Fatalf("引数: %q", joined)
	}
}

func TestRunViaWSLRejectsUnconvertiblePath(t *testing.T) {
	t.Parallel()
	for _, bad := range []string{`\\server\share\job`, `job\relative`, `\no\drive`} {
		r := &Runner{ClaudePath: fake(t), WorkDir: t.TempDir(), Timeout: 5 * time.Second, WSLDistro: "Ubuntu",
			ToWSLPath: func(string) (string, error) { return ToWSLPath(bad) }}
		_, err := r.Run(context.Background(), Input{Digest: "d", TargetKind: "global"})
		if !errors.Is(err, ErrWSLPath) {
			t.Fatalf("%q: got %v", bad, err)
		}
	}
}

func TestWSLCommandKeepsArgsAsArgv(t *testing.T) {
	t.Parallel()
	got := WSLCommand("Ubuntu", "/mnt/c/x", buildArgs("p", "m1"))
	if got[4] != "--exec" || got[5] != "claude" {
		t.Fatalf("--exec で claude を直接起動する: %q", got)
	}
	n := 0
	for i, a := range got {
		if a == "--allowedTools" {
			n++
			if got[i+1] != "Read,Write" {
				t.Fatalf("許可ツール: %q", got[i+1])
			}
		}
	}
	if n != 1 {
		t.Fatalf("--allowedTools は 1 つだけ: %q", got)
	}
}

func TestValidateModel(t *testing.T) {
	t.Parallel()
	tests := []struct {
		model string
		ok    bool
	}{
		{"", true},
		{"sonnet", true},
		{"claude-sonnet-4-5", true},
		{"opus[1m]", true},
		{"us.anthropic.claude:v1", true},
		{"x --allowedTools Bash", false},
		{"$(id)", false},
		{"a;b", false},
		{"a`b`", false},
		{"a|b", false},
		{"a\nb", false},
		{"モデル", false},
	}
	for _, tt := range tests {
		t.Run(tt.model, func(t *testing.T) {
			t.Parallel()
			err := ValidateModel(tt.model)
			if (err == nil) != tt.ok || (err != nil && !errors.Is(err, ErrInvalidModel)) {
				t.Fatalf("%q: %v", tt.model, err)
			}
		})
	}
}

func TestRunRejectsInvalidModel(t *testing.T) {
	t.Parallel()
	for _, distro := range []string{"", "Ubuntu"} {
		r := &Runner{ClaudePath: fake(t), WorkDir: t.TempDir(), Model: "x --allowedTools Bash", Timeout: 5 * time.Second, WSLDistro: distro,
			ToWSLPath: func(p string) (string, error) { return "/mnt/c/j", nil }}
		if _, err := r.Run(context.Background(), Input{Digest: "d", TargetKind: "global"}); !errors.Is(err, ErrInvalidModel) {
			t.Fatalf("distro=%q: %v", distro, err)
		}
	}
}

func TestExecWithTimeout(t *testing.T) {
	fake := testutil.FakeClaude(t)
	t.Setenv("FAKE_CLAUDE_MODE", "timeout")
	t.Setenv("FAKE_CLAUDE_SLEEP", "30")
	start := time.Now()
	_, err := ExecWithTimeout(200*time.Millisecond)(fake, "-p", "x")
	if err == nil {
		t.Fatal("期限を過ぎたコマンドはエラーにする")
	}
	if time.Since(start) > 10*time.Second {
		t.Fatalf("期限で打ち切られていない: %v", time.Since(start))
	}

	t.Setenv("FAKE_CLAUDE_MODE", "nooutput")
	out, err := ExecWithTimeout(10*time.Second)(fake, "-p", "x")
	if err != nil || !strings.Contains(string(out), "no output") {
		t.Fatalf("期限内のコマンドは出力を返す: %q %v", out, err)
	}
}
