package service

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"harness-app/internal/fsutil"
	"harness-app/internal/updatecheck"
)

const (
	updateCheckInterval = 24 * time.Hour
	updateCheckTimeout  = 10 * time.Second
)

// UpdateChecker は新しいバージョンを調べる（updatecheck.Checker。テストでは差し替える）。
type UpdateChecker interface {
	Latest(ctx context.Context, current string) (*updatecheck.Release, error)
}

// Release は案内する新しいバージョン（updatecheck.Release の別名）。
type Release = updatecheck.Release

type updateState struct {
	LastCheckedAt time.Time `json:"lastCheckedAt"`
	LastError     string    `json:"lastError"`
	Latest        *Release  `json:"latest"`
}

// UpdateStatus は設定画面・案内に出す更新の確認の状態。
type UpdateStatus struct {
	Enabled       bool     `json:"enabled"`
	Current       string   `json:"current"`
	LastCheckedAt string   `json:"lastCheckedAt"`
	LastError     string   `json:"lastError"`
	Latest        *Release `json:"latest"`
}

func (s *Service) updatePath() string { return filepath.Join(s.env.DataDir, "update-check.json") }

func (s *Service) loadUpdate() updateState {
	var st updateState
	b, err := os.ReadFile(s.updatePath())
	if err != nil || json.Unmarshal(b, &st) != nil {
		return updateState{}
	}
	return st
}

func (s *Service) saveUpdate(st updateState) error {
	b, err := json.Marshal(st)
	if err != nil {
		return fmt.Errorf("更新の確認の状態のシリアライズ: %w", err)
	}
	if err := fsutil.WriteFileAtomic(s.updatePath(), b, 0o600); err != nil {
		return fmt.Errorf("更新の確認の状態の保存: %w", err)
	}
	return nil
}

func (s *Service) updateChecker() UpdateChecker {
	if s.env.Updates != nil {
		return s.env.Updates
	}
	return updatecheck.New(updateCheckTimeout)
}

// UpdateStatus は更新の確認の現在の状態。案内は、記録した版が今のアプリより新しいときだけ返す。
func (s *Service) UpdateStatus() UpdateStatus {
	st := s.loadUpdate()
	out := UpdateStatus{Enabled: s.config().UpdateCheckEnabled, Current: s.env.AppVersion, LastError: st.LastError}
	if !st.LastCheckedAt.IsZero() {
		out.LastCheckedAt = st.LastCheckedAt.Format(time.RFC3339)
	}
	if st.Latest != nil && updatecheck.IsNewer(st.Latest.Version, s.env.AppVersion) {
		out.Latest = st.Latest
	}
	return out
}

// CheckForUpdate は人の操作で今すぐ更新を確認する（設定のオン・オフに関係なく、押したときだけ通信する）。
func (s *Service) CheckForUpdate(ctx context.Context) (UpdateStatus, error) {
	s.updateMu.Lock()
	defer s.updateMu.Unlock()
	err := s.checkUpdateLocked(ctx)
	return s.UpdateStatus(), err
}

// AutoCheckForUpdate は起動時の確認。設定がオンで、前回の確認から 24 時間以上たったときだけ通信する。
// 新しい版を案内できる状態なら true を返す。失敗しても状態に記録するだけで、24 時間は再試行しない。
func (s *Service) AutoCheckForUpdate(ctx context.Context) (bool, error) {
	if !s.config().UpdateCheckEnabled {
		return false, nil
	}
	s.updateMu.Lock()
	defer s.updateMu.Unlock()
	if last := s.loadUpdate().LastCheckedAt; !last.IsZero() && s.now().Sub(last) < updateCheckInterval {
		return false, nil
	}
	if err := s.checkUpdateLocked(ctx); err != nil {
		return false, err
	}
	return s.UpdateStatus().Latest != nil, nil
}

func (s *Service) checkUpdateLocked(ctx context.Context) error {
	ctx, cancel := context.WithTimeout(ctx, updateCheckTimeout)
	defer cancel()
	latest, err := s.updateChecker().Latest(ctx, s.env.AppVersion)
	st := updateState{LastCheckedAt: s.now(), Latest: latest}
	if err != nil {
		st = s.loadUpdate()
		st.LastCheckedAt, st.LastError = s.now(), err.Error()
	}
	if serr := s.saveUpdate(st); serr != nil {
		return errors.Join(err, serr)
	}
	return err
}

// UpdatePageURL は案内中の新しい版の Release ページ（このリポジトリの Release ページの URL だけを返す）。
func (s *Service) UpdatePageURL() (string, error) {
	latest := s.UpdateStatus().Latest
	if latest == nil || !strings.HasPrefix(latest.URL, updatecheck.ReleasePagePrefix) {
		return "", errors.New("案内できる新しいバージョンがありません")
	}
	return latest.URL, nil
}
