#!/usr/bin/env bash
# 不要になった git worktree を片付ける。既定はドライラン（何も消さない）。
#   scripts/worktree-gc.sh                 … 削除対象と残す理由を表示するだけ
#   scripts/worktree-gc.sh --apply         … 削除対象を git worktree remove で消す
#   scripts/worktree-gc.sh --base <ref>    … マージ済みの判定に使う基準（既定: origin/main、無ければ main）
#   scripts/worktree-gc.sh --min-age-hours N … 最後の checkout・コミットから N 時間以内のものは使用中とみなして残す（既定 24）
#   scripts/worktree-gc.sh --allow-ignored … 作り直せない ignore 対象のファイルがあっても削除対象にする（中身を確認してから使う）
# 削除対象は次を全て満たすものだけ:
#   - メインの作業ツリーでも、このスクリプトを実行している作業ツリーでもない
#   - ロックされていない（git worktree lock 中のものは使用中とみなす）
#   - 最近（--min-age-hours 以内に）checkout・コミットされていない（起動直後でまだ変更の無いサブエージェントの worktree を守る）
#   - 未コミットの変更・未追跡のファイルが無い
#   - ブランチが基準にマージ済み: 基準の祖先、または squash マージで同じ変更が基準に入っている
#     detached HEAD は消すとコミットに到達できなくなるので、基準の祖先か、基準との分岐点からの差分が空のときだけ（squash の判定はしない）
#   - ignore 対象のファイルが、作り直せる既知のパス（node_modules・ビルド成果物・キャッシュ）だけ（--allow-ignored で緩める）
# --force と rm -rf は使わない。git worktree remove が拒否したものは残す。ブランチは消さない（必要なら人が git branch -d）。
# 注意: git worktree remove は .gitignore 対象のファイル（.env・メモ・node_modules 等）を確認なしで消す。
#       作り直せない ignore 対象があるものは既定で残し、削除対象の行には消える ignore 対象の件数・先頭 3 件を示す。
set -uo pipefail

apply=0; base=""; min_age=24; allow_ignored=0
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) apply=1 ;;
    --allow-ignored) allow_ignored=1 ;;
    --base) shift; base="${1:-}" ;;
    --min-age-hours) shift; min_age="${1:-}"; case "$min_age" in ""|*[!0-9]*) echo "--min-age-hours は 0 以上の整数" >&2; exit 2 ;; esac ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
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

# 基準にマージ済みか（祖先、または squash マージ: ブランチ全体の差分と同じ patch-id のコミットが基準にある）
# 差分は plumbing（diff-tree）で取る: 利用者の diff 設定（diff.external・color.ui・diff.noprefix 等）の影響を受けない。
# 照合は一度変数に入れてから行う（grep -q の途中終了で上流が SIGPIPE になり、pipefail で失敗扱いになるのを避ける）。
# どこかで失敗したら「未マージ」（残す）に倒す。detached（ref が空）は squash の判定をしない（revert 済みの一致などで消さない）。
is_merged() {
  local tip="$1" ref="$2" mb pid ids
  git merge-base --is-ancestor "$tip" "$base" && return 0
  mb=$(git merge-base "$base" "$tip") || return 1
  git diff-tree --quiet "$mb" "$tip" && return 0   # 基準に対して固有の変更が無い
  [ -n "$ref" ] || return 1
  pid=$(git diff-tree -p "$mb" "$tip" | git patch-id --stable) || return 1
  pid="${pid%% *}"
  [ -n "$pid" ] || return 1
  ids=$(git rev-list --no-merges "$mb..$base" | git diff-tree -p --stdin | git patch-id --stable) || return 1
  case "$ids" in "$pid "*|*$'\n'"$pid "*) return 0 ;; *) return 1 ;; esac
}

# 作り直せる既知の ignore 対象（.gitignore のうち依存・ビルド成果物・キャッシュ・計測結果）。これ以外は消すと戻せないものとみなす
REGEN='^(.*/)?node_modules/|^(.*/)?__pycache__/|\.pyc$|(^|/)\.DS_Store$|^frontend/(dist|coverage|test-results|playwright-report|ux-metrics-results|ux-metrics-previous)/|^(perf-results|perf-previous|build/bin)/|^coverage\.out$|^frontend/package\.json\.md5$'
# ignore 対象のファイル（git worktree remove は確認なしで消す）。パターンに一致した単位で 1 行ずつ
ignored_list() { GIT_OPTIONAL_LOCKS=0 git -C "$1" status --porcelain --ignored=matching 2>/dev/null | sed -n 's/^!! //p'; }
# 一覧を「N 件: a, b, c」（先頭 3 件）にまとめる
summarize() { printf '%s 件: %s' "$(printf '%s\n' "$1" | wc -l | tr -d ' ')" "$(printf '%s\n' "$1" | head -3 | paste -sd, - | sed 's/,/, /g')"; }

# 最後の checkout・コミット（HEAD と reflog の更新時刻）が min_age 時間以内か。status は index を書き換えうるので見ない
recently_used() {
  local gd
  [ "$min_age" -gt 0 ] || return 1
  gd=$(git -C "$1" rev-parse --absolute-git-dir 2>/dev/null) || return 0   # 判定できなければ残す
  [ -n "$(find "$gd/HEAD" "$gd/logs/HEAD" -mmin "-$((min_age * 60))" 2>/dev/null | head -1)" ]
}

# 表示用: メインの作業ツリーの下ならそこからの相対パスにする
main_root=""
show() { case "$1" in "$main_root"/*) echo "${1#"$main_root"/}" ;; *) echo "$1" ;; esac; }

total=0; removable=0; removed=0; failed=0
judge() {
  local path="$1" head="$2" ref="$3" locked="$4" prunable="$5" label note="" ign="" keep="" reason=""
  [ -n "$path" ] || return 0
  if [ -z "$main_root" ]; then main_root="$path"; return 0; fi   # 先頭はメインの作業ツリー
  total=$((total + 1))
  label="${ref:-detached ${head:0:7}}"
  if [ -n "$prunable" ]; then reason="ディレクトリが無い（--apply 時に git worktree prune で記録を消す）"
  elif [ "$(cd "$path" 2>/dev/null && pwd -P)" = "$self" ]; then reason="現在の作業ツリー"
  elif [ -n "$locked" ]; then reason="ロック中（使用中）"
  elif recently_used "$path"; then reason="最近使われた（${min_age} 時間以内）"
  elif [ -n "$(GIT_OPTIONAL_LOCKS=0 git -C "$path" status --porcelain 2>/dev/null || echo '?')" ]; then reason="未コミットの変更・未追跡のファイルがある"
  elif ! is_merged "$head" "$ref"; then reason="$base に未マージ"
  else
    ign=$(ignored_list "$path")
    keep=$(printf '%s\n' "$ign" | grep -Ev "$REGEN" | grep -v '^$' || true)
    if [ -n "$keep" ] && [ $allow_ignored -eq 0 ]; then
      reason="作り直せない ignore 対象のファイルがある（$(summarize "$keep")。中身を確認し、消してよければ --allow-ignored）"
    fi
  fi
  if [ -n "$reason" ]; then
    echo "残す: $(show "$path") ($label): $reason"
    return 0
  fi
  removable=$((removable + 1))
  [ -z "$ign" ] || note="（ignore 対象のファイルも消える: $(summarize "$ign")）"
  if [ $apply -eq 1 ]; then
    if git worktree remove "$path"; then echo "削除: $(show "$path") ($label)$note"; removed=$((removed + 1))
    else echo "削除できず残した: $(show "$path") ($label)"; failed=$((failed + 1)); fi
  else
    echo "削除対象: $(show "$path") ($label)$note"
  fi
}

path=""; head=""; ref=""; locked=""; prunable=""; bare=""
while IFS= read -r line || [ -n "$path" ]; do
  case "$line" in
    "worktree "*) path="${line#worktree }" ;;
    "HEAD "*) head="${line#HEAD }" ;;
    "branch "*) ref="${line#branch refs/heads/}" ;;
    locked*) locked=1 ;;
    prunable*) prunable=1 ;;
    bare) bare=1 ;;
    "")
      if [ -n "$bare" ]; then main_root="${main_root:-$path}"; else judge "$path" "$head" "$ref" "$locked" "$prunable"; fi
      path=""; head=""; ref=""; locked=""; prunable=""; bare=""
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
