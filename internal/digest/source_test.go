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
	if got := m.Mask("plain"); got != "plain" {
		t.Fatalf("Mask(plain) = %q", got)
	}
}
