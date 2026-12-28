// Package logmodel は、セッションログの取り込み結果と集計の条件・結果を表す値の型。
// 取り込み結果は collector が作り store が保存する。集計の条件・結果は digest と store が使う。
// 依存の向きを逆転するため、どのパッケージにも属さない基盤層に置く。
package logmodel

// Session は 1 セッションの集計。
type Session struct {
	ID            string `json:"id"`
	Project       string `json:"project"`
	FilePath      string `json:"filePath"`
	Cwd           string `json:"cwd"`
	GitBranch     string `json:"gitBranch"`
	StartedAt     string `json:"startedAt"`
	EndedAt       string `json:"endedAt"`
	UserMsgs      int    `json:"userMsgs"`
	AssistantMsgs int    `json:"assistantMsgs"`
	ToolErrors    int    `json:"toolErrors"`
	Corrections   int    `json:"corrections"`
	InputTokens   int    `json:"inputTokens"`
	OutputTokens  int    `json:"outputTokens"`
	CacheRead     int    `json:"cacheRead"`
	CacheCreate   int    `json:"cacheCreate"`
}

// Message は 1 メッセージ（ブロック単位）。
type Message struct {
	ID           int64  `json:"id"`
	SessionID    string `json:"sessionId"`
	Project      string `json:"project"`
	Ts           string `json:"ts"`
	Role         string `json:"role"`
	Kind         string `json:"kind"` // text | tool_use | tool_result
	Tool         string `json:"tool"`
	Text         string `json:"text"`
	IsError      bool   `json:"isError"`
	IsCorrection bool   `json:"isCorrection"`
}

// ModelUsage はセッション内のモデル別使用量。
type ModelUsage struct {
	SessionID    string `json:"sessionId"`
	Model        string `json:"model"`
	Messages     int    `json:"messages"`
	InputTokens  int    `json:"inputTokens"`
	OutputTokens int    `json:"outputTokens"`
}

// FileState は取り込み済みファイルの状態。
type FileState struct {
	Path        string
	Size        int64
	MtimeNs     int64
	BrokenLines int
}

// Filter は、集計の対象を期間とプロジェクトで絞るための条件。
type Filter struct {
	// Project は対象のプロジェクトのディレクトリ名。空なら全プロジェクトを対象にする。
	Project string
	// Since は対象の期間の開始時刻。RFC 3339 形式の UTC（例: 2026-12-01T00:00:00Z）で表す。
	Since string
}

// PeriodStats は、期間内のセッションの合計を表す値。
type PeriodStats struct {
	Sessions      int
	UserMsgs      int
	AssistantMsgs int
	ToolErrors    int
	Corrections   int
	InputTokens   int
	OutputTokens  int
}
