package digest

import "harness-app/internal/logmodel"

// Source は、digest の材料を索引から読み出すためのインターフェース。
// 実装は store（SQLite の索引）が持つ。
type Source interface {
	// PeriodStats は、指定された期間内のセッションの合計を計算する。
	// f で期間とプロジェクトを指定する。読み出しに失敗したときはエラーを返す。
	PeriodStats(f logmodel.Filter) (logmodel.PeriodStats, error)
	// Corrections は、指定された期間内の訂正発言を新しい順に返す。
	// 返す件数は limit 件までにする。読み出しに失敗したときはエラーを返す。
	Corrections(f logmodel.Filter, limit int) ([]logmodel.Message, error)
	// ToolErrors は、指定された期間内のツールエラーのメッセージを返す。
	// 読み出しに失敗したときはエラーを返す。
	ToolErrors(f logmodel.Filter) ([]logmodel.Message, error)
	// BashCommands は、指定された期間内の Bash の実行内容を返す。
	// 読み出しに失敗したときはエラーを返す。
	BashCommands(f logmodel.Filter) ([]logmodel.Message, error)
}

// Masker は、digest の本文から秘密を伏せるためのインターフェース。
// 実装は masking.Masker が持つ。
type Masker interface {
	// Mask は、s に含まれる秘密を伏せた文字列を返す。
	Mask(s string) string
}
