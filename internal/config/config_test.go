package config

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

// Clone は nil と空を区別して保つ（空が JSON で null になるとフロントが落ちる）。
func TestCloneKeepsNilAndEmpty(t *testing.T) {
	d := Default().Clone()
	if d.ExcludedProjects == nil || d.MaskPatterns == nil || d.CorrectionPatterns == nil {
		t.Fatalf("空スライスが nil になった: %+v", d)
	}
	b, err := json.Marshal(d)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(b), "null") {
		t.Fatalf("JSON に null: %s", b)
	}
	n := Config{}.Clone()
	if n.ExcludedProjects != nil || n.MaskPatterns != nil {
		t.Fatalf("nil は nil のまま: %+v", n)
	}
}

func TestLoadDefaultWhenMissing(t *testing.T) {
	c, err := Load(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(c, Default()) {
		t.Fatalf("既定値でない: %+v", c)
	}
}

func TestSaveLoadRoundTrip(t *testing.T) {
	dir := t.TempDir()
	c := Default()
	c.Model = "m"
	c.MaskPatterns = []MaskPattern{{Name: "x", Regex: "a+"}}
	if err := Save(dir, c); err != nil {
		t.Fatal(err)
	}
	got, err := Load(dir)
	if err != nil || !reflect.DeepEqual(got, c) {
		t.Fatalf("got %+v err %v", got, err)
	}
}

func TestLoadBroken(t *testing.T) {
	dir := t.TempDir()
	_ = os.WriteFile(filepath.Join(dir, "config.json"), []byte("{"), 0o600)
	if _, err := Load(dir); err == nil {
		t.Fatal("エラーになるべき")
	}
}

// 自動生成は既定オフで、保存・複製で値が保たれる。
func TestAutoSuggestDefaultOff(t *testing.T) {
	c, err := Load(t.TempDir())
	if err != nil || c.AutoSuggestEnabled || Default().AutoSuggestEnabled {
		t.Fatalf("既定はオフ: %+v %v", c, err)
	}
	dir := t.TempDir()
	c.AutoSuggestEnabled = true
	if err := Save(dir, c); err != nil {
		t.Fatal(err)
	}
	got, err := Load(dir)
	if err != nil || !got.AutoSuggestEnabled || !got.Clone().AutoSuggestEnabled {
		t.Fatalf("%+v %v", got, err)
	}
}

func TestDataDir(t *testing.T) {
	d, err := DataDir("/x")
	if err != nil || d != filepath.Join("/x", "harness-app") {
		t.Fatalf("%q %v", d, err)
	}
}

func TestValidateClaudeRuntime(t *testing.T) {
	tests := []struct {
		name  string
		value string
		ok    bool
	}{
		{"空は従来どおり", "", true},
		{"windows", "windows", true},
		{"wsl", "wsl", true},
		{"大文字は不可", "WSL", false},
		{"前後の空白は不可", " wsl", false},
		{"未知の値", "docker", false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			err := ValidateClaudeRuntime(tt.value)
			if (err == nil) != tt.ok || (err != nil && !errors.Is(err, ErrInvalidClaudeRuntime)) {
				t.Fatalf("ValidateClaudeRuntime(%q)=%v", tt.value, err)
			}
		})
	}
}

func TestLoadNormalizesUnknownClaudeRuntime(t *testing.T) {
	tests := []struct {
		name  string
		value string
		want  string
	}{
		{"wsl は保つ", "wsl", "wsl"},
		{"windows は保つ", "windows", "windows"},
		{"空は保つ", "", ""},
		{"大文字は空にする", "WSL", ""},
		{"未知の値は空にする", "docker", ""},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			dir := t.TempDir()
			b, err := json.Marshal(map[string]any{"formatVersion": FormatVersion, "claudeRuntime": tt.value, "wslDistro": "Ubuntu"})
			if err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(dir, "config.json"), b, 0o600); err != nil {
				t.Fatal(err)
			}
			c, err := Load(dir)
			if err != nil {
				t.Fatal(err)
			}
			if c.ClaudeRuntime != tt.want || c.WSLDistro != "Ubuntu" {
				t.Fatalf("ClaudeRuntime=%q WSLDistro=%q", c.ClaudeRuntime, c.WSLDistro)
			}
		})
	}
}
