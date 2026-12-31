#!/usr/bin/env bash
# 途中再開用: どのフェーズからでも現状を把握し、次の行動を示す。読み取り専用（何も変更しない）。
#   scripts/status.sh           … 詳細
#   scripts/status.sh --brief   … 要点のみ（SessionStart フック用）
# gh が使えない・オフラインでも、取得できた範囲で表示する。
set -uo pipefail
cd "$(dirname "$0")/.."
brief=0; [ "${1:-}" = "--brief" ] && brief=1

have_gh=0
[ -z "${STATUS_NO_GH:-}" ] && command -v gh >/dev/null 2>&1 && have_gh=1   # STATUS_NO_GH=1 でオフライン動作（テスト用）
# gh の呼び出しは可能なら 15 秒でタイムアウトする（macOS には timeout が無いので gtimeout / 無しにフォールバック）。
# 失敗は握りつぶして空を返す。「失敗」と「該当なし」を区別したい呼び出しは gh_rc を使う。
# （--json を付けない gh pr view は Projects (classic) の警告で失敗する）
TO=""; command -v timeout >/dev/null 2>&1 && TO="timeout 15"; [ -z "$TO" ] && command -v gtimeout >/dev/null 2>&1 && TO="gtimeout 15"
g() { if [ $have_gh -eq 1 ]; then $TO gh "$@" 2>/dev/null || true; fi; }
# gh_rc: 標準出力+標準エラーを GH_OUT に、終了コードを GH_RC に入れる
gh_rc() { GH_OUT=$($TO gh "$@" 2>&1); GH_RC=$?; }
section() { printf '\n== %s\n' "$1"; }

branch=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "?")
dirty=$(git status --porcelain 2>/dev/null)
sha=$(git rev-parse HEAD 2>/dev/null || echo "")
next=""   # 次にすべきこと（最初に決まったものを採用）
decide() { [ -n "$next" ] || next="$1"; }

# ---- 安全装置（フック・権限）の診断。無効・旧版・壊れていれば、他のどの判断よりも先に知らせる ----
harness_rc=0; harness_out=""
[ -f scripts/check-harness.sh ] && { harness_out=$(bash scripts/check-harness.sh --quiet 2>&1); harness_rc=$?; }
if [ $harness_rc -ne 0 ]; then
  section "安全装置（フック・権限）"
  echo "$harness_out" | sed 's/^/  /'
  decide "安全装置（フック・権限）が無効または旧版 → 他の作業より先に直す。main を最新にして settings.json とフックの一致を確認し、直らなければユーザーに報告する（check-harness.sh で再診断）"
fi

section "Git"
echo "ブランチ: $branch ($(git rev-parse --short HEAD 2>/dev/null))"
if [ -n "$dirty" ]; then
  echo "未コミットの変更: $(echo "$dirty" | wc -l | tr -d ' ') 件"
  [ $brief -eq 1 ] || echo "$dirty" | head -15 | sed 's/^/  /'
  decide "未コミットの変更がある → 内容を確認し、続きを実装するか、まとめて commit する（scripts/ship.sh）"
else
  echo "作業ツリー: クリーン"
fi
wt_count=$(( $(git worktree list --porcelain 2>/dev/null | grep -c '^worktree ') - 1 ))
if [ "$wt_count" -gt 0 ]; then
  echo "worktree: ${wt_count} 件（メイン以外。片付け: bash scripts/worktree-gc.sh でドライラン → --apply）"
fi
if git rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1; then
  ahead=$(git rev-list --count '@{u}..HEAD' 2>/dev/null || echo 0)
  behind=$(git rev-list --count 'HEAD..@{u}' 2>/dev/null || echo 0)
  echo "リモートとの差: 未 push ${ahead} 件 / 未取り込み ${behind} 件"
  [ "$ahead" -gt 0 ] && decide "未 push のコミットがある → scripts/ship.sh で push する"
else
  [ "$branch" != "main" ] && echo "リモート追跡ブランチ: なし（未 push）"
fi
[ $brief -eq 1 ] || { echo "直近のコミット:"; git log --oneline -5 2>/dev/null | sed 's/^/  /'; }

# ---- GitHub への接続確認（取得失敗と「該当なし」を混同しないため）----
gh_ok=0; owner=""
if [ $have_gh -eq 1 ]; then
  gh_rc repo view --json owner --jq .owner.login
  if [ "$GH_RC" -eq 0 ] && [ -n "$GH_OUT" ]; then gh_ok=1; owner="$GH_OUT"; else
    section "GitHub"
    echo "GitHub の状態を取得できません（未認証・オフライン・レート制限など）: $(echo "$GH_OUT" | head -1)"
    decide "GitHub の状態を取得できない → PR・CI・レビューの判定は不能。git の状態だけで判断し、ユーザーに gh の認証（gh auth status）を確認してもらう。PR を作る・マージする判断はしない"
  fi
else
  section "GitHub"; echo "gh が使えません（未インストール、または STATUS_NO_GH 指定）。PR・issue の情報は表示できません"
  decide "gh が使えない → git の状態だけで判断する。PR・CI・レビューは判定不能"
fi

# ---- 現在のブランチの PR ----
if [ "$branch" != "main" ] && [ $gh_ok -eq 1 ]; then
  section "現在のブランチの PR"
  gh_rc pr view --json number --jq .number
  pr=""
  if [ "$GH_RC" -eq 0 ] && [ -n "$GH_OUT" ]; then pr="$GH_OUT"
  elif echo "$GH_OUT" | grep -qi "no pull requests found"; then pr="none"
  else
    echo "PR の有無を取得できません: $(echo "$GH_OUT" | head -1)"
    decide "PR の状態を取得できない → 判定不能。しばらくして再実行するか、gh pr list で手動確認する（PR を重複作成しない）"
  fi
  if [ "$pr" = "none" ]; then
    echo "PR なし"
    [ -n "$dirty" ] || decide "ブランチはあるが PR が無い → scripts/ship.sh で PR を作成する（その前に quality-gate と関連 issue の確認）"
  elif [ -n "$pr" ]; then
    state=$(g pr view "$pr" --json state --jq .state); title=$(g pr view "$pr" --json title --jq .title)
    echo "#$pr $title [$state]"
    if [ "$state" = "MERGED" ]; then
      decide "PR #$pr はマージ済み → git switch main && git pull し、不要なブランチを削除する。docs/handoff.md を更新する"
    elif [ "$state" = "CLOSED" ]; then
      decide "PR #$pr はクローズ済み（未マージ）→ 理由を確認（bash scripts/gh-read.sh pr $pr）。再開するなら新しい PR を作る"
    else
      head=$(g pr view "$pr" --json headRefOid --jq .headRefOid)
      verdict=$(g pr view "$pr" --json comments,reviews | bash scripts/review-verdict.sh "${head:-none}" "$owner,app/github-actions,github-actions[bot],app/claude,claude[bot]" 2>/dev/null || echo NONE)
      [ -n "$verdict" ] || verdict=NONE
      echo "head: ${head:0:7} / 独立レビューの判定（この head に対して）: $verdict"
      checks=$(g pr checks "$pr")
      if [ -n "$checks" ]; then
        fails=$(echo "$checks" | awk -F'\t' '$2=="fail"' | wc -l | tr -d ' ')
        pend=$(echo "$checks" | awk -F'\t' '$2=="pending"' | wc -l | tr -d ' ')
        pass=$(echo "$checks" | awk -F'\t' '$2=="pass"' | wc -l | tr -d ' ')
        echo "CI: 成功 $pass / 失敗 $fails / 実行中 $pend"
        [ $brief -eq 1 ] || echo "$checks" | awk -F'\t' '$2=="fail"{print "  失敗: "$1}'
      else
        fails=0; pend=0; echo "CI: 情報なし"
      fi
      if [ "${fails:-0}" -gt 0 ]; then
        decide "PR #$pr の CI が失敗 → 失敗ジョブのログを読んで原因を直す（gh run view <run-id> --log-failed。実行完了後に取得可）"
      elif [ "${pend:-0}" -gt 0 ]; then
        decide "PR #$pr の CI が実行中 → 完了を待つ（レビューは CI が確定してから）"
      elif [ "$verdict" = "NONE" ]; then
        decide "PR #$pr に現在の head への独立レビューが無い → review-pr skill でレビューを依頼する"
      elif [ "$verdict" = "REQUEST_CHANGES" ]; then
        decide "PR #$pr は REQUEST_CHANGES → review-pr skill の手順 4・5（指摘ごとの解釈・対応案・範囲を返答 → 合意 → 合意した範囲を直す）。指摘は bash scripts/gh-read.sh pr $pr と bash scripts/gh-read.sh review-comments $pr で読む"
      elif [ "$verdict" = "APPROVE" ]; then
        decide "PR #$pr は APPROVE かつ CI 成功 → bash scripts/gh-read.sh pr $pr と bash scripts/gh-read.sh review-comments $pr で指摘を確認する。指摘（minor・bot・人）が残っていれば review-pr skill の手順 4・5、無ければ bash scripts/merge-pr.sh $pr でマージする（「指摘が残っている」の定義は review-pr skill の手順 6）"
      fi
    fi
  fi
fi

# ---- 全 open PR ----
if [ $gh_ok -eq 1 ]; then
  section "open な PR"
  # 外部の投稿者のタイトルはモデルの文脈に流さない（プロンプトインジェクション対策）。信頼するのはリポジトリ所有者・bot・claude のみ
  TRUSTED="$owner,app/dependabot,dependabot[bot],app/github-actions,github-actions[bot],app/claude,claude[bot]"; export TRUSTED
  prs_json=$(g pr list --state open --json number,title,headRefName,author,body)
  prs=$(printf '%s' "$prs_json" | python3 -I -c '
import json, os, sys
try:
    items = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
ok = set(os.environ["TRUSTED"].split(","))
for i in items:
    t = i["title"] if (i.get("author") or {}).get("login") in ok else "（外部投稿者のためタイトル非表示）"
    print("#%d %s (%s)" % (i["number"], t, i["headRefName"]))
')
  [ -n "$prs" ] && echo "$prs" | sed 's/^/  /' || echo "  なし"

  section "open な issue（優先度順）"
  command -v python3 >/dev/null 2>&1 || echo "  （python3 が無いため issue 一覧を整形できません）"
  issues_json=$(g issue list --state open --limit 100 --json number,title,labels,author)
  issues=$(printf '%s' "$issues_json" | python3 -I -c '
import json, os, sys
try:
    items = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
trusted = set(os.environ["TRUSTED"].split(","))
rows = []
for i in items:
    ls = [l["name"] for l in i["labels"]]
    pr = next((l.split("/", 1)[1] for l in ls if l.startswith("priority/")), "?")
    tags = [l.split("/", 1)[1] for l in ls if l in ("status/needs-human", "status/blocked") or l.startswith("release/")]
    rel = next((l.split("/", 1)[1] for l in ls if l.startswith("release/")), "z")
    title = i["title"] if (i.get("author") or {}).get("login") in trusted else "（外部投稿者のためタイトル非表示）"
    rows.append((pr, 0 if rel == "v0.1" else 1, i["number"], title, ",".join(tags)))
# 優先度 → リリース（v0.1 を先）→ 番号の順
for pr, _, n, t, tags in sorted(rows):
    print("%s\t#%d\t%s\t%s" % (pr, n, t, tags))
')
  if [ -z "$issues" ]; then echo "  なし（または取得できません）"; else
    echo "$issues" | awk -F'\t' '{printf "  [%s] %s %s  (%s)\n",$1,$2,$3,$4}' | { if [ $brief -eq 1 ]; then head -12; else cat; fi; }
    human=$(echo "$issues" | grep -c 'needs-human' || true)
    echo "  → 人の作業が必要（needs-human）: ${human} 件。エージェントが進められるのは、それ以外の p0/p1 から"
  fi
  if [ "$branch" = "main" ] && [ -z "$dirty" ] && [ -z "$next" ]; then
    wt_branches=$(git worktree list --porcelain 2>/dev/null | sed -n 's|^branch refs/heads/||p')
    busy=$(printf '%s' "$prs_json" | WT_BRANCHES="$wt_branches" python3 -I -c '
import json, os, re, sys
try:
    prs = json.load(sys.stdin)
except ValueError:
    prs = []
branch_rx = re.compile(r"(?:^|/)(\d+)-")
ref_rx = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs?)\s+#(\d+)", re.I)
nums = set()
for b in [p.get("headRefName") or "" for p in prs] + os.environ.get("WT_BRANCHES", "").split("\n"):
    nums.update(branch_rx.findall(b))
for p in prs:
    nums.update(ref_rx.findall(p.get("body") or ""))
print(",".join(sorted(nums, key=int)))
' 2>/dev/null)
    open_prs=$(printf '%s' "$prs_json" | python3 -I -c 'import json,sys
try: print(len(json.load(sys.stdin)))
except ValueError: print(0)' 2>/dev/null)
    open_p0=$(printf '%s' "$issues_json" | python3 -I -c 'import json,sys
try: print(sum(1 for i in json.load(sys.stdin) if any(l["name"] == "priority/p0" for l in i["labels"])))
except (ValueError, KeyError, TypeError): print(0)' 2>/dev/null)
    main_ci=$(g run list --workflow CI --branch main --limit 20 --json headSha,status,conclusion \
      | python3 -I -c 'import json,sys
try: runs = [r for r in json.load(sys.stdin) if r.get("headSha") == sys.argv[1]]
except ValueError: runs = []
print("unknown" if not runs else (runs[0].get("conclusion") or runs[0].get("status") or "unknown"))' "$sha" 2>/dev/null)
    last_tag=$(git tag --merged HEAD --list 'v[0-9]*' --sort=-creatordate 2>/dev/null | head -1)
    last_tag_date=""; [ -n "$last_tag" ] && last_tag_date=$(git for-each-ref "refs/tags/$last_tag" --format='%(creatordate:short)')
    release=$(python3 -I scripts/release_plan.py due --changelog CHANGELOG.md --last-tag "$last_tag" --last-tag-date "$last_tag_date" \
      --today "${STATUS_TODAY:-$(date +%Y-%m-%d)}" --open-p0 "${open_p0:-0}" --main-ci "${main_ci:-unknown}" --open-prs "${open_prs:-0}" 2>/dev/null || echo "NOTDUE 判定できません")
    section "リリース（定期リリースの判定）"
    echo "  前回のタグ: ${last_tag:-なし}${last_tag_date:+（$last_tag_date）} / ${release}"
    case "$release" in
      DUE*) rel_ver=$(echo "$release" | cut -d' ' -f2)
        decide "リリース候補（${release#DUE }）→ ユーザーの指示を待たずに release skill を最後まで進める（release.sh prepare $rel_ver → 準備 PR → 独立レビュー → merge-pr.sh → release.sh tag $rel_ver）。タグの push だけをユーザーに依頼する。レビューの指摘があれば、対応案の合意までその PR を止め、ほかの作業は進める" ;;
    esac
    pre=""; [ "${open_prs:-0}" -gt 0 ] && pre="open な PR が ${open_prs} 件ある → 各 PR のレビュー・CI・マージを先に進める（resume の表）。並行して "
    plan=$(printf '%s' "$issues_json" | python3 -I scripts/parallel_plan.py --exclude "$busy" --trusted "$TRUSTED" 2>/dev/null || echo NONE)
    nums=$(echo "$plan" | cut -d' ' -f2- | sed 's/[0-9][0-9]*/#&/g')
    case "$plan" in
      PARALLEL*) decide "main がクリーン → ${pre}parallel-work で $nums を並列に着手する（issue ごとに worktree のサブエージェント。確認を求めずに進める）" ;;
      SINGLE*) decide "main がクリーン → ${pre}次の issue $nums に worktree で着手する（Agent の isolation: worktree か EnterWorktree。メインの作業ツリーは main のまま。related-issues.sh → implement-task）" ;;
      *) if [ "${open_prs:-0}" -gt 0 ]; then decide "着手できる新しい issue が無い（作業中を除く）→ open な PR ${open_prs} 件のレビュー・CI・マージを進める（resume の表）"
         else decide "着手できる issue が無い → 人の作業待ち（needs-human）の一覧を報告する。リリース準備（release skill）の確認"; fi ;;
    esac
  fi
fi

# ---- タスクと blockers ----
section "docs/tasks.md"
if [ -f docs/tasks.md ]; then
  total=$(grep -cE '^- \[[ x]\] T' docs/tasks.md || true); done_=$(grep -cE '^- \[x\] T' docs/tasks.md || true)
  echo "完了 ${done_} / ${total}"
  [ $brief -eq 1 ] || grep -E '^- \[ \] T' docs/tasks.md | head -5 | sed 's/^/  未完了: /'
fi
if [ -f docs/blockers.md ] && [ "$(grep -vE '^(#|\s*$|（なし）)' docs/blockers.md | wc -l | tr -d ' ')" -gt 0 ]; then
  section "docs/blockers.md（未解決のブロッカー）"
  grep -vE '^\s*$' docs/blockers.md | head -20 | sed 's/^/  /'
fi

# ---- 引き継ぎメモ ----
section "docs/handoff.md（引き継ぎメモ。鵜呑みにせず上の現実と照合する）"
if [ -f docs/handoff.md ]; then
  last=$(git log -1 --format=%h -- docs/handoff.md 2>/dev/null)
  if [ -n "$last" ]; then
    behind_commits=$(git rev-list --count "$last..HEAD" 2>/dev/null || echo 0)
    echo "最終更新: $(git log -1 --format=%cd --date=format:%Y-%m-%d\ %H:%M -- docs/handoff.md)（以降のコミット ${behind_commits} 件）"
    [ "$behind_commits" -gt 8 ] && echo "警告: 引き継ぎメモが古い可能性があります。現実（git log / PR / issue）を優先し、再開後に更新してください"
  fi
  if [ $brief -eq 1 ]; then sed -n '/^## 次の一手/,/^## /p' docs/handoff.md | sed '$d' | head -12; else sed 's/^/  /' docs/handoff.md | head -60; fi
else
  echo "  なし（docs/handoff.md を作成してください）"
fi

section "次にすべきこと"
if [ -n "$next" ]; then echo "  → $next"; else echo "  → 状況から自動判定できません。上の情報から判断してください（resume skill 参照）"; fi
echo
echo "（再開手順: .claude/skills/resume/SKILL.md）"
