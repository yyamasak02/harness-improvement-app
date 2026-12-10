package config

import (
	"os"
	"path/filepath"
	"testing"
)

func TestNormalizeLanguage(t *testing.T) {
	cases := []struct{ in, want string }{
		{"", ""},
		{"ja", "ja"},
		{"en", "en"},
		{"fr", ""},
		{"JA", ""},
	}
	for _, c := range cases {
		if got := NormalizeLanguage(c.in); got != c.want {
			t.Errorf("NormalizeLanguage(%q) = %q, want %q", c.in, got, c.want)
		}
	}
}

func TestLanguageRoundTrip(t *testing.T) {
	cases := []struct {
		name, saved, want string
	}{
		{"既定は空（OS の言語）", "", ""},
		{"英語を保存できる", "en", "en"},
		{"日本語を保存できる", "ja", "ja"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			dir := t.TempDir()
			cfg := Default()
			cfg.Language = c.saved
			if err := Save(dir, cfg); err != nil {
				t.Fatal(err)
			}
			got, err := Load(dir)
			if err != nil || got.Language != c.want || got.Clone().Language != c.want {
				t.Fatalf("%+v %v", got, err)
			}
		})
	}
}

func TestLoadUnknownLanguageFallsBackToSystem(t *testing.T) {
	dir := t.TempDir()
	if err := os.WriteFile(filepath.Join(dir, "config.json"), []byte(`{"formatVersion":1,"language":"xx"}`), 0o600); err != nil {
		t.Fatal(err)
	}
	got, err := Load(dir)
	if err != nil || got.Language != "" {
		t.Fatalf("未知の言語は空にする: %+v %v", got, err)
	}
}
