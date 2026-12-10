package service

import "testing"

func TestSaveSettingsLanguage(t *testing.T) {
	cases := []struct{ in, want string }{
		{"en", "en"},
		{"ja", "ja"},
		{"", ""},
		{"zz", ""},
	}
	for _, c := range cases {
		f := newFixture(t)
		cfg := f.svc.Settings()
		cfg.Language = c.in
		if err := f.svc.SaveSettings(cfg); err != nil {
			t.Fatal(err)
		}
		if got := f.svc.Settings().Language; got != c.want {
			t.Errorf("SaveSettings(language=%q) -> %q, want %q", c.in, got, c.want)
		}
	}
}
