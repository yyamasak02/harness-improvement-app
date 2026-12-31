---
description: 品質担保・リファクタリング・テスト保守のルール（コードを変更する全ての作業に適用）
---
# 品質ルール

目的: 「ハーネスを安全に改善する」ツールなので、**データを壊さない・秘密を漏らさない・勝手に書かない**を最優先に、変更のたびにテストと設計を健全に保つ。

## 機械的に強制されるもの（外すな・迂回するな）
| 仕組み | 内容 | 場所 |
|---|---|---|
| pre-commit | gofmt / go vet / staticcheck / tsc / ルール検査 / コミットメッセージ形式 / 末尾空白・秘密鍵 | `.pre-commit-config.yaml` |
| pre-push | `verify.sh --full`（lint・テスト・カバレッジ）と「実装を変えたらテストも変える」 | 同上 |
| CI | lint / test-go(-race) / test-frontend / test-macos / pr-policy / dmg-smoke | `.github/workflows/ci.yml` |
| カバレッジ | Go: collector・digest・masking・applier・runner ≥ 70%。フロント: stmts ≥ 80 / branch ≥ 75 / lines ≥ 80 | `scripts/coverage.sh` / `frontend/vite.config.ts` |
| ルール検査 | ホーム解決・実 `~/.claude` 参照・書き込み API の使用箇所・秘密らしき文字列・テスト無効化 | `scripts/check-rules.sh`（自己テスト: `scripts/selftest-checks.sh`） |
| 独立レビュー | 全 PR を独立レビューエージェント（`.claude/agents/code-reviewer.md`、基準は `docs/review-guidelines.md`）がレビュー。承認は head コミットごと。`merge-pr.sh` が承認マーカーと CI 成功を検査 | `scripts/merge-pr.sh` / `review-pr` skill / `claude-review.yml` |
| 個人情報の流出防止 | コミット差分・メッセージ・作者メールを検査（pre-commit / pre-push / CI）。GitHub への投稿は `gh-post.sh` で本文を検査 | `scripts/check-privacy.sh` / `gh-post.sh` / `.claude/rules/security.md` |
| インジェクション対策 | issue/PR の読み取りは `gh-read.sh`（外部投稿者の内容を untrusted-data で囲む）。PostToolUse フックで警告、PreToolUse フックで境界ファイルの変更を人の確認に回す | `scripts/gh-read.sh` / `scripts/hooks/` / `.claude/rules/security.md` |
| 境界変更の承認 | settings・security.md・agents・フック・検査/マージのスクリプトの変更は、第一承認者（別エージェント）の評価が無ければ PreToolUse フックが拒否。確認画面は「なぜ・実行内容・影響・評価」。評価は台帳に残り、CI が PR ごとに確認 | `scripts/hooks/` / `scripts/record-approval.sh` / `scripts/check-approvals.sh` / `docs/approval-log.md` |
| 安全装置の実環境診断 | フック・必須 deny が実環境で有効か（settings のフックのコマンドを実際に実行し、拒否・警告・対象外を確認）。無効・旧版・壊れていれば失敗。フックは常に main の版で動く | `scripts/check-harness.sh` / `scripts/check_harness.py` / `.pre-commit-config.yaml`（post-checkout・pre-push）/ CI / `status.sh` |
| コメントの制限 | Go / TS・TSX / sh / py で許可するコメントは次だけ。宣言コメント（書式は下の「コメントの書式」の規約に従う。要約と引数・戻り値・エラーだけを書き、仕様は `docs/spec.md` に書く）、`理由:` で始まるコメント（外部サービスの仕様など、コードから読めない理由）、Go のエクスポート識別子・package の doc コメント、指示子（`//go:build` `//go:embed` `//go:generate` `//nolint` `eslint-disable` `@ts-expect-error` `/// <reference>` `# noqa` `# shellcheck` 等）、シバン、`privacy-allow:`。それ以外の説明は命名・関数分割・docs に移す。追加・変更行を検査（pre-commit / pre-push / CI）。残数は `--all` | `scripts/check-comments.sh`（`comment_scan.py`）/ `check-rules.sh` |
| 関連 issue | 着手前に関連 issue を探し、PR 本文で参照（Closes/Refs #N 。依頼由来の変更は必ず issue 化。例外は区分付き `[no-issue]`） | `scripts/related-issues.sh` / `check-pr-issue-link.sh` |
| 週次点検 | govulncheck / npm audit | `.github/workflows/maintenance.yml` |

## コメントの書式（従う規約）
宣言コメントは、各言語の標準のスタイルに従う。どの言語でも、要約（1 文・60 文字以内）と引数・戻り値・エラーの説明だけを書く。型・インターフェースは「〜のためのインターフェース」のように役割を書く。文は常体（〜する）で書く。

| 言語 | 従う規約 | 宣言コメントの書式 | 検査 |
|---|---|---|---|
| Go | Go Doc Comments（https://go.dev/doc/comment） | 宣言の直前の `//`。識別子の名前から書き始め、名前の直後に空白か句読点を置く（`// PeriodStats は、指定された期間内のセッションの合計を計算する。`。`// PeriodStatsは…` は、日本語も識別子に使える文字なので名前と区別できず拒否される）。引数・戻り値・エラーはタグを使わず文で書く。公開・非公開を問わず、関数・型・interface のメソッドに適用する（package・変数・定数・フィールドの doc コメントは名前の検査の対象外。`type (` などのグループの doc コメントは要約の長さだけを検査する） | `comment_scan.py` |
| TS・TSX | TSDoc（https://tsdoc.org） | 宣言の直前の `/** */`。1 行目は要約、2 行目以降は `@param 名前 - 説明`・`@typeParam 名前 - 説明`・`@returns 説明`・`@throws 説明` だけ | `comment_scan.py` |
| Python | PEP 257（docstring）・PEP 8（コメント） | 関数・クラスの説明は docstring に書く。引数などは Google スタイルの `Args:`・`Returns:`・`Raises:` の節。`#` の宣言コメントは書かない | `#` は `comment_scan.py`。docstring の書式は #256 で ruff に入れる |
| sh | Google Shell Style Guide（https://google.github.io/styleguide/shellguide.html） | 関数の直前の `#` 行。1 行目は要約、続けて `Globals:`・`Arguments:`・`Outputs:`・`Returns:` の節（節の中は `#` の後に空白 2 つ以上で字下げ）。区切り線（`#####`）と `#` だけの行は使ってよい | `comment_scan.py` |

処理の途中のコメントは、`理由:` で始まるもの（コードから読めない理由）だけを書く。

## 変更するときの義務
1. **実装を変えたらテストも変える。** 新機能は正常系＋異常系、バグ修正は「先に失敗する回帰テスト → 修正」（`fix-bug` skill）。
2. **テストを弱めて通さない。** `skip` / `.only` / 期待値の緩和 / カバレッジ閾値の引き下げ / `--no-verify` で通すのは禁止。閾値を下げる正当な理由があるなら `docs/decisions.md` に理由を書き、人間の確認を得る（issue 化）。
3. **意味を失ったテストは直す・消す。** 仕様変更で不要になったテスト、重複テスト、実装詳細に張り付いた壊れやすいテストを放置しない。テストを消す PR では理由を本文に書く。
4. **リファクタリングの機会を毎回検討する。** PR 前に `quality-gate` skill（内部で `/simplify` を使用）を実行する。
   - 触ったコードの重複・長すぎる関数・不自然な命名・古いコメント・未使用コードはその場で直す（範囲は触った周辺まで）。
   - 範囲外の大きなリファクタは、その PR に混ぜず `type/tech-debt` の issue にする。PR 本文でリンクする。
   - 純粋なリファクタ（挙動不変）は `refactor:` プレフィックスで別 PR にする。テストを変えない場合のみ本文に `[no-test-needed]: 理由`。
5. **仕様・ドキュメントを同期する。** 挙動を変えたら `docs/spec.md`・README・CHANGELOG の該当箇所を更新する。`docs/decisions.md` に判断を残す。
6. **テストの書き方**: テーブル駆動。外部（claude・ホーム・時刻）は注入。`testdata/` のダミーのみ。時間依存は固定時刻を注入し、`sleep` に頼る場合は上限を短くして並列で壊れないこと。フレークを見つけたら直ちに issue（`type/test`）。
7. **新しい禁止事項を見つけたら機械化する。** 人が気をつける運用にせず `scripts/check-rules.sh` に検査を足し、`scripts/selftest-checks.sh` に検出テストを足す。

## CI ワークフローを書くときの注意
- **Windows ランナーの複数コマンドの `run:` は `shell: bash` にする。** 既定の pwsh は最後のネイティブコマンドの終了コードしか見ず、途中の失敗（テスト失敗など）が緑になる。pwsh を使うなら 1 コマンド 1 ステップにするか、各コマンド後に `if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }` を入れる。
- 配布物を作るジョブ（release）は、同じテストを通してからビルドする。`go test` は `-count=1`。
- ワークフローを変えたら、その PR の CI（または手動実行）で実際に動かして確認してから「完了」とする。

## レビューの扱い
- 自己チェック（`quality-gate`）→ PR 作成 → **独立レビュー（`review-pr` skill）** → 指摘対応 → 再レビュー → `merge-pr.sh`。
- レビューの指摘を無視・反論だけで通さない。不同意なら理由を PR コメントに書き、人間の判断を仰ぐ（blocker/major は `docs/blockers.md` と issue、minor は PR のコメントでユーザーに判断を求め、決まるまでマージしない）。
- 指摘への対応は次の順に進める。指摘の出どころ（独立レビュー・Sourcery などの bot・人）と重大度（blocker・major・minor）は問わない（#302）。
  1. 修正の前に、指摘ごとの解釈・対応案・修正の範囲（この PR で直すもの・別の PR にするもの）を、指摘した人への返答に書く。合意を得てから修正する
  2. 指摘は原則としてその PR の中で直す。コメントの差分のような小さな変更は、複数のファイルにまたがっても同じ PR で直す
  3. 別の issue・PR にするのは、次の 2 つだけにする
     - 処理方式の変更など、アーキテクチャ・設計が大きく変わるもの。設計が大きく変わる理由を返答に書く。理由: 大きな設計変更が混ざるとレビューしにくくなり、並列で作業している別の PR と衝突しやすくなるため
     - 境界ファイルの変更が要るもの。承認フロー（`request-approval` skill）を通す別の PR にする

## PR 前チェックリスト（`quality-gate` skill が実行）
- [ ] `bash scripts/verify.sh --full`
- [ ] 実装差分に対応するテスト差分がある（なければ理由）
- [ ] 不要・重複・壊れやすいテストの整理をした
- [ ] `/simplify` 相当のレビューをした（重複・命名・未使用・過剰な抽象化）
- [ ] 持ち越す課題は issue 化した（ラベルは `issues-labels.md`）
- [ ] spec / README / CHANGELOG / decisions を更新した
