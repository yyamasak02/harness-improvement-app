---
name: release
description: リリース（バージョン確定・CHANGELOG・タグ作成・Release 確認）の手順。リリース準備を頼まれたとき、または着手できる issue が無くリリース可否を確認するときに使う。タグの push は人が行う。
---
前提: `.claude/rules/release.md` を読む。

## 定期リリース（自律的に進める）
- `bash scripts/status.sh` が「リリース候補（DUE <版>）」を示したら、**ユーザーの指示を待たずに**この skill を手順 1〜3 まで最後まで進める（準備 PR → 独立レビュー → `merge-pr.sh` → ローカルのタグ作成）。ユーザーに依頼するのは**タグの push だけ**。ただし、レビューの指摘があれば、対応案の合意までその PR を止め、ほかの作業は進める（`.claude/rules/quality.md` の「レビューの扱い」）。
- 判定の条件（`scripts/release_plan.py due`）: `[Unreleased]` が空でない／項目 5 件以上、または前回のタグから 7 日以上／open な p0 が無い／main の CI が成功／open な PR が無い。
- 正式版（`v0.1.0`）は人の確認（#25 #26 #52）待ち。それまでは `0.1.0-rc.N` で定期的に出す（status.sh が次の rc 番号を示す）。

## 0. 初回は rc で配布経路を検証する
- まだ正式版（`v0.1.0` など）を一度も出していないときは、先に `X.Y.Z-rc.1` で以下の手順 1〜4 を回す（`release.sh` は `0.1.0-rc.1` 形式に対応。pre-release として公開される）。
- Release に dmg・インストーラが添付されたことを確認してから、正式版で同じ手順を行う。rc から変更が無ければ `[Unreleased]` が空でも `prepare` は通る。

## 1. 事前確認
- `bash scripts/status.sh`（open PR が無い・main が最新・CI 成功）
- `bash scripts/status.sh`（open な issue を優先度順に表示。`gh issue list` の直接実行は禁止）で p0 と p1。着手できるもの（needs-human 以外）は先に片付ける。人の作業待ち（macOS / Windows 実機確認など）が残っていれば、**リリースを止めてユーザーに報告**する。
- `[Unreleased]` が空でないこと（`CHANGELOG.md`）。

## 2. リリース準備 PR
1. `bash scripts/release.sh prepare X.Y.Z`（main 上で実行。`release/vX.Y.Z` ブランチを作り、バージョンと CHANGELOG を更新して commit）
   - 版の節の先頭に「### 概要」が自動で入る（利用者向けの改善＝各項目の 1 文目、開発基盤の改善＝前回のタグ以降にマージされた chore / refactor / test / ci の PR）。Release ノートにそのまま出るので、読みにくければ利用者向けの言葉に整えて追加の commit をする（節を消さない・空にしない。`release.sh tag`・CI が検査する）
2. `bash scripts/ship.sh "chore: vX.Y.Z のリリース準備" "<本文>\nRefs #<リリース issue>\n[no-test-needed]: バージョンと CHANGELOG のみ"`
3. `review-pr` skill（独立レビュー → 指摘対応 → 再レビュー）→ `bash scripts/merge-pr.sh`

## 3. タグ作成
1. `git switch main && git pull`
2. `bash scripts/release.sh tag X.Y.Z`（クリーンな main・CI 成功・バージョン整合・CHANGELOG の節を検査し、ローカルに注釈付きタグを作る）
3. **ユーザーに依頼する**: 「`git push origin vX.Y.Z` を実行してください」（エージェントは push しない）。未解決の p0/p1 の一覧も添える。

## 4. push 後の確認（ユーザーが push したあと）
- `gh run list --workflow Release --limit 1` → 完了まで待つ（実行 ID を固定して Monitor）
- `gh release view vX.Y.Z` で、`harness-app.dmg`・`*installer.exe` が添付され、ノートが CHANGELOG と一致していること
- 失敗したら原因を直して **PATCH 版**で出し直す（既存タグは変更しない）。`docs/handoff.md` を更新し、結果を関連 issue（#26 など）にコメントする。
