#!/usr/bin/env bash
set -uo pipefail

usage() {
  cat <<'USAGE'
不要になった git worktree を片付ける。既定はドライラン（何も消さない）。
  scripts/worktree-gc.sh                   … 削除対象と残す理由を表示するだけ
  scripts/worktree-gc.sh --apply           … 削除対象を git worktree remove で消す
  scripts/worktree-gc.sh --base <ref>      … マージ済みの判定に使う基準（既定: origin/main、無ければ main）
  scripts/worktree-gc.sh --min-age-hours N … 最後の checkout・コミットから N 時間以内のものは使用中とみなして残す（既定 24）
  scripts/worktree-gc.sh --allow-ignored   … 作り直せない ignore 対象のファイルがあっても削除対象にする（中身を確認してから使う）
削除対象は次を全て満たすものだけ:
  - メインの作業ツリーでも、このスクリプトを実行している作業ツリーでもない
  - ロックされていない（git worktree lock 中のものは使用中とみなす）
  - 最近（--min-age-hours 以内に）checkout・コミットされていない（起動直後でまだ変更の無いサブエージェントの worktree を守る）
  - 未コミットの変更・未追跡のファイルが無い
  - ブランチが基準にマージ済み: 基準の祖先、または squash マージで同じ変更が基準に入っている
    detached HEAD は消すとコミットに到達できなくなるので、基準の祖先か、分岐点からの差分が空のときだけ
  - ignore 対象のファイルが、作り直せる既知のパス（node_modules・ビルド成果物・キャッシュ）だけ（--allow-ignored で緩める）
強制オプションと再帰削除は使わない。git worktree remove が拒否したものは残す。ブランチは消さない。
git worktree remove は .gitignore 対象のファイルを確認なしで消すため、削除対象の行に消える ignore 対象の件数・先頭 3 件を示す。
USAGE
}

apply=0; base=""; min_age=24; allow_ignored=0
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) apply=1 ;;
    --allow-ignored) allow_ignored=1 ;;
    --base) shift; base="${1:-}" ;;
    --min-age-hours) shift; min_age="${1:-}"; case "$min_age" in ""|*[!0-9]*) echo "--min-age-hours は 0 以上の整数" >&2; exit 2 ;; esac ;;
    -h|--help) usage; exit 0 ;;
    *) echo "不明な引数: $1（--apply / --base <ref> / --min-age-hours N / --allow-ignored）" >&2; exit 2 ;;
  esac
  shift
done

git rev-parse --git-dir >/dev/null 2>&1 || { echo "git リポジトリの中で実行してください" >&2; exit 2; }
if [ -z "$base" ]; then
  if git rev-parse --verify -q origin/main >/dev/null; then base=origin/main; else base=main; fi
fi
git rev-parse --verify -q "$base^{commit}" >/dev/null || { echo "基準 $base が見つかりません" >&2; exit 2; }

self=$(cd "$(git rev-parse --show-toplevel)" && pwd -P)

has_no_changes_since_fork() { git diff-tree --quiet "$1" "$2"; }

single_patch_id_of_range() { git diff-tree -p "$1" "$2" | git patch-id --stable; }

patch_ids_on_base_since() { git rev-list --no-merges "$1..$base" | git diff-tree -p --stdin | git patch-id --stable; }

squash_merged_into_base() {
  local fork="$1" tip="$2" pid ids
  pid=$(single_patch_id_of_range "$fork" "$tip") || return 1
  pid="${pid%% *}"
  [ -n "$pid" ] || return 1
  ids=$(patch_ids_on_base_since "$fork") || return 1
  case "$ids" in "$pid "*|*$'\n'"$pid "*) return 0 ;; *) return 1 ;; esac
}

merged_into_base() {
  local tip="$1" branch="$2" fork
  git merge-base --is-ancestor "$tip" "$base" && return 0
  fork=$(git merge-base "$base" "$tip") || return 1
  has_no_changes_since_fork "$fork" "$tip" && return 0
  [ -n "$branch" ] || return 1
  squash_merged_into_base "$fork" "$tip"
}

REBUILDABLE_IGNORED_RX='^(.*/)?node_modules/|^(.*/)?__pycache__/|\.pyc$|(^|/)\.DS_Store$|^frontend/(dist|coverage|test-results|playwright-report|ux-metrics-results|ux-metrics-previous)/|^(perf-results|perf-previous|build/bin)/|^coverage\.out$|^frontend/package\.json\.md5$'

list_ignored_paths() { GIT_OPTIONAL_LOCKS=0 git -C "$1" status --porcelain --ignored=matching 2>/dev/null | sed -n 's/^!! //p'; }

non_rebuildable() { printf '%s\n' "$1" | grep -Ev "$REBUILDABLE_IGNORED_RX" | grep -v '^$' || true; }

count_and_first_three() { printf '%s 件: %s' "$(printf '%s\n' "$1" | wc -l | tr -d ' ')" "$(printf '%s\n' "$1" | head -3 | paste -sd, - | sed 's/,/, /g')"; }

has_uncommitted_or_untracked() { [ -n "$(GIT_OPTIONAL_LOCKS=0 git -C "$1" status --porcelain 2>/dev/null || echo '?')" ]; }

checked_out_or_committed_recently() {
  local gd
  [ "$min_age" -gt 0 ] || return 1
  gd=$(git -C "$1" rev-parse --absolute-git-dir 2>/dev/null) || return 0
  [ -n "$(find "$gd/HEAD" "$gd/logs/HEAD" -mmin "-$((min_age * 60))" 2>/dev/null | head -1)" ]
}

main_worktree=""
display_path() { case "$1" in "$main_worktree"/*) echo "${1#"$main_worktree"/}" ;; *) echo "$1" ;; esac; }

total=0; removable=0; removed=0; failed=0
judge() {
  local path="$1" head="$2" branch="$3" locked="$4" prunable="$5" label note="" ignored="" precious="" reason=""
  [ -n "$path" ] || return 0
  if [ -z "$main_worktree" ]; then main_worktree="$path"; return 0; fi
  total=$((total + 1))
  label="${branch:-detached ${head:0:7}}"
  if [ -n "$prunable" ]; then reason="ディレクトリが無い（--apply 時に git worktree prune で記録を消す）"
  elif [ "$(cd "$path" 2>/dev/null && pwd -P)" = "$self" ]; then reason="現在の作業ツリー"
  elif [ -n "$locked" ]; then reason="ロック中（使用中）"
  elif checked_out_or_committed_recently "$path"; then reason="最近使われた（${min_age} 時間以内）"
  elif has_uncommitted_or_untracked "$path"; then reason="未コミットの変更・未追跡のファイルがある"
  elif ! merged_into_base "$head" "$branch"; then reason="$base に未マージ"
  else
    ignored=$(list_ignored_paths "$path")
    precious=$(non_rebuildable "$ignored")
    if [ -n "$precious" ] && [ $allow_ignored -eq 0 ]; then
      reason="作り直せない ignore 対象のファイルがある（$(count_and_first_three "$precious")。中身を確認し、消してよければ --allow-ignored）"
    fi
  fi
  if [ -n "$reason" ]; then
    echo "残す: $(display_path "$path") ($label): $reason"
    return 0
  fi
  removable=$((removable + 1))
  [ -z "$ignored" ] || note="（ignore 対象のファイルも消える: $(count_and_first_three "$ignored")）"
  if [ $apply -eq 1 ]; then
    if git worktree remove "$path"; then echo "削除: $(display_path "$path") ($label)$note"; removed=$((removed + 1))
    else echo "削除できず残した: $(display_path "$path") ($label)"; failed=$((failed + 1)); fi
  else
    echo "削除対象: $(display_path "$path") ($label)$note"
  fi
}

path=""; head=""; branch=""; locked=""; prunable=""; bare=""
while IFS= read -r line || [ -n "$path" ]; do
  case "$line" in
    "worktree "*) path="${line#worktree }" ;;
    "HEAD "*) head="${line#HEAD }" ;;
    "branch "*) branch="${line#branch refs/heads/}" ;;
    locked*) locked=1 ;;
    prunable*) prunable=1 ;;
    bare) bare=1 ;;
    "")
      if [ -n "$bare" ]; then main_worktree="${main_worktree:-$path}"; else judge "$path" "$head" "$branch" "$locked" "$prunable"; fi
      path=""; head=""; branch=""; locked=""; prunable=""; bare=""
      [ -n "$line" ] || continue ;;
  esac
done < <(git worktree list --porcelain; echo)

[ $apply -eq 1 ] && git worktree prune
echo "worktree: ${total} 件（メインを除く）/ 削除対象: ${removable} 件 / 基準: $base"
if [ $apply -eq 1 ]; then
  echo "削除: ${removed} 件 / 削除できず: ${failed} 件"
  [ $failed -eq 0 ] || exit 1
elif [ $removable -gt 0 ]; then
  echo "（ドライラン。消すには: bash scripts/worktree-gc.sh --apply）"
fi
