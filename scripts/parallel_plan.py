#!/usr/bin/env python3
"""open issue の一覧（gh issue list --json number,title,labels,author）から、次に着手する組を決める。

出力（1 行）:
  PARALLEL <N> <N> [<N>]  … parallel-work で worktree に分けて並列に進める組（2〜3 件）
  SINGLE <N>              … worktree で 1 件だけ進める（並列に出せる組が無い・境界ファイルを触る見込み）
  NONE                    … 着手できる issue が無い

規則（.claude/skills/parallel-work/SKILL.md と同じ）:
  - needs-human・blocked は除く（出力は番号だけ。タイトルは出さないので外部の投稿者の文言は流れない）
  - 優先度 → リリース（v0.1 を先）→ 番号の順に並べ、先頭から area ラベルが重ならないものを最大 3 件選ぶ
  - area ラベルの無い issue は重なりを判定できないので並列に出さない
  - --exclude の issue（open な PR・worktree で作業中）は候補にしない（二重着手の防止）
  - --trusted を渡したら、それ以外の投稿者の issue は並列に出さない（タイトルの語を避けて境界の判定をすり抜けられるため）
  - 境界ファイル（settings・security.md・agents・フック・検査/マージのスクリプト）を触る見込みの issue は並列に出さない。
    先頭がそうなら、それだけを SINGLE で示す（承認フローは人の確認が要るので直列）
使い方: gh issue list --json number,title,labels,author | python3 -I scripts/parallel_plan.py [--max N] [--exclude N,N] [--trusted a,b]
"""
import argparse
import json
import re
import sys

# タイトルから境界ファイルを触る見込みを判定する（見込みなので広めに取り、安全側＝直列に倒す）
BOUNDARY = re.compile(
    r"フック|hook|settings|権限|deny|allow|security\.md|承認|approval|agents?/|change-approver|code-reviewer"
    r"|gh-post|gh-read|check-privacy|privacy_scan|injection_scan|merge-pr|review-verdict|check-harness|check-approvals",
    re.I,
)
SKIP_STATUS = {"status/needs-human", "status/blocked"}


def plan(items, max_n=3, exclude=frozenset(), trusted=None):
    rows = []
    for i in items:
        labels = {l["name"] for l in i.get("labels") or []}
        if labels & SKIP_STATUS or i["number"] in exclude:
            continue
        pr = next((l.split("/", 1)[1] for l in labels if l.startswith("priority/")), "p9")
        rel = next((l.split("/", 1)[1] for l in labels if l.startswith("release/")), "z")
        areas = {l for l in labels if l.startswith("area/")}
        serial = bool(BOUNDARY.search(i.get("title") or ""))
        if trusted is not None and (i.get("author") or {}).get("login") not in trusted:
            serial = True
        rows.append((pr, 0 if rel == "v0.1" else 1, i["number"], areas, serial))
    if not rows:
        return "NONE"
    rows.sort(key=lambda r: r[:3])
    first = rows[0]
    if first[4] or not first[3]:
        return "SINGLE %d" % first[2]
    picked, used = [first[2]], set(first[3])
    for _, _, n, areas, serial in rows[1:]:
        if len(picked) >= max_n:
            break
        if serial or not areas or areas & used:
            continue
        picked.append(n)
        used |= areas
    if len(picked) == 1:
        return "SINGLE %d" % picked[0]
    return "PARALLEL " + " ".join(str(n) for n in picked)


def _positive(v):
    n = int(v)
    if n < 1:
        raise ValueError(v)
    return n


def _numbers(v):
    return frozenset(int(x) for x in v.split(",") if x.strip())


def main():
    ap = argparse.ArgumentParser(description="次に着手する issue の組を決める")
    ap.add_argument("--max", type=_positive, default=3, help="並列の上限（1 以上）")
    ap.add_argument("--exclude", type=_numbers, default=frozenset(), help="作業中の issue 番号（カンマ区切り）")
    ap.add_argument("--trusted", default=None, help="信頼する投稿者（カンマ区切り）。それ以外の issue は並列に出さない")
    args = ap.parse_args()
    trusted = None if args.trusted is None else set(filter(None, args.trusted.split(",")))
    try:
        items = json.load(sys.stdin)
    except ValueError:
        print("NONE")
        return
    print(plan(items, args.max, args.exclude, trusted))


if __name__ == "__main__":
    main()
