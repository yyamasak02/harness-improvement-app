package service

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"

	"harness-app/internal/updatecheck"
)

type fakeUpdates struct {
	calls   int
	latest  *Release
	err     error
	current string
}

func (f *fakeUpdates) Latest(_ context.Context, current string) (*Release, error) {
	f.calls++
	f.current = current
	return f.latest, f.err
}

type updateFixture struct {
	svc *Service
	fu  *fakeUpdates
	now *time.Time
	dir string
}

func newUpdateFixture(t *testing.T, version string) *updateFixture {
	t.Helper()
	root := t.TempDir()
	now := time.Date(2026, 12, 9, 0, 0, 0, 0, time.UTC)
	f := &updateFixture{fu: &fakeUpdates{}, now: &now, dir: filepath.Join(root, "data")}
	svc, err := New(Env{ClaudeDir: filepath.Join(root, "claude"), DataDir: f.dir, AppVersion: version, Updates: f.fu,
		Now: func() time.Time { return *f.now }})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { svc.Close() })
	f.svc = svc
	return f
}

func (f *updateFixture) enable(t *testing.T) {
	t.Helper()
	c := f.svc.Settings()
	c.UpdateCheckEnabled = true
	if err := f.svc.SaveSettings(c); err != nil {
		t.Fatal(err)
	}
}

func TestUpdateCheckDefaultOffDoesNotConnect(t *testing.T) {
	f := newUpdateFixture(t, "0.1.0-rc.3")
	if f.svc.Settings().UpdateCheckEnabled {
		t.Fatal("既定はオフ")
	}
	ok, err := f.svc.AutoCheckForUpdate(context.Background())
	if ok || err != nil || f.fu.calls != 0 {
		t.Fatalf("オフなら通信しない: ok=%v err=%v calls=%d", ok, err, f.fu.calls)
	}
	if st := f.svc.UpdateStatus(); st.Enabled || st.Latest != nil || st.LastCheckedAt != "" || st.Current != "0.1.0-rc.3" {
		t.Fatalf("%+v", st)
	}
}

func TestAutoCheckForUpdateOncePerDay(t *testing.T) {
	f := newUpdateFixture(t, "0.1.0-rc.3")
	f.enable(t)
	f.fu.latest = &Release{Version: "v0.1.0-rc.4", URL: "https://example.invalid/rc4"}
	ok, err := f.svc.AutoCheckForUpdate(context.Background())
	if !ok || err != nil || f.fu.calls != 1 || f.fu.current != "0.1.0-rc.3" {
		t.Fatalf("ok=%v err=%v calls=%d current=%s", ok, err, f.fu.calls, f.fu.current)
	}
	*f.now = f.now.Add(23 * time.Hour)
	if ok, _ := f.svc.AutoCheckForUpdate(context.Background()); ok || f.fu.calls != 1 {
		t.Fatalf("24 時間以内は再確認しない: calls=%d", f.fu.calls)
	}
	if st := f.svc.UpdateStatus(); st.Latest == nil || st.Latest.Version != "v0.1.0-rc.4" || st.LastCheckedAt != "2026-12-09T00:00:00Z" {
		t.Fatalf("前回の結果を案内し続ける: %+v", st)
	}
	*f.now = f.now.Add(time.Hour)
	if _, err := f.svc.AutoCheckForUpdate(context.Background()); err != nil || f.fu.calls != 2 {
		t.Fatalf("24 時間たてば再確認: calls=%d err=%v", f.fu.calls, err)
	}
}

func TestAutoCheckForUpdateFailureIsRecordedAndNotRetried(t *testing.T) {
	f := newUpdateFixture(t, "0.1.0")
	f.enable(t)
	f.fu.latest = &Release{Version: "v0.2.0", URL: "u"}
	if _, err := f.svc.CheckForUpdate(context.Background()); err != nil {
		t.Fatal(err)
	}
	*f.now = f.now.Add(25 * time.Hour)
	f.fu.latest, f.fu.err = nil, errors.New("offline")
	if ok, err := f.svc.AutoCheckForUpdate(context.Background()); ok || err == nil {
		t.Fatalf("失敗はエラーで返す: ok=%v err=%v", ok, err)
	}
	st := f.svc.UpdateStatus()
	if st.LastError != "offline" || st.Latest == nil || st.Latest.Version != "v0.2.0" {
		t.Fatalf("失敗しても前回の案内は残し、エラーを記録する: %+v", st)
	}
	*f.now = f.now.Add(time.Hour)
	if _, err := f.svc.AutoCheckForUpdate(context.Background()); err != nil || f.fu.calls != 2 {
		t.Fatalf("失敗後も 24 時間は再試行しない: calls=%d", f.fu.calls)
	}
}

func TestCheckForUpdateManualIgnoresSettingAndInterval(t *testing.T) {
	f := newUpdateFixture(t, "0.1.0")
	for i := 1; i <= 2; i++ {
		st, err := f.svc.CheckForUpdate(context.Background())
		if err != nil || f.fu.calls != i || st.Latest != nil || st.LastError != "" {
			t.Fatalf("押すたびに確認する: %d %+v %v", i, st, err)
		}
	}
}

func TestUpdateStatusHidesReleaseNotNewerThanCurrent(t *testing.T) {
	f := newUpdateFixture(t, "0.1.0")
	f.fu.latest = &Release{Version: "v0.2.0", URL: "u"}
	if _, err := f.svc.CheckForUpdate(context.Background()); err != nil {
		t.Fatal(err)
	}
	updated, err := New(Env{ClaudeDir: filepath.Join(filepath.Dir(f.dir), "claude"), DataDir: f.dir, AppVersion: "0.2.0", Updates: f.fu})
	if err != nil {
		t.Fatal(err)
	}
	defer updated.Close()
	if st := updated.UpdateStatus(); st.Latest != nil {
		t.Fatalf("更新後は案内しない: %+v", st)
	}
}

func TestUpdateStatusBrokenStateFile(t *testing.T) {
	f := newUpdateFixture(t, "0.1.0")
	if err := os.WriteFile(filepath.Join(f.dir, "update-check.json"), []byte("{"), 0o600); err != nil {
		t.Fatal(err)
	}
	if st := f.svc.UpdateStatus(); st.Latest != nil || st.LastCheckedAt != "" {
		t.Fatalf("壊れた状態は未確認扱い: %+v", st)
	}
	f.enable(t)
	if _, err := f.svc.AutoCheckForUpdate(context.Background()); err != nil || f.fu.calls != 1 {
		t.Fatalf("壊れた状態なら確認する: %v %d", err, f.fu.calls)
	}
}

func TestDefaultUpdateCheckerIsUsedWhenNotInjected(t *testing.T) {
	svc := &Service{}
	if svc.updateChecker() == nil {
		t.Fatal("既定の Checker が必要")
	}
}

func TestUpdatePageURL(t *testing.T) {
	tests := []struct {
		name   string
		latest *Release
		ok     bool
	}{
		{"案内なし", nil, false},
		{"リポジトリの Release ページ", &Release{Version: "v0.2.0", URL: updatecheck.ReleasePagePrefix + "tag/v0.2.0"}, true},
		{"リポジトリ外", &Release{Version: "v0.2.0", URL: "https://evil.invalid/x"}, false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			f := newUpdateFixture(t, "0.1.0")
			f.fu.latest = tt.latest
			if _, err := f.svc.CheckForUpdate(context.Background()); err != nil {
				t.Fatal(err)
			}
			u, err := f.svc.UpdatePageURL()
			if (err == nil) != tt.ok || (tt.ok && u != tt.latest.URL) {
				t.Fatalf("u=%q err=%v", u, err)
			}
		})
	}
}
