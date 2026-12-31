#!/usr/bin/env python3
"""ユーザーへの通知・報告を、Discord のフォーラムチャンネルのスレッドに送る（開発プロセス用。アプリの機能ではない）。

  discord_notify.py send [--input <JSON ファイル>] [--dry-run]   … 書式に沿った通知を送る（既定は標準入力の JSON）
  discord_notify.py hook                                         … Claude Code のフックから呼ぶ（入力は標準入力の JSON）

JSON の項目: kind（判断が必要 / 承認のお願い / 停止 / 進捗 / 完了 / 報告）・summary（大見出しに出す 1 行の要約）・
what（何が起きたか。進捗では終わったこと）・changes（これから変わること）・next（次の予定）・ask（してほしいこと）・
options（選択肢のリスト）・recommend（推奨と理由）・if_ignored（放置した場合）・link（GitHub の URL）・
issue（issue の番号。整数）・title（issue の要約）。
1 行目は「# 【種類】要約」の大見出し、各項目は「##」の見出しにする。
1 つの issue の通知は 1 つのスレッドに送る。スレッド名は「#番号 要約」で、作るときの title を使う。
PR の通知は、対応する issue の番号で送る。issue を省いた通知とフックの通知は、共通のスレッドに送る。
設定は環境変数から読む。DISCORD_WEBHOOK_URL が環境変数に無ければ、メインの作業ツリー直下の .env も読む。
  DISCORD_WEBHOOK_URL      フォーラムチャンネルの Webhook の URL（必須）
  DISCORD_MENTION_USER_ID  通知のたびにメンションするユーザーの ID（任意）
URL は引数で受け取らず、出力にも例外にも含めない。
send は「判断が必要」「承認のお願い」「停止」を送ると通知 ID を表示する。
質問の本文にその ID を書くと、フックは通知済みと判断する（送ってから 24 時間以内に限る）。
記録はメインの作業ツリーの .git/harness-notify/ に置き、本文と URL は記録しない。
  records/  通知 ID・送信済みの印・フックの送信中の記録と失敗（24 時間を過ぎたものは消す）
  threads/  issue とスレッド ID の対応（自動では消さない）
終了コード: 0=送信した（フックでは送信の失敗も 0 とし、失敗を会話に表示する） 1=送らなかった・送れなかった 2=使い方の誤り
"""
import contextlib
import fcntl
import hashlib
import http.client
import json
import math
import os
import re
import secrets
import stat
import subprocess
import sys
import time

KEY = "DISCORD_WEBHOOK_URL"
MENTION_KEY = "DISCORD_MENTION_USER_ID"
HOST = "discord.com"
WEBHOOK_URL = re.compile(r"https://discord\.com/api/(?:v\d{1,2}/)?webhooks/(\d{15,21})/([A-Za-z0-9_-]{20,120})")
ENV_LINE = re.compile(r"\s*(?:export\s+)?([A-Z_]+)\s*=\s*(.*?)\s*")
SNOWFLAKE = re.compile(r"[0-9]{15,21}")
GITHUB_LINK = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+"
                         r"(?:/(?:issues|pull|commit|actions/runs|releases/tag)/[\w.-]+)?(?:#[\w-]+)?", re.ASCII)
FORBIDDEN = [
    (re.compile(r"```"), "コードブロック"),
    (re.compile(r"^(?:diff --git |@@ |\+\+\+ |--- )", re.M), "差分"),
    (re.compile(r"https?://", re.I), "link 以外の URL"),
    (re.compile(r"privacy-allow:"), "検査を除外する印"),
    (re.compile(r"^(?:[ \t]|[-*+>]|\d+[.)])*#{1,6}\s", re.M), "見出し"),
]
USER_AGENT = "DiscordBot (https://example.com, 1.0)"
CONTENT_MAX = 2000
MENTION_MAX = 32
THREAD_NAME_MAX = 100
SUMMARY_MAX = 80
FIELD_MAX = 400
FIELD_LINES_MAX = 5
OPTIONS_MAX = 5
INPUT_MAX = 64 * 1024
RESPONSE_MAX = 64 * 1024
TIMEOUT_SECONDS = 10
HOOK_TIMEOUT_SECONDS = 5
ATTEMPTS_MAX = 3
SEND_WAIT_MAX = 30
HOOK_WAIT_MAX = 3
LOCK_WAIT_MAX = 20
LOCK_INTERVAL = 0.2
COMMON_THREAD = ("common", "共通の通知（確認・入力待ちなど）")
THREAD_GONE_CODES = {10003, 160005}
ERROR_REASONS = {
    10015: "Webhook が無効。Discord で作り直して .env を更新する",
    50027: "Webhook が無効。Discord で作り直して .env を更新する",
    220003: "Webhook のチャンネルがフォーラムではない。フォーラムチャンネルの Webhook の URL を .env に設定する",
}
RECORD_KEEP_SECONDS = 24 * 60 * 60
SAME_PROMPT_SECONDS = 120
CLAIM_SECONDS = {"permission": SAME_PROMPT_SECONDS, "question": RECORD_KEEP_SECONDS}
OVERLAP_SECONDS = 5
SENDING_MAX_SECONDS = 90
UNEXPECTED = "想定外のエラーで送れなかった。.env の権限と文字コード（UTF-8）を確認する"
INTERRUPTED = "送信が終わったことを確認できない（制限時間で止められた可能性がある）"
NOTICE_ID = re.compile(r"N-[0-9a-f]{8}")
QUOTED_BLOCK = re.compile(r"```.*?(?:```|\Z)|^[ \t]*>[^\n]*$", re.M | re.S)
QUESTION = re.compile(r"？|\?(?=[\s*_()（）」』]|$)|(?:ますか|ですか|ませんか|ましょうか|でしょうか)(?=[。\s*_()（）」』]|$)|"
                      r"(?:選んで|決めて|教えて|知らせて|確認して|判断して|承認して|許可して|指示して|回答して|返信して)(?:ください|下さい)|"
                      r"(?:選んで|決めて|教えて|知らせて)(?=[。\s*_()（）」』]|$)|"
                      r"ご(?:確認|判断|承認|許可|回答|返信|指示|選択|検討|連絡)(?:ください|下さい)|"
                      r"お(?:選び|決め|知らせ|答え|聞かせ)(?:ください|下さい)|"
                      r"(?:確認|判断|承認|回答|返信|指示|選択)を?お願い", re.M)
NO_QUESTION = re.compile(r"^[ \t]*【質問なし】[ \t]*$", re.M)
SUPPRESS_EMBEDS = 1 << 2

TEXT_FIELDS = {"what": "何が起きたか", "changes": "これから変わること", "next": "次の予定", "ask": "してほしいこと",
               "recommend": "推奨", "if_ignored": "放置した場合"}
REQUIRED = {
    "判断が必要": ("summary", "what", "ask", "options", "recommend", "if_ignored", "link"),
    "承認のお願い": ("summary", "what", "ask", "options", "recommend", "if_ignored", "link"),
    "停止": ("summary", "what", "ask", "if_ignored", "link"),
    "進捗": ("summary", "what", "changes", "next", "link"),
    "完了": ("summary", "what", "link"),
    "報告": ("summary", "what", "link"),
}
REPLY_KINDS = ("判断が必要", "承認のお願い", "停止")

_CHOOSE = {"options": ["許可する", "拒否する"],
           "recommend": "この通知には操作の内容を載せていない。画面で目的と影響を読み、理由が分からなければ拒否する"}
_ANSWER = {"options": ["回答する", "取り消す"],
           "recommend": "この通知には質問の内容を載せていない。画面で内容を読んでから決める"}
_PERMISSION = dict(_CHOOSE, kind="承認のお願い", summary="Claude Code が操作の承認を待っている",
                   ask="Claude Code の確認画面で、許可か拒否を選ぶ", if_ignored="承認を待つ作業は止まったままになる")
_FILE_CHANGE = dict(_PERMISSION, summary="Claude Code がファイルの変更の承認を待っている（権限や検査に関わる境界ファイルの場合がある）",
                    recommend="画面の「実行内容」「影響」「第一承認者の評価」を読み、目的と合わなければ拒否する")
PERMISSION_NOTICES = {
    "Bash": dict(_PERMISSION, summary="Claude Code がコマンドの実行の承認を待っている"),
    "Edit": _FILE_CHANGE, "Write": _FILE_CHANGE, "MultiEdit": _FILE_CHANGE, "NotebookEdit": _FILE_CHANGE,
    "WebFetch": dict(_PERMISSION, summary="Claude Code が Web ページの読み取りの承認を待っている"),
    "ExitPlanMode": dict(_PERMISSION, summary="Claude Code が作業計画の承認を待っている",
                         recommend="画面で計画を読み、範囲と手順に問題が無ければ許可する"),
}
QUESTION_NOTICE = dict(_ANSWER, kind="判断が必要", summary="Claude Code が質問への回答を待っている",
                       ask="Claude Code の画面で質問を読み、回答する", if_ignored="回答があるまで作業は進まない")
NOTIFICATION_NOTICES = {
    "permission_prompt": _PERMISSION,
    "agent_needs_input": dict(_ANSWER, kind="判断が必要", summary="バックグラウンドの作業が入力を待っている",
                              ask="Claude Code の画面で、待っている作業を開いて回答する", if_ignored="その作業は止まったままになる"),
    "elicitation_dialog": dict(_ANSWER, kind="判断が必要", summary="外部ツール（MCP）が入力を求めている",
                               ask="Claude Code の画面で、求められた内容を確認して回答する", if_ignored="その操作は止まったままになる"),
    "elicitation_url_dialog": dict(_ANSWER, kind="判断が必要", summary="外部ツール（MCP）がブラウザーで URL を開くよう求めている",
                                   ask="Claude Code の画面で、開く先を確認して決める", if_ignored="その操作は止まったままになる"),
    "idle_prompt": {"kind": "停止", "summary": "Claude Code が応答を終え、次の入力を待っている",
                    "ask": "Claude Code の画面で、結果か質問を確認する", "if_ignored": "次の指示があるまで作業は進まない"},
    "agent_completed": {"kind": "完了", "summary": "バックグラウンドの作業が終わった（成功か失敗かは、この通知では分からない）",
                        "ask": "Claude Code の画面で結果を確認する"},
    "quota_auto_resume_stale": {"kind": "停止", "summary": "利用上限は解除されたが、作業は再開していない",
                                "ask": "Claude Code の画面で Enter を押して再開する", "if_ignored": "作業は止まったままになる"},
    "quota_auto_resume_disabled": {"kind": "停止", "summary": "利用上限の解除を待つ処理が終わり、作業は再開していない",
                                   "ask": "Claude Code の画面で状態を確認し、再開を指示する", "if_ignored": "作業は止まったままになる"},
}
SEND_FIRST = ("【通知の無い質問】応答にユーザーへの質問・依頼がありますが、Discord への通知を確認できません。"
              "`python3 -I scripts/discord_notify.py send --input <JSON ファイル>` で「判断が必要」か「承認のお願い」の通知を送り、"
              "表示された通知 ID（N-…）を添えて質問をもう一度書いてください。送信に失敗したら、失敗したことを本文に書いてください。"
              "ユーザーへの質問・依頼が無い場合は、「【質問なし】」とだけ書いた 1 行を入れて終えてください。")


class NotifyError(Exception):
    """送信しない・できない理由。本文や URL を含めない固定の文だけを持つ。"""


class ThreadGone(NotifyError):
    """送信先のスレッドが削除・ロックされていて、投稿できない。"""


class Records:
    """通知 ID・印・送信中の記録・失敗の記録。1 件を 1 ファイルにし、同時に動くフックどうしの競合を避ける。"""

    def __init__(self, root, clock=time.time):
        self.dir = os.path.join(root, ".git", "harness-notify", "records")
        self.clock = clock

    def _names(self, prefix):
        try:
            return sorted(n for n in os.listdir(self.dir) if n.startswith(prefix))
        except FileNotFoundError:
            return []

    def _write(self, name, text=""):
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        for old in self._names(""):
            if self._age(old) > RECORD_KEEP_SECONDS:
                self._remove(old)
        path = os.path.join(self.dir, name)
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
            fh.write(text)
        now = self.clock()
        os.utime(path, (now, now))

    def _age(self, name):
        try:
            return self.clock() - os.stat(os.path.join(self.dir, name)).st_mtime
        except FileNotFoundError:
            return math.inf

    def _remove(self, name):
        try:
            os.remove(os.path.join(self.dir, name))
        except FileNotFoundError:
            return False
        return True

    def new_id(self):
        """通知 ID を作って記録する。"""
        notice_id = "N-" + secrets.token_hex(4)
        self._write("id-" + notice_id)
        return notice_id

    def use_id(self, text):
        """本文に期限内の未使用の通知 ID があれば、使用済みにして True を返す。"""
        names = ["id-" + i for i in set(NOTICE_ID.findall(text))]
        return any([self._age(n) <= RECORD_KEEP_SECONDS and self._remove(n) for n in names])

    @contextlib.contextmanager
    def _lock(self):
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        with open(os.open(self.dir + ".lock", os.O_WRONLY | os.O_CREAT, 0o600), "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            yield

    def _owner(self, name):
        try:
            with open(os.path.join(self.dir, name), encoding="utf-8") as fh:
                return fh.read()
        except FileNotFoundError:
            return ""

    def claim(self, kind, session, first=False):
        """同じ対象の通知を 1 つのフックだけが送るように、送る前に印を付ける。

        Args:
            kind: 印の種類（permission / question）。
            session: セッションの ID。
            first: 確認画面や質問が出た時点のフックなら True。後から届く Notification なら False。
                True の場合、残っている印は前の対象のものとみなして付け直す。
                ただし、Notification が OVERLAP_SECONDS 以内に付けた印は、同じ対象のものとみなす。

        Returns:
            release に渡す文字列。別のフックが同じ対象を扱っていれば None。
        """
        name = "%s-%s" % (kind, _digest(session))
        with self._lock():
            age = self._age(name)
            if first and self._owner(name).startswith("late-") and age <= OVERLAP_SECONDS:
                self._remove(name)
                return None
            if not first and age <= CLAIM_SECONDS[kind]:
                return None
            token = ("first-" if first else "late-") + secrets.token_hex(4)
            self._write(name, token)
            return token

    def release(self, kind, session, token):
        """送信に失敗したときに、claim で付けた印を消す。別のフックが付け直した印は消さない。"""
        name = "%s-%s" % (kind, _digest(session))
        with self._lock():
            if self._owner(name) == token:
                self._remove(name)

    def mark(self, kind, session):
        """セッションに印（permission / question / ask / unsent）を付ける。"""
        with self._lock():
            self._write("%s-%s" % (kind, _digest(session)))

    def marked(self, kind, session, seconds=RECORD_KEEP_SECONDS):
        """指定の秒数以内に印が付いていれば True を返す。"""
        return self._age("%s-%s" % (kind, _digest(session))) <= seconds

    def clear(self, kind, session):
        """印を消し、消した場合に True を返す。"""
        return self._remove("%s-%s" % (kind, _digest(session)))

    def _add(self, kind, session, text=""):
        name = "%s-%s-%d-%s" % (kind, _digest(session), time.time_ns(), secrets.token_hex(2))
        self._write(name, text)
        return name

    def start_sending(self, session):
        """送信中の記録を置き、finish_sending に渡す名前を返す。"""
        return self._add("sending", session)

    def finish_sending(self, name):
        """送信中の記録を消す。"""
        self._remove(name)

    def add_failure(self, session, reason):
        """送信の失敗をセッションごとに記録する。理由は固定の文だけを渡す。"""
        self._add("fail", session, reason)

    def take_failures(self, session):
        """このセッションの失敗の理由を返し、記録を消す。途中で止まった送信も失敗に含める。

        送信中の記録は、SENDING_MAX_SECONDS を過ぎたものだけを途中で止まったと判断する。
        この秒数は、settings.json のフックの制限時間（60 秒）より長くする。
        """
        reasons = []
        for name in self._names("sending-%s-" % _digest(session)):
            if self._age(name) > SENDING_MAX_SECONDS and self._remove(name):
                reasons.append(INTERRUPTED)
        for name in self._names("fail-%s-" % _digest(session)):
            try:
                with open(os.path.join(self.dir, name), encoding="utf-8") as fh:
                    reasons.append(fh.read())
            except FileNotFoundError:
                continue
            self._remove(name)
        return reasons


class Threads:
    """issue とスレッド ID の対応。キー（issue-番号 か common）ごとに 1 ファイルを使い、自動では消さない。"""

    def __init__(self, root):
        self.dir = os.path.join(root, ".git", "harness-notify", "threads")

    def _path(self, key):
        return os.path.join(self.dir, key)

    def read(self, key):
        """保存したスレッド ID を返す。無い・壊れている場合は None を返す。"""
        try:
            with open(self._path(key), encoding="utf-8", errors="replace") as fh:
                value = fh.read(64)
        except FileNotFoundError:
            return None
        return value if SNOWFLAKE.fullmatch(value) else None

    def save(self, key, thread_id):
        """スレッド ID を保存する。lock の中で呼ぶ。"""
        tmp = self._path(key) + ".tmp"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
            fh.write(thread_id)
        os.replace(tmp, self._path(key))

    @contextlib.contextmanager
    def lock(self, key, sleep=time.sleep):
        """同じ issue のスレッドを 2 つ作らないように、作成を 1 つずつにする。"""
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        with open(os.open(self._path(key) + ".lock", os.O_WRONLY | os.O_CREAT, 0o600), "w") as fh:
            for _ in range(int(LOCK_WAIT_MAX / LOCK_INTERVAL)):
                try:
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    sleep(LOCK_INTERVAL)
            else:
                raise NotifyError("同じ issue のスレッドを作る別の処理が終わらない。時間をおいて送り直す")
            yield


def _digest(session):
    return hashlib.sha256(str(session).encode("utf-8", "replace")).hexdigest()[:16]


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise NotifyError("%s は空でない文字列にする" % label)
    value = "\n".join(value.strip().splitlines())
    if len(value) > FIELD_MAX or len(value.splitlines()) > FIELD_LINES_MAX:
        raise NotifyError("%s は %d 文字・%d 行以内に要約する" % (label, FIELD_MAX, FIELD_LINES_MAX))
    for rx, name in FORBIDDEN:
        if rx.search(value):
            raise NotifyError("%s に%sを含められない" % (label, name))
    return value


def render(notice, required=None):
    """通知の項目を検査し、Discord に送る本文を作る。

    Args:
        notice: 通知の項目の dict。
        required: 必須の項目名。省略すると種類ごとの既定を使う。

    Returns:
        Discord の content に入れる文字列。

    Raises:
        NotifyError: 項目の不足・形式の誤り・長さの超過。
    """
    if not isinstance(notice, dict):
        raise NotifyError("入力は JSON のオブジェクトにする")
    if set(notice) - set(TEXT_FIELDS) - {"kind", "summary", "options", "link", "issue", "title"}:
        raise NotifyError("入力に使えない項目がある")
    kind = notice.get("kind")
    if not isinstance(kind, str) or kind not in REQUIRED:
        raise NotifyError("kind は %s のどれかにする" % " / ".join(REQUIRED))
    missing = [k for k in (REQUIRED[kind] if required is None else required) if not notice.get(k)]
    if missing:
        raise NotifyError("%s の通知に必要な項目がない: %s" % (kind, "・".join(missing)))

    summary = _text(notice.get("summary"), "summary")
    if "\n" in summary or len(summary) > SUMMARY_MAX:
        raise NotifyError("summary は %d 文字以内の 1 行にする" % SUMMARY_MAX)
    options = notice.get("options")
    if options and (not isinstance(options, list) or not 2 <= len(options) <= OPTIONS_MAX):
        raise NotifyError("options は 2〜%d 件のリストにする" % OPTIONS_MAX)

    rows = ["# 【%s】%s" % (kind, summary)]
    for key, label in TEXT_FIELDS.items():
        if key == "what" and kind == "進捗":
            label = "終わったこと"
        if notice.get(key):
            rows += ["## " + label, _text(notice[key], label)]
        elif key == "ask":
            rows += ["## " + label, "なし"]
        if key == "ask" and options:
            rows.append("## 選択肢")
            rows += ["%d. %s" % (i, _text(o, "選択肢")) for i, o in enumerate(options, 1)]
    link = notice.get("link")
    if link:
        if not isinstance(link, str) or not GITHUB_LINK.fullmatch(link):
            raise NotifyError("link は https://github.com/ の issue・PR などの URL にする")
        rows += ["## 見る場所", link]
    content = "\n".join(rows)
    if len(content.encode("utf-16-le")) // 2 > CONTENT_MAX - MENTION_MAX:
        raise NotifyError("本文が %d 文字を超える。要約を短くする" % (CONTENT_MAX - MENTION_MAX))
    return content


def thread_of(notice):
    """通知の送信先のスレッドを、(対応表のキー, 新しく作るときの名前) で返す。

    Raises:
        NotifyError: issue・title の形式の誤り・長さの超過。
    """
    issue, title = notice.get("issue"), notice.get("title")
    if issue is None and title is None:
        return COMMON_THREAD
    if type(issue) is not int or not 0 < issue < 10 ** 9:
        raise NotifyError("issue は issue の番号（正の整数）にする")
    name = "#%d %s" % (issue, _text(title, "title"))
    if len(name.encode("utf-16-le")) // 2 > THREAD_NAME_MAX or len(name.splitlines()) != 1:
        raise NotifyError("title は、スレッド名（#番号 要約）が %d 文字以内の 1 行になる長さにする" % THREAD_NAME_MAX)
    return "issue-%d" % issue, name


def check_privacy(content, scanner=None):
    """check-privacy.sh text と同じ検査を通す。

    Args:
        content: 送信する本文の全文。
        scanner: 検査スクリプトのパス。省略すると同じディレクトリのものを使う。

    Raises:
        NotifyError: 検出した、または検査を実行できない。
    """
    scanner = scanner or os.path.join(os.path.dirname(os.path.abspath(__file__)), "privacy_scan.py")
    result = subprocess.run([sys.executable, "-I", scanner, "text"], input=content.encode("utf-8"),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    if result.returncode != 0:
        raise NotifyError("本文に個人情報・秘密らしきものがあるか、検査を実行できないため、送信しない")


def main_worktree(start):
    """メインの作業ツリーのルートを返す（worktree の中から実行しても同じ）。"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    result = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            cwd=start, env=env, capture_output=True, text=True, timeout=10)
    common = result.stdout.strip()
    if result.returncode != 0 or os.path.basename(common) != ".git":
        raise NotifyError("メインの作業ツリーを特定できない")
    return os.path.dirname(common)


def read_env_file(path):
    """本人だけが読める .env を読み、キーと値の dict を返す。

    Raises:
        NotifyError: ファイルが無い。本人以外も読めるなど、安全に読めない。
    """
    try:
        fh = open(path, encoding="utf-8")
    except FileNotFoundError:
        raise NotifyError(".env が無い（%s を設定する）" % KEY) from None
    with fh:
        st = os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode) or stat.S_IMODE(st.st_mode) & 0o077 or st.st_uid != os.getuid():
            raise NotifyError(".env を本人以外も読めるため送信しない（所有者を本人にし、chmod 600 を実行する）")
        found = [ENV_LINE.fullmatch(line) for line in fh.read(INPUT_MAX).splitlines()]
    return {m.group(1): m.group(2).strip("'\"") for m in found if m}


def read_settings(start, environ=None):
    """設定を読んで検査する。

    Args:
        start: リポジトリ（worktree を含む）の中のディレクトリ。
        environ: 環境変数。省略すると os.environ を使う。

    Returns:
        (discord.com に送るときのパス, メンションするユーザーの ID か空文字列) の組。

    Raises:
        NotifyError: 未設定、または形式の誤り。
    """
    values = dict(os.environ if environ is None else environ)
    if not values.get(KEY):
        values = {**read_env_file(os.path.join(main_worktree(start), ".env")), **{k: v for k, v in values.items() if v}}
    url, mention = values.get(KEY, "").strip(), values.get(MENTION_KEY, "").strip()
    if not url:
        raise NotifyError(".env に %s が無い" % KEY)
    m = WEBHOOK_URL.fullmatch(url)
    if not m:
        raise NotifyError("%s が https://discord.com の Webhook の URL の形ではない" % KEY)
    if mention and not SNOWFLAKE.fullmatch(mention):
        raise NotifyError("%s は Discord のユーザー ID（数字）にする" % MENTION_KEY)
    return "/api/v10/webhooks/%s/%s?wait=true" % m.groups(), mention


def https_post(path, body, timeout=TIMEOUT_SECONDS, connection=http.client.HTTPSConnection):
    """discord.com に 1 回だけ POST する。リダイレクトは追わない。

    Args:
        path: read_settings が返すパス（スレッドの指定を含む）。
        body: JSON のバイト列。
        timeout: 接続と応答を待つ秒数。
        connection: 接続を作るクラス（テストで差し替える）。

    Returns:
        (ステータス, Retry-After ヘッダー, 応答の本文) の組。
    """
    conn = connection(HOST, 443, timeout=timeout)
    try:
        conn.request("POST", path, body=body, headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
        res = conn.getresponse()
        return res.status, res.getheader("Retry-After"), res.read(RESPONSE_MAX)
    finally:
        conn.close()


def _json_object(body):
    try:
        data = json.loads(body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def retry_seconds(header, body):
    """429 の応答から待つ秒数を求める。分からなければ None を返す。"""
    found = []
    for value in (header, _json_object(body).get("retry_after")):
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(seconds) and seconds >= 0:
            found.append(seconds)
    return max(found) if found else None


def deliver(path, payload, post=https_post, sleep=time.sleep, wait_max=SEND_WAIT_MAX):
    """1 件を送る。429 のときだけ、合計 wait_max 秒まで待って送り直す。

    Args:
        path: read_settings が返すパス（スレッドの指定を含む）。
        payload: 検査済みの送信内容。
        post: 送信する関数（テストで差し替える）。
        sleep: 待つ関数（テストで差し替える）。
        wait_max: 待つ秒数の合計の上限。

    Returns:
        Discord が返したメッセージの dict。読めなければ空の dict。

    Raises:
        ThreadGone: 指定したスレッドに投稿できない。
        NotifyError: 送れなかった。URL や応答の本文は含めない。
    """
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    waited = 0.0
    for attempt in range(1, ATTEMPTS_MAX + 1):
        try:
            status, header, response = post(path, body)
        except TimeoutError:
            raise NotifyError("時間内に応答が無い。Discord に届いている場合があるため、確認してから送り直す") from None
        except Exception as e:
            raise NotifyError("Discord に接続できない（%s）" % type(e).__name__) from None
        if status in (200, 204):
            return _json_object(response)
        if status != 429:
            code = _json_object(response).get("code")
            code = code if isinstance(code, int) else 0
            if code in THREAD_GONE_CODES:
                raise ThreadGone("スレッドが削除・ロックされている")
            raise NotifyError("%s（HTTP %d・コード %d）" % (ERROR_REASONS.get(code, "Discord が受け付けなかった"), status, code))
        seconds = retry_seconds(header, response)
        if seconds is None or waited + seconds > wait_max or attempt == ATTEMPTS_MAX:
            break
        sleep(seconds)
        waited += seconds
    raise NotifyError("Discord の送信回数の制限（HTTP 429）で送れない。時間をおいて送り直す")


def publish(start, content, key, name, post=https_post, sleep=time.sleep, wait_max=SEND_WAIT_MAX, environ=None):
    """検査済みの本文を、キーに対応するスレッドに送る。スレッドが無い・使えないときは作る。

    Args:
        start: リポジトリの中のディレクトリ。
        content: 検査済みの本文。
        key: 対応表のキー。
        name: 新しく作るときのスレッド名（検査済み）。
        post: 送信する関数（テストで差し替える）。
        sleep: 待つ関数（テストで差し替える）。
        wait_max: 429 で待つ秒数の合計の上限。
        environ: 環境変数。省略すると os.environ を使う。

    Raises:
        NotifyError: 送れなかった、または応答が想定と違う。
    """
    path, mention = read_settings(start, environ)
    threads = Threads(main_worktree(start))
    payload = {"content": content, "allowed_mentions": {"parse": []}, "flags": SUPPRESS_EMBEDS}
    if mention:
        payload.update(content="%s\n<@%s>" % (content, mention), allowed_mentions={"users": [mention]})

    def reply(thread_id):
        try:
            message = deliver("%s&thread_id=%s" % (path, thread_id), payload, post, sleep, wait_max)
        except ThreadGone:
            return False
        if message.get("channel_id") != thread_id:
            raise NotifyError("Discord の応答が想定と違い、同じ issue のスレッドに届いたか確認できない")
        return True

    known = threads.read(key)
    if known and reply(known):
        return
    with threads.lock(key, sleep):
        current = threads.read(key)
        if current and current != known and reply(current):
            return
        message = deliver(path, dict(payload, thread_name=name), post, sleep, wait_max)
        thread_id = message.get("channel_id")
        if not isinstance(thread_id, str) or not SNOWFLAKE.fullmatch(thread_id) or thread_id != message.get("id"):
            raise NotifyError("Discord の応答が想定と違い、作ったスレッドの ID が分からない。次の通知は別のスレッドになる")
        threads.save(key, thread_id)


def hook_post(path, body):
    """フック用に、短い待ち時間で POST する。"""
    return https_post(path, body, HOOK_TIMEOUT_SECONDS)


def has_question(text):
    """応答に、ユーザーへの質問・依頼らしい文があれば True を返す。引用とコードブロックは除く。"""
    return bool(QUESTION.search(QUOTED_BLOCK.sub("", text)))


def says_no_question(text):
    """応答に「【質問なし】」だけの行があれば True を返す。引用とコードブロックは除く。"""
    return bool(NO_QUESTION.search(QUOTED_BLOCK.sub("", text)))


def _message(event, key):
    value = event.get(key)
    return value if isinstance(value, str) else ""


class Hook:
    """フックのイベント 1 件の処理。

    message・title・tool_input・last_assistant_message は判定だけに使い、外へ送らない。
    送るのは、イベントの種類ごとの固定の文だけにする。
    """

    def __init__(self, event, start, post=hook_post, sleep=time.sleep, environ=None, clock=time.time):
        self.event, self.start, self.post, self.sleep, self.environ = event, start, post, sleep, environ
        self.session = event.get("session_id", "")
        self.records = Records(main_worktree(start), clock)

    def notify(self, notice, kind=None, first=False):
        """固定の通知を送る。失敗は記録し、理由を返す。送った・送る必要が無い場合は None を返す。

        Args:
            notice: 通知の項目の dict。
            kind: 重複を防ぐ印の種類。省略すると必ず送る。
            first: Records.claim に渡す値。
        """
        token = self.records.claim(kind, self.session, first) if kind else None
        if kind and token is None:
            return None
        sending, reason = self.records.start_sending(self.session), None
        try:
            content = render(notice, required=("summary", "ask"))
            check_privacy(content)
            publish(self.start, content, *COMMON_THREAD, self.post, self.sleep, HOOK_WAIT_MAX, self.environ)
        except NotifyError as e:
            reason = str(e)
        except Exception:
            reason = UNEXPECTED
        if reason:
            self.records.add_failure(self.session, reason)
            if kind:
                self.records.release(kind, self.session, token)
        self.records.finish_sending(sending)
        return reason

    def run(self):
        """イベントを処理し、Claude Code に返す JSON の dict か None を返す。"""
        handler = {"Notification": self.on_notification, "PermissionRequest": self.on_permission,
                   "PreToolUse": self.on_ask, "Stop": self.on_stop, "UserPromptSubmit": self.on_prompt}.get(
                       _message(self.event, "hook_event_name"))
        return handler() if handler else None

    def on_notification(self):
        """Notification: 種類ごとの固定文を送る。同じ確認画面・質問を通知済みなら送らない。"""
        kind = _message(self.event, "notification_type")
        notice = NOTIFICATION_NOTICES.get(kind)
        if notice is None:
            return None
        if kind == "idle_prompt" and self.records.marked("ask", self.session, SAME_PROMPT_SECONDS):
            return None
        self.notify(notice, {"permission_prompt": "permission", "idle_prompt": "question"}.get(kind))
        return None

    def on_permission(self):
        """PermissionRequest: 確認画面が出る時点で送る。AskUserQuestion は PreToolUse で扱う。"""
        tool = _message(self.event, "tool_name")
        if tool == "AskUserQuestion":
            return None
        return _warn([self.notify(PERMISSION_NOTICES.get(tool, _PERMISSION), "permission", first=True)])

    def on_ask(self):
        """PreToolUse（AskUserQuestion）: 質問に通知 ID が無ければ固定文を送る。質問は止めない。

        同じ質問の入力待ちを送らないように ask の印を付ける。印は、応答の終了・次の入力・送信の失敗で消す。
        """
        if _message(self.event, "tool_name") != "AskUserQuestion":
            return None
        self.records.mark("ask", self.session)
        if self.records.use_id(json.dumps(self.event.get("tool_input"), ensure_ascii=False)):
            self.records.mark("permission", self.session)
            return None
        reason = self.notify(QUESTION_NOTICE, "permission", first=True)
        if reason:
            self.records.clear("ask", self.session)
        return _warn([reason])

    def on_stop(self):
        """Stop: 通知の無い質問を見つけたら 1 回だけ送信を促す。

        次の応答に通知 ID も「【質問なし】」の行も無ければ、質問が残っているとみなして固定文を送る。
        """
        text = _message(self.event, "last_assistant_message")
        notified = self.records.use_id(text)
        unsent = self.records.clear("unsent", self.session)
        self.records.clear("ask", self.session)
        if notified:
            self.records.mark("question", self.session)
        elif unsent and not says_no_question(text):
            self.notify(QUESTION_NOTICE, "question", first=True)
        else:
            self.records.clear("question", self.session)
            if not unsent and has_question(text):
                self.records.mark("unsent", self.session)
                return {"decision": "block", "reason": SEND_FIRST}
        return _warn(self.records.take_failures(self.session))

    def on_prompt(self):
        """UserPromptSubmit: 印を消し、まだ伝えていない送信の失敗をユーザーと Claude に伝える。"""
        for kind in ("question", "ask", "unsent"):
            self.records.clear(kind, self.session)
        out = _warn(self.records.take_failures(self.session))
        if out:
            out["hookSpecificOutput"] = {"hookEventName": "UserPromptSubmit",
                                         "additionalContext": out["systemMessage"] + " このことをユーザーに伝えてください。"}
        return out


def _warn(reasons):
    reasons = sorted({r for r in reasons if r})
    return {"systemMessage": "【Discord への通知に失敗】" + " / ".join(reasons)} if reasons else None


def run_send(raw, start, dry_run=False, post=https_post, sleep=time.sleep, environ=None):
    """JSON の通知を検査して送り、返事が要る種類（REPLY_KINDS）では通知 ID を返す。ほかの種類では None を返す。

    Args:
        raw: 入力の JSON。
        start: リポジトリの中のディレクトリ。
        dry_run: True なら URL を読まず、検査だけして None を返す。
        post: 送信する関数（テストで差し替える）。
        sleep: 待つ関数（テストで差し替える）。
        environ: 環境変数。省略すると os.environ を使う。

    Raises:
        NotifyError: 検査で止めた、または送れなかった。
    """
    if len(raw) > INPUT_MAX:
        raise NotifyError("入力が大きすぎる")
    try:
        notice = json.loads(raw)
    except ValueError:
        raise NotifyError("入力を JSON として読めない") from None
    content = render(notice)
    key, name = thread_of(notice)
    check_privacy(content + "\n" + name)
    if dry_run:
        return None
    publish(start, content, key, name, post, sleep, environ=environ)
    return Records(main_worktree(start)).new_id() if notice["kind"] in REPLY_KINDS else None


def parse_args(argv):
    """引数を (モード, 入力ファイル, dry_run) にする。誤りなら None を返す。"""
    if argv == ["hook"]:
        return "hook", None, False
    if not argv or argv[0] != "send":
        return None
    rest = argv[1:]
    dry_run = "--dry-run" in rest
    rest = [a for a in rest if a != "--dry-run"]
    if not rest:
        return "send", None, dry_run
    return ("send", rest[1], dry_run) if len(rest) == 2 and rest[0] == "--input" else None


def main(argv, stdin=None):
    """コマンドを実行して終了コードを返す。"""
    parsed = parse_args(argv)
    if parsed is None:
        print("使い方: discord_notify.py send [--input <JSON ファイル>] [--dry-run] | hook", file=sys.stderr)
        return 2
    mode, path, dry_run = parsed
    stdin = stdin or sys.stdin.buffer
    try:
        if mode == "hook":
            if os.environ.get("CI"):
                return 0
            event = json.loads(stdin.read())
            out = Hook(event, os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).run()
            if out:
                print(json.dumps(out, ensure_ascii=False))
            return 0
        if path:
            with open(path, "rb") as fh:
                raw = fh.read(INPUT_MAX + 1)
        else:
            raw = stdin.read(INPUT_MAX + 1)
        notice_id = run_send(raw, os.path.dirname(os.path.abspath(__file__)), dry_run)
    except NotifyError as e:
        print("NG: %s" % e, file=sys.stderr)
        return 1
    except Exception as e:
        print("NG: 処理に失敗したため送信しない（%s）" % type(e).__name__, file=sys.stderr)
        return 1
    if dry_run:
        print("検査 OK（送信していない）")
    else:
        print("Discord に送信した。" + ("通知 ID: %s（質問の本文に書く）" % notice_id if notice_id else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
