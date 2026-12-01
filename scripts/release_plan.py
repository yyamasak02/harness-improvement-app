#!/usr/bin/env python3
"""定期リリースの判定・Release ノートの概要節の生成・概要節の検査（#244）。

  due      … リリース候補かを判定する。出力（1 行）:
               DUE <次の版> <理由>   … release skill を最後まで進める
               NOTDUE <理由>         … まだリリースしない
             条件（すべて満たすとき DUE）: [Unreleased] が空でない／項目が MIN_ITEMS 件以上、または前回のタグから
             MIN_DAYS 日以上／open な p0 が無い／main の CI が成功／open な PR が無い。
             正式版（v0.1.0）は人の確認待ちのため、前回が rc なら次の rc 番号を提案する。
  overview … [Unreleased] と、前回のタグ以降の main のコミットの件名（標準入力）から「### 概要」節を作る。
  check    … 指定した版の節に、空でない「### 概要」節があるかを検査する（無ければ終了コード 1）。
使い方:
  python3 -I scripts/release_plan.py due --changelog CHANGELOG.md --last-tag v0.1.0-rc.3 --last-tag-date 2026-11-20 \
      --today 2026-12-01 --open-p0 0 --main-ci success --open-prs 0
  git log --format=%s v0.1.0-rc.3..HEAD | python3 -I scripts/release_plan.py overview --changelog CHANGELOG.md --since v0.1.0-rc.3
  python3 -I scripts/release_plan.py check --changelog CHANGELOG.md --version 0.1.0-rc.4
"""
import argparse
import datetime
import re
import sys

MIN_ITEMS = 5
MIN_DAYS = 7
OVERVIEW_HEADING = "### 概要"
DEV_PREFIX = re.compile(r"^(chore|refactor|test|ci)(\([^)]*\))?!?:\s*")
RELEASE_PREP = re.compile(r"のリリース準備")
VERSION_RX = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?$")


def section_lines(text, name):
    lines, on = [], False
    for line in text.splitlines():
        if line.startswith("## ["):
            if on:
                break
            on = line.startswith("## [%s]" % name)
            continue
        if on:
            lines.append(line)
    return lines


def unreleased_items(text):
    groups, current = [], None
    for line in section_lines(text, "Unreleased"):
        if line.startswith("### "):
            current = (line[4:].strip(), [])
            groups.append(current)
        elif line.startswith("- "):
            if current is None:
                current = ("その他", [])
                groups.append(current)
            current[1].append(line[2:].strip())
    return [(g, items) for g, items in groups if items]


def next_version(last_tag):
    m = VERSION_RX.match(last_tag or "")
    if not m:
        return "0.1.0-rc.1"
    major, minor, patch, rc = m.groups()
    if rc is not None:
        return "%s.%s.%s-rc.%d" % (major, minor, patch, int(rc) + 1)
    return "%s.%s.%d" % (major, minor, int(patch) + 1)


def days_between(start, end):
    try:
        return (datetime.date.fromisoformat(end) - datetime.date.fromisoformat(start)).days
    except ValueError:
        return None


def judge(text, last_tag, last_tag_date, today, open_p0, main_ci, open_prs):
    count = sum(len(items) for _, items in unreleased_items(text))
    if count == 0:
        return "NOTDUE [Unreleased] が空"
    days = days_between(last_tag_date, today) if last_tag_date else None
    if count < MIN_ITEMS and days is not None and days < MIN_DAYS:
        return "NOTDUE 項目 %d 件・前回のタグから %d 日（%d 件以上または %d 日以上でリリース）" % (count, days, MIN_ITEMS, MIN_DAYS)
    if open_p0 > 0:
        return "NOTDUE open な p0 が %d 件" % open_p0
    if main_ci != "success":
        return "NOTDUE main の CI が成功していない（%s）" % (main_ci or "不明")
    if open_prs > 0:
        return "NOTDUE open な PR が %d 件" % open_prs
    since = "前回のタグなし" if days is None else "前回のタグ %s から %d 日" % (last_tag, days)
    return "DUE %s 項目 %d 件・%s" % (next_version(last_tag), count, since)


def first_sentence(item):
    head = item.split("。", 1)[0].strip()
    return head or item.strip()


def dev_changes(subjects):
    out = []
    for s in subjects:
        s = s.strip()
        if DEV_PREFIX.match(s) and not RELEASE_PREP.search(s):
            out.append(DEV_PREFIX.sub("", s))
    return out


def overview(text, subjects, since, note=""):
    groups = unreleased_items(text)
    lines = [OVERVIEW_HEADING, ""]
    if groups:
        counts = "・".join("%s %d 件" % (g, len(items)) for g, items in groups)
        lines.append("利用者向けの改善（%s）:" % counts)
        for _, items in groups:
            lines.extend("- " + first_sentence(i) for i in items)
    else:
        lines.append("利用者向けの改善: %s" % (note or "なし"))
    dev = dev_changes(subjects)
    origin = "前回の %s 以降" % since if since else "これまで"
    lines.append("")
    lines.append("開発基盤の改善（%sにマージされた chore / refactor / test / ci の PR %d 件）:" % (origin, len(dev)))
    lines.extend(["- " + d for d in dev] or ["- なし"])
    return "\n".join(lines)


def has_overview(text, version):
    body, on = [], False
    for line in section_lines(text, version):
        if line.strip() == OVERVIEW_HEADING:
            on = True
            continue
        if on and line.startswith("### "):
            break
        if on and line.strip():
            body.append(line)
    return bool(body)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def main(argv):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("due")
    d.add_argument("--changelog", required=True)
    d.add_argument("--last-tag", default="")
    d.add_argument("--last-tag-date", default="")
    d.add_argument("--today", required=True)
    d.add_argument("--open-p0", type=int, default=0)
    d.add_argument("--main-ci", default="")
    d.add_argument("--open-prs", type=int, default=0)
    o = sub.add_parser("overview")
    o.add_argument("--changelog", required=True)
    o.add_argument("--since", default="")
    o.add_argument("--note", default="")
    c = sub.add_parser("check")
    c.add_argument("--changelog", required=True)
    c.add_argument("--version", required=True)
    a = p.parse_args(argv)
    text = read(a.changelog)
    if a.cmd == "due":
        print(judge(text, a.last_tag, a.last_tag_date, a.today, a.open_p0, a.main_ci, a.open_prs))
        return 0
    if a.cmd == "overview":
        print(overview(text, sys.stdin.read().splitlines(), a.since, a.note))
        return 0
    if has_overview(text, a.version):
        return 0
    print("CHANGELOG の %s の節に「%s」が無いか空です（release.sh prepare が作ります。改善点の要約を書いてください）" % (a.version, OVERVIEW_HEADING))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
