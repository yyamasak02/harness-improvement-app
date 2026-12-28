package digest

import (
	"testing"

	"harness-app/internal/masking"
)

func TestMaskingMaskerSatisfiesMasker(t *testing.T) {
	mk, err := masking.New(nil)
	if err != nil {
		t.Fatal(err)
	}
	var m Masker = mk
	tests := []struct {
		name string
		in   string
		want string
	}{
		{name: "秘密を含まない文字列はそのまま返す", in: "plain", want: "plain"},
		{name: "メールアドレスを伏せる", in: "連絡先 demo@example.com", want: "連絡先 [MASKED:email]"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := m.Mask(tt.in); got != tt.want {
				t.Fatalf("Mask(%q) = %q, want %q", tt.in, got, tt.want)
			}
		})
	}
}
