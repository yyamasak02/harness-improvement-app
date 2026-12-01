---
name: implement-task
description: docs/tasks.md の次の未完了タスク（または機能グループ）を、テスト先行で実装し PR マージまで進める標準手順。
---
0. **要求を受けたら先に issue にする**（`create-issue`。依頼の言葉は「ユーザー要望: …」として本文に残す）。
1. `docs/tasks.md` で最初の未完了 `[ ]` を特定し、同じ PR にまとめるべき関連タスクを決める。`docs/spec.md` の該当節を読む。
2. **関連 issue を探す**: `bash scripts/related-issues.sh`（該当 issue は PR 本文で `Closes/Refs #N`。無ければ `create-issue`）。
3. **worktree で作業する（既定）**: メインの作業ツリーは main のまま保ち、実装はブランチごとの worktree で行う。`status.sh` の「次にすべきこと」が `parallel-work` を示したら、確認を求めずにそれに従う（独立した issue が 2 件以上なら並列が既定）。1 件なら Agent の `isolation: "worktree"` か `EnterWorktree` で worktree に入ってから `git fetch && git switch -c feat/<id>-<slug> origin/main`。サブエージェントとして worktree で起動された場合は、その中でそのままブランチを切る。境界ファイルを触る issue は並列に出さず 1 本ずつ。
4. テストを書く（テーブル駆動、testdata / 注入パスのみ）→ 実装。`.claude/rules/` に従う。
5. `quality-gate` skill（テストの過不足・リファクタリング・ドキュメント同期）→ `verify` skill（`bash scripts/verify.sh --full`）を実行して全て通す。
6. `docs/tasks.md` を `[x]` に更新。迷った判断は `docs/decisions.md` に 1 行。
7. `git add` → `git commit`（日本語、Co-Authored-By 付き）。
8. `review-pr` skill: `scripts/ship.sh` で PR 作成 → 独立レビュー → 指摘対応・再レビュー → `scripts/merge-pr.sh`。**`merge-pr.sh` はメインの作業ツリーで実行する**（`EnterWorktree` で入ったときは `ExitWorktree` で戻ってから。worktree から実行すると、マージ後の `git switch main` が「main は別の作業ツリーで使用中」で失敗し、マージ済みなのに失敗を返す）。
9. 次のタスクへ。止まらない。CLAUDE.md の「やってはいけないこと」を毎回確認する。
