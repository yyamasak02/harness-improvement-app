package digest

import "harness-app/internal/logmodel"

// Source は digest の材料をインデックスから読み出します。
type Source interface {
	// PeriodStats は期間内のセッションの合計を返します。
	PeriodStats(f logmodel.Filter) (logmodel.PeriodStats, error)
	// Corrections は期間内の訂正発言を新しい順に返します。
	Corrections(f logmodel.Filter, limit int) ([]logmodel.Message, error)
	// ToolErrors は期間内のツールエラーを返します。
	ToolErrors(f logmodel.Filter) ([]logmodel.Message, error)
	// BashCommands は期間内の Bash の実行内容を返します。
	BashCommands(f logmodel.Filter) ([]logmodel.Message, error)
}

// Masker は digest の本文から秘密を伏せます。
type Masker interface {
	// Mask は秘密を伏せた文字列を返します。
	Mask(s string) string
}
