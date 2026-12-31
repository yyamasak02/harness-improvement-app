#!/usr/bin/env python3
"""discord_notify.py のテスト。送信は差し替え、実際の通信をしない。実際の .env は読まない。"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.environ.get("DISCORD_NOTIFY_SCRIPT") or os.path.join(HERE, "discord_notify.py")
_spec = importlib.util.spec_from_file_location("discord_notify", SCRIPT)
N = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(N)

TOKEN = "DUMMY" + "aB3_-" * 12
WEBHOOK_ID = "1" * 18
URL = "https://disc" + "ord.com/api/webhooks/" + WEBHOOK_ID + "/" + TOKEN
PHONE = "03-" + "1234" + "-5678"
LINK = "https://github.com/demo/app/issues/1"
ENV = {N.KEY: URL}


def notice(**changes):
    """全項目がそろった通知を作る。値が None の項目は除く。"""
    base = {"kind": "判断が必要", "summary": "設定の案を選ぶ", "what": "設定の変更に承認が要る", "ask": "案を選ぶ",
            "options": ["案 A", "案 B"], "recommend": "案 A（戻しやすい）", "if_ignored": "作業が止まる", "link": LINK,
            "issue": 1, "title": "設定の変更"}
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


def progress(**changes):
    """進捗の通知を作る。値が None の項目は除く。"""
    base = {"kind": "進捗", "what": "レビューで承認された", "changes": "指摘を同意の後に直す", "next": "1. CI を確認する\n2. マージする",
            "ask": None, "options": None, "recommend": None, "if_ignored": None}
    return notice(**{**base, **changes})


class FakePost:
    """応答を順に返し、送信の内容を記録する。"""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, path, body):
        self.calls.append((path, json.loads(body)))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class FakeForum:
    """フォーラムチャンネルの Webhook の代わり。スレッドを作り、投稿先を記録する。"""

    def __init__(self, delay=0):
        self.threads, self.calls, self.delay = {}, [], delay

    def __call__(self, path, body):
        payload = json.loads(body)
        self.calls.append((path, payload))
        thread_id = path.partition("&thread_id=")[2]
        message_id = str(10 ** 17 + len(self.calls))
        if thread_id:
            if thread_id not in self.threads:
                return 404, None, b'{"code": 10003}'
        else:
            time.sleep(self.delay)
            thread_id = message_id
            self.threads[thread_id] = payload["thread_name"]
        return 200, None, json.dumps({"id": message_id, "channel_id": thread_id}).encode()


class FakeConnection:
    """HTTPSConnection の代わり。307 を返す。"""

    made = []

    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout, self.requests = host, port, timeout, []
        FakeConnection.made.append(self)

    def request(self, method, path, body, headers):
        self.requests.append((method, path, headers))

    def getresponse(self):
        return mock.Mock(status=307, getheader=lambda name: None, read=lambda n: b"")

    def close(self):
        pass


class RenderTest(unittest.TestCase):
    def test_all_fields(self):
        self.assertEqual(N.render(notice()).split("\n"), [
            "# 【判断が必要】設定の案を選ぶ", "## 何が起きたか", "設定の変更に承認が要る", "## してほしいこと", "案を選ぶ",
            "## 選択肢", "1. 案 A", "2. 案 B", "## 推奨", "案 A（戻しやすい）", "## 放置した場合", "作業が止まる",
            "## 見る場所", LINK])

    def test_progress(self):
        self.assertEqual(N.render(progress()).split("\n"), [
            "# 【進捗】設定の案を選ぶ", "## 終わったこと", "レビューで承認された", "## これから変わること", "指摘を同意の後に直す",
            "## 次の予定", "1. CI を確認する", "2. マージする", "## してほしいこと", "なし", "## 見る場所", LINK])
        for key in ("summary", "what", "changes", "next", "link"):
            with self.subTest(key), self.assertRaises(N.NotifyError):
                N.render(progress(**{key: None}))

    def test_approval_request_needs_same_items_as_decision(self):
        self.assertEqual(N.REQUIRED["承認のお願い"], N.REQUIRED["判断が必要"])
        self.assertTrue(N.render(notice(kind="承認のお願い")).startswith("# 【承認のお願い】設定の案を選ぶ\n"))

    def test_every_kind_has_heading(self):
        for kind in N.REQUIRED:
            with self.subTest(kind):
                text = N.render(notice(kind=kind, changes="なし", next="なし"))
                self.assertTrue(text.startswith("# 【%s】設定の案を選ぶ\n## " % kind))

    def test_report_without_ask_says_none(self):
        self.assertIn("## してほしいこと\nなし", N.render(notice(kind="報告", ask=None)))

    def test_headings_cannot_be_injected(self):
        for value in ("# 偽", "本文\n## 偽", "本文\n  ### 偽", "- # 偽", "> # 偽", "1. ## 偽", "-# 偽", "本文\r# 偽", "本文\u2028# 偽"):
            for key in ("what", "ask", "recommend", "if_ignored", "changes", "next"):
                with self.subTest("%s %r" % (key, value)), self.assertRaisesRegex(N.NotifyError, "見出し"):
                    N.render(notice(**{key: value}))
            with self.subTest("選択肢 %r" % value), self.assertRaises(N.NotifyError):
                N.render(notice(options=["案 A", value]))
        self.assertIn("\n#312 を直した\n- 一覧", N.render(notice(what="#312 を直した\n- 一覧")))

    def test_rejects(self):
        cases = {
            "種類が不正": notice(kind="その他"),
            "種類が文字列でない": notice(kind=["報告"]),
            "要約が無い": notice(summary=None),
            "要約が 2 行": notice(summary="a\nb"),
            "要約が長い": notice(summary="あ" * (N.SUMMARY_MAX + 1)),
            "推奨が無い": notice(recommend=None),
            "リンクが無い": notice(link=None),
            "選択肢が 1 件": notice(options=["案 A"]),
            "選択肢が文字列": notice(options="案 A"),
            "知らない項目": notice(log="x"),
            "項目が長い": notice(what="あ" * (N.FIELD_MAX + 1)),
            "行が多い": notice(what="\n".join("abcdef")),
            "全体が長い": notice(what="あ" * 400, ask="い" * 400, options=["う" * 300] * 5),
            "コードブロック": notice(what="```x```"),
            "差分": notice(what="変更\n@@ -1 +1 @@"),
            "別の URL": notice(what="see http" + "s://example.com"),
            "検査の除外の印": notice(what="x privacy-allow: 理由"),
            "GitHub 以外のリンク": notice(link="https://github.com.example.com/a/b"),
            "クエリ付きのリンク": notice(link=LINK + "?x=1"),
            "改行付きのリンク": notice(link=LINK + "\nx"),
            "オブジェクトでない": ["x"],
        }
        for name, value in cases.items():
            with self.subTest(name), self.assertRaises(N.NotifyError):
                N.render(value)


    def test_thread(self):
        self.assertEqual(N.thread_of(notice()), ("issue-1", "#1 設定の変更"))
        self.assertEqual(N.thread_of(notice(issue=None, title=None)), N.COMMON_THREAD)
        for bad in ({"issue": "1"}, {"issue": 0}, {"issue": True}, {"issue": None}, {"title": None}, {"title": "あ" * 98},
                    {"title": "a\nb"}, {"title": "http" + "s://example.com"}):
            with self.subTest(str(bad)), self.assertRaises(N.NotifyError):
                N.thread_of(notice(**bad))


class RepoCase(unittest.TestCase):
    """一時的なリポジトリを使うテストの共通部分。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.join(os.path.realpath(tmp.name), "repo")
        os.mkdir(self.root)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.git = lambda *a: subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                                             check=True, capture_output=True, env=env)
        self.git("init", "-q", "-b", "main")


class SettingsTest(RepoCase):
    def write_env(self, text, mode=0o600):
        """ダミーの .env を作る。"""
        path = os.path.join(self.root, ".env")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(path, mode)

    def test_reads_env_file_formats(self):
        want = "/api/v10/webhooks/%s/%s?wait=true" % (WEBHOOK_ID, TOKEN)
        for text in ("%s=%s\n", "A=1\nexport %s='%s'\n", '%s = "%s"\n'):
            with self.subTest(text):
                self.write_env(text % (N.KEY, URL))
                self.assertEqual(N.read_settings(self.root, {}), (want, ""))

    def test_worktree_uses_main_env(self):
        self.write_env("%s=%s\n" % (N.KEY, URL))
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        wt = os.path.join(os.path.dirname(self.root), "wt")
        self.git("worktree", "add", "-q", wt)
        self.assertIn(TOKEN, N.read_settings(wt, {})[0])

    def test_environment_variable_wins(self):
        self.write_env("%s=broken\n" % N.KEY)
        self.assertIn(TOKEN, N.read_settings(self.root, ENV)[0])

    def test_mention(self):
        self.write_env("%s=%s\n%s=%s\n" % (N.KEY, URL, N.MENTION_KEY, WEBHOOK_ID))
        self.assertEqual(N.read_settings(self.root, {})[1], WEBHOOK_ID)
        with self.assertRaisesRegex(N.NotifyError, N.MENTION_KEY):
            N.read_settings(self.root, {**ENV, N.MENTION_KEY: "@everyone"})

    def test_rejects_readable_by_others(self):
        for mode in (0o640, 0o604, 0o644, 0o660):
            with self.subTest(oct(mode)):
                self.write_env("%s=%s\n" % (N.KEY, URL), mode)
                with self.assertRaisesRegex(N.NotifyError, "chmod 600"):
                    N.read_settings(self.root, {})

    def test_missing_file_or_key(self):
        with self.assertRaises(N.NotifyError):
            N.read_settings(self.root, {})
        self.write_env("OTHER=1\n%s=\n" % N.KEY)
        with self.assertRaises(N.NotifyError):
            N.read_settings(self.root, {})

    def test_destination_is_fixed(self):
        bad = [URL.replace("https", "http", 1), URL.replace("discord.com", "discord.com.example.com"),
               URL.replace("discord.com", "discord.com:8443"), URL.replace("discord.com", "ptb.discord.com"),
               URL.replace("https://", "https://a@"), URL + "/slack", URL + "?x=1", URL.replace("/api/", "/x/../api/")]
        for value in bad:
            with self.subTest(value[:30]), self.assertRaises(N.NotifyError) as e:
                N.read_settings(self.root, {N.KEY: value})
            self.assertNotIn(TOKEN, str(e.exception))


class DeliverTest(unittest.TestCase):
    def deliver(self, *responses, **kw):
        """応答を差し替えて送り、(FakePost, 待った秒数) を返す。"""
        post, slept = FakePost(*responses), []
        N.deliver("/p/" + TOKEN, {"content": "本文"}, post, slept.append, **kw)
        return post, slept

    def test_retries_after_429(self):
        post, slept = self.deliver((429, "2", b'{"retry_after": 2.5}'), (204, None, b""))
        self.assertEqual((len(post.calls), slept), (2, [2.5]))

    def test_failures(self):
        limited = (429, "1", b"")
        cases = {
            "待つ時間が長い": ([(429, "65", b"")], 1),
            "待つ時間が不明": ([(429, None, b"<html>")], 1),
            "待つ時間が不正": ([(429, "nan", b'{"retry_after": -1}')], 1),
            "429 が続く": ([limited] * 5, N.ATTEMPTS_MAX),
            "無効な Webhook": ([(404, None, b'{"code": 10015}')], 1),
            "本文の無い 404": ([(404, None, b"")], 1),
            "リダイレクト": ([(302, None, b"")], 1),
            "サーバーのエラー": ([(500, None, b"")], 1),
            "タイムアウト": ([TimeoutError(URL)], 1),
            "接続の失敗": ([OSError(URL)], 1),
        }
        for name, (responses, calls) in cases.items():
            with self.subTest(name):
                post = FakePost(*responses)
                with self.assertRaises(N.NotifyError) as e:
                    N.deliver("/p/" + TOKEN, {"content": "本文"}, post, lambda s: None)
                self.assertEqual(len(post.calls), calls)
                self.assertNotIn(TOKEN, str(e.exception))
                self.assertTrue(e.exception.__cause__ is None and (e.exception.__context__ is None or e.exception.__suppress_context__))

    def test_https_post_fixed_host_and_no_redirect(self):
        FakeConnection.made.clear()
        status, _, _ = N.https_post("/p", b"{}", connection=FakeConnection)
        conn, = FakeConnection.made
        self.assertEqual((status, conn.host, conn.port, len(conn.requests)), (307, "discord.com", 443, 1))
        self.assertGreater(conn.timeout, 0)
        self.assertTrue(conn.requests[0][2]["User-Agent"].startswith("DiscordBot ("))


class SendTest(RepoCase):
    def send(self, post, environ=ENV, **changes):
        """通知を 1 件送り、通知 ID を返す。"""
        return N.run_send(json.dumps(notice(**changes)), self.root, post=post, environ=environ)

    def test_send_returns_recorded_id(self):
        post = FakeForum()
        notice_id = self.send(post)
        self.assertIn("設定の変更", post.calls[0][1]["content"])
        records = N.Records(self.root)
        self.assertTrue(records.use_id("質問（%s）" % notice_id))
        self.assertFalse(records.use_id("質問（%s）" % notice_id))

    def test_only_kinds_that_need_reply_return_id(self):
        for kind in N.REQUIRED:
            with self.subTest(kind):
                notice_id = self.send(FakeForum(), kind=kind, changes="なし", next="なし", issue=None, title=None)
                self.assertEqual(notice_id is not None, kind in ("判断が必要", "承認のお願い", "停止"))
        self.assertEqual(len(N.Records(self.root)._names("id-")), 3)

    def test_expired_id_is_rejected(self):
        now = 1_800_000_000.0
        records = N.Records(self.root, lambda: now)
        fresh, old = records.new_id(), records.new_id()
        now += N.RECORD_KEEP_SECONDS
        self.assertTrue(records.use_id(fresh))
        now += 1
        self.assertFalse(records.use_id(old))

    def test_one_thread_per_issue(self):
        post = FakeForum()
        self.send(post)
        self.send(post, title="別の要約")
        self.send(post, issue=2, title="別の件")
        self.send(post, issue=None, title=None)
        self.assertEqual(list(post.threads.values()), ["#1 設定の変更", "#2 別の件", N.COMMON_THREAD[1]])
        self.assertNotIn("thread_name", post.calls[1][1])
        self.assertIn("&thread_id=" + list(post.threads)[0], post.calls[1][0])

    def test_thread_outlives_records(self):
        post = FakeForum()
        self.send(post)
        N.Records(self.root, lambda: time.time() + 10 * N.RECORD_KEEP_SECONDS).new_id()
        self.send(post)
        self.assertEqual(len(post.threads), 1)

    def test_deleted_thread_is_recreated(self):
        post = FakeForum()
        self.send(post)
        post.threads.clear()
        self.send(post)
        self.send(post)
        self.assertEqual((len(post.threads), len(post.calls)), (1, 4))

    def test_broken_or_missing_map_makes_new_thread(self):
        post = FakeForum()
        self.send(post)
        path = os.path.join(self.root, ".git", "harness-notify", "threads", "issue-1")
        for broken in (b"", b"\xff\xfe", b"123", b"1" * 18 + b"&x=1"):
            with self.subTest(str(broken)):
                with open(path, "wb") as fh:
                    fh.write(broken)
                made = len(post.threads)
                self.send(post)
                self.send(post)
                self.assertEqual(len(post.threads), made + 1)
        os.remove(path)
        self.send(post)
        self.assertEqual(N.Threads(self.root).read("issue-1"), list(post.threads)[-1])

    def test_worktree_shares_map(self):
        self.git("commit", "-q", "--allow-empty", "-m", "base")
        wt = os.path.join(os.path.dirname(self.root), "wt")
        self.git("worktree", "add", "-q", wt)
        post = FakeForum()
        for start in (self.root, wt):
            N.run_send(json.dumps(notice()), start, post=post, environ=ENV)
        self.assertEqual((len(post.threads), len(post.calls)), (1, 2))

    def test_concurrent_sends_make_one_thread(self):
        post, errors = FakeForum(delay=0.3), []

        def work():
            try:
                self.send(post)
            except Exception as e:
                errors.append(e)
        workers = [threading.Thread(target=work) for _ in range(4)]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        self.assertEqual((errors, len(post.threads), len(post.calls)), ([], 1, 4))

    def test_lock_wait_is_limited(self):
        threads = N.Threads(self.root)
        with threads.lock("issue-1"), self.assertRaises(N.NotifyError):
            with threads.lock("issue-1", lambda s: None):
                self.fail("2 つ目のロックを取れてしまう")

    def test_unexpected_responses_fail(self):
        a, b = str(10 ** 17), str(10 ** 17 + 1)
        for body in ({}, {"id": a}, {"id": a, "channel_id": b}, {"id": 1, "channel_id": 1}, {"id": "../x", "channel_id": "../x"}):
            with self.subTest(str(body)):
                with self.assertRaisesRegex(N.NotifyError, "応答が想定と違い"):
                    self.send(FakePost((200, None, json.dumps(body).encode())))
                self.assertIsNone(N.Threads(self.root).read("issue-1"))
        self.send(FakeForum())
        with self.assertRaisesRegex(N.NotifyError, "応答が想定と違い"):
            self.send(FakePost((200, None, json.dumps({"id": a, "channel_id": a}).encode())))

    def test_text_channel_error_tells_cause(self):
        with self.assertRaisesRegex(N.NotifyError, "フォーラムではない"):
            self.send(FakePost((400, None, b'{"code": 220003}')))

    def test_mentions(self):
        post = FakeForum()
        self.send(post)
        self.send(post, {**ENV, N.MENTION_KEY: WEBHOOK_ID})
        self.assertEqual([c[1]["allowed_mentions"] for c in post.calls], [{"parse": []}, {"users": [WEBHOOK_ID]}])
        self.assertEqual([c[1]["content"] for c in post.calls], [N.render(notice()), N.render(notice()) + "\n<@%s>" % WEBHOOK_ID])
        self.send(post, what="@everyone <@%s>" % ("2" * 18))
        self.assertEqual(post.calls[2][1]["allowed_mentions"], {"parse": []})

    def test_privacy_hit_is_not_sent(self):
        for field in ("summary", "what", "changes", "next", "ask", "recommend", "if_ignored", "title"):
            with self.subTest(field):
                post = FakePost()
                with self.assertRaises(N.NotifyError) as e:
                    N.run_send(json.dumps(notice(**{field: "連絡先 " + PHONE})), self.root, post=post, environ=ENV)
                self.assertEqual(post.calls, [])
                self.assertNotIn(PHONE, str(e.exception))

    def test_missing_scanner_is_not_ok(self):
        with self.assertRaises(N.NotifyError):
            N.check_privacy("本文", os.path.join(HERE, "no_such_scan.py"))


class HookTest(RepoCase):
    SECRET = "作業名と会話の内容"

    def setUp(self):
        super().setUp()
        self.now = time.time()
        self.forum = FakeForum()

    def fire(self, name, post=None, environ=ENV, **fields):
        """イベントを処理し、(戻り値, 送った本文のリスト) を返す。"""
        post = post or self.forum
        before = len(post.calls)
        event = dict({"hook_event_name": name, "session_id": "s1", "cwd": self.SECRET, "transcript_path": self.SECRET,
                      "message": self.SECRET, "title": self.SECRET}, **fields)
        out = N.Hook(event, self.root, post, lambda s: None, environ, lambda: self.now).run()
        sent = [body["content"] for _, body in post.calls[before:]]
        self.assertNotIn(self.SECRET, json.dumps([sent, out], ensure_ascii=False))
        return out, sent

    def test_every_notification_type_sends_fixed_text(self):
        for kind in N.NOTIFICATION_NOTICES:
            with self.subTest(kind):
                want = N.render(N.NOTIFICATION_NOTICES[kind], ("summary", "ask"))
                self.assertEqual(self.fire("Notification", notification_type=kind)[1], [want])
                self.assertEqual(want.startswith("# 【承認のお願い】"), kind == "permission_prompt")

    def test_hook_notices_share_one_thread(self):
        self.assertEqual(len(self.fire("PermissionRequest", tool_name="Bash")[1]), 1)
        self.assertEqual(len(self.fire("Notification", notification_type="idle_prompt", session_id="s2")[1]), 1)
        self.assertEqual(list(self.forum.threads.values()), [N.COMMON_THREAD[1]])
        thread_id, = self.forum.threads
        self.assertEqual(self.forum.calls[0][1]["thread_name"], N.COMMON_THREAD[1])
        self.assertTrue(self.forum.calls[1][0].endswith("&thread_id=" + thread_id))

    def test_ignores_other_events(self):
        for fields in ({"notification_type": "auth_success"}, {"notification_type": ["x"]}, {}):
            self.assertEqual(self.fire("Notification", **fields), (None, []))
        self.assertEqual(self.fire("PostToolUse"), (None, []))
        self.assertEqual(self.fire("PreToolUse", tool_name="Bash"), (None, []))

    def test_permission_request_sends_once_per_prompt(self):
        for tool in list(N.PERMISSION_NOTICES) + ["mcp__x__" + self.SECRET]:
            with self.subTest(tool):
                out, sent = self.fire("PermissionRequest", tool_name=tool, tool_input={"command": self.SECRET})
                want = N.render(N.PERMISSION_NOTICES.get(tool, N.NOTIFICATION_NOTICES["permission_prompt"]), ("summary", "ask"))
                self.assertEqual((out, sent), (None, [want]))
                self.assertTrue(want.startswith("# 【承認のお願い】"))
        self.now += 6
        self.assertEqual(self.fire("Notification", notification_type="permission_prompt")[1], [])
        self.assertEqual(len(self.fire("Notification", notification_type="permission_prompt", session_id="s2")[1]), 1)
        self.now += N.SAME_PROMPT_SECONDS
        self.assertEqual(len(self.fire("Notification", notification_type="permission_prompt")[1]), 1)

    def test_overlapping_hooks_send_once(self):
        prompt = ("PermissionRequest", {"tool_name": "Bash"})
        ask = ("PreToolUse", {"tool_name": "AskUserQuestion", "tool_input": {}})
        self.fire("Notification", notification_type="agent_completed")
        for n, (name, fields) in enumerate([prompt, ask] * 5):
            session, before = "overlap%d" % n, len(self.forum.calls)
            barrier, errors = threading.Barrier(2), []

            def work(event, more):
                try:
                    barrier.wait()
                    N.Hook({"hook_event_name": event, "session_id": session, **more}, self.root, self.forum,
                           lambda s: None, ENV, lambda: self.now).run()
                except Exception as e:
                    errors.append(e)
            workers = [threading.Thread(target=work, args=a) for a in
                       ((name, fields), ("Notification", {"notification_type": "permission_prompt"}))]
            for w in workers:
                w.start()
            for w in workers:
                w.join()
            self.assertEqual((errors, len(self.forum.calls) - before), ([], 1))

    def test_claim_succeeds_once(self):
        got = []
        barrier = threading.Barrier(8)

        def work():
            barrier.wait()
            got.append(N.Records(self.root, lambda: self.now).claim("permission", "s1"))
        workers = [threading.Thread(target=work) for _ in range(8)]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        self.assertEqual(len([g for g in got if g]), 1)

    def test_mark_is_set_before_sending(self):
        def post(path, body):
            self.assertEqual(self.fire("Notification", notification_type="permission_prompt")[1], [])
            return self.forum(path, body)
        post.calls = []
        self.fire("Notification", notification_type="agent_completed")
        self.assertIsNone(self.fire("PermissionRequest", post, tool_name="Bash")[0])
        self.assertEqual(len(self.forum.calls), 2)

    def test_failed_send_releases_mark(self):
        for name, fields, late in (("PermissionRequest", {"tool_name": "Bash"}, "permission_prompt"),
                                   ("PreToolUse", {"tool_name": "AskUserQuestion", "tool_input": {}}, "idle_prompt")):
            with self.subTest(name):
                self.now += N.OVERLAP_SECONDS + 1
                self.fire(name, FakePost((500, None, b"")), **fields)
                self.assertEqual(len(self.fire("Notification", notification_type=late)[1]), 1)

    def test_failure_keeps_mark_of_next_prompt(self):
        records = N.Records(self.root, lambda: self.now)
        old = records.claim("permission", "s1", first=True)
        records.claim("permission", "s1", first=True)
        records.release("permission", "s1", old)
        self.assertEqual(self.fire("Notification", notification_type="permission_prompt")[1], [])

    def test_late_notification_first_does_not_hide_next_prompt(self):
        late = {"notification_type": "permission_prompt"}
        self.assertEqual(len(self.fire("Notification", **late)[1]), 1)
        self.assertEqual(self.fire("PermissionRequest", tool_name="Bash")[1], [])
        self.assertEqual(len(self.fire("PermissionRequest", tool_name="Bash")[1]), 1)
        self.now += N.SAME_PROMPT_SECONDS + 1
        self.assertEqual(len(self.fire("Notification", **late)[1]), 1)
        self.now += N.OVERLAP_SECONDS + 1
        self.assertEqual(len(self.fire("PermissionRequest", tool_name="Bash")[1]), 1)

    def test_idle_after_ask_user_question(self):
        idle = {"notification_type": "idle_prompt"}
        for with_id in (True, False):
            with self.subTest(with_id):
                text = "どちらにしますか " + (N.Records(self.root, lambda: self.now).new_id() if with_id else "")
                ask = {"tool_name": "AskUserQuestion", "tool_input": {"questions": [{"question": text}]}}
                self.assertEqual(len(self.fire("PreToolUse", **ask)[1]), 0 if with_id else 1)
                self.now += 60
                self.assertEqual(self.fire("Notification", **idle)[1], [])
                self.assertEqual(len(self.fire("PreToolUse", tool_name="AskUserQuestion", tool_input={})[1]), 1)
                self.fire("Stop", last_assistant_message="終わりました。")
                self.assertEqual(len(self.fire("Notification", **idle)[1]), 1)
                self.fire("UserPromptSubmit")
                self.fire("PreToolUse", tool_name="AskUserQuestion", tool_input={})
                self.now += N.SAME_PROMPT_SECONDS + 1
                self.assertEqual(len(self.fire("Notification", **idle)[1]), 1)
                self.fire("UserPromptSubmit")

    def test_ask_user_question(self):
        ask = {"tool_name": "AskUserQuestion", "tool_input": {"questions": [{"question": self.SECRET}]}}
        self.assertEqual(len(self.fire("PreToolUse", **ask)[1]), 1)
        self.assertEqual(self.fire("PermissionRequest", **ask)[1], [])
        ask["tool_input"]["questions"][0]["question"] = "どちらにしますか " + N.Records(self.root, lambda: self.now).new_id()
        self.assertEqual(self.fire("PreToolUse", **ask), (None, []))

    def test_question_without_notice_is_blocked_once_then_sent(self):
        out, sent = self.fire("Stop", last_assistant_message=self.SECRET + "。どちらにしますか？")
        self.assertEqual((out["decision"], sent), ("block", []))
        out, sent = self.fire("Stop", last_assistant_message="送れませんでした", stop_hook_active=True)
        self.assertEqual((out, len(sent)), (None, 1))
        self.assertEqual(self.fire("Notification", notification_type="idle_prompt")[1], [])
        self.fire("UserPromptSubmit")
        self.assertEqual(len(self.fire("Notification", notification_type="idle_prompt")[1]), 1)

    def test_answer_after_block(self):
        cases = {"【質問なし】": 0, "確認した結果です。\n\n【質問なし】\n": 0, "どちらにしますか？": 1, "送信に失敗しました。": 1,
                 "【質問なし】と書く規則です。": 1, "> 【質問なし】\nどちらにしますか？": 1, "```\n【質問なし】\n```": 1}
        for text, count in cases.items():
            with self.subTest(text):
                out, _ = self.fire("Stop", last_assistant_message="対応したか？ → はい")
                self.assertIn("【質問なし】", out["reason"])
                out, sent = self.fire("Stop", last_assistant_message=text, stop_hook_active=True)
                self.assertEqual((out, len(sent)), (None, count))

    def test_no_question_line_does_not_skip_first_check(self):
        out, _ = self.fire("Stop", last_assistant_message="どちらにしますか？\n【質問なし】")
        self.assertEqual(out["decision"], "block")

    def test_question_with_notice_id_passes(self):
        text = "どちらにしますか？（%s）" % N.Records(self.root, lambda: self.now).new_id()
        self.assertEqual(self.fire("Stop", last_assistant_message=text), (None, []))
        self.assertEqual(self.fire("Stop", last_assistant_message="どちらにしますか？（N-00000000）")[0]["decision"], "block")

    def test_failure_is_reported_in_conversation(self):
        def failing():
            return FakePost((500, None, b""))
        out, _ = self.fire("PermissionRequest", failing(), tool_name="Bash")
        self.assertIn("失敗", out["systemMessage"])
        self.assertIn("失敗", self.fire("Stop", last_assistant_message="終わりました")[0]["systemMessage"])
        self.assertIsNone(self.fire("Notification", failing(), notification_type="idle_prompt")[0])
        out, _ = self.fire("UserPromptSubmit")
        self.assertIn("失敗", out["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.fire("UserPromptSubmit")[0])

    def test_failure_stays_in_its_session(self):
        self.fire("Notification", FakePost((500, None, b"")), notification_type="idle_prompt")
        for event in ("Stop", "UserPromptSubmit"):
            self.assertIsNone(self.fire(event, session_id="s2")[0])
        self.assertIn("失敗", self.fire("Stop")[0]["systemMessage"])

    def test_unexpected_error_is_recorded_without_detail(self):
        path = os.path.join(self.root, ".env")
        with open(path, "wb") as fh:
            fh.write(b"\xff" + self.SECRET.encode())
        os.chmod(path, 0o600)
        self.assertEqual(self.fire("Notification", environ={}, notification_type="idle_prompt"), (None, []))
        self.assertIn(N.UNEXPECTED, self.fire("Stop")[0]["systemMessage"])
        for error in (PermissionError(self.SECRET), subprocess.TimeoutExpired(self.SECRET, 1)):
            with self.subTest(type(error).__name__), mock.patch.object(N, "publish", side_effect=error):
                self.assertIn(N.UNEXPECTED, self.fire("PermissionRequest", tool_name="Bash")[0]["systemMessage"])

    def test_interrupted_send_is_reported_after_limit(self):
        with mock.patch.object(N, "publish", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.fire("Notification", notification_type="idle_prompt")
        self.now += N.SENDING_MAX_SECONDS
        self.assertIsNone(self.fire("Stop")[0])
        self.now += 1
        self.assertIsNone(self.fire("Stop", session_id="s2")[0])
        self.assertIn(N.INTERRUPTED, self.fire("Stop")[0]["systemMessage"])
        self.assertIsNone(self.fire("Stop")[0])

    def test_finished_send_leaves_no_sending_record(self):
        self.fire("Notification", notification_type="idle_prompt")
        self.fire("Notification", FakePost((500, None, b"")), notification_type="idle_prompt")
        self.assertEqual(N.Records(self.root)._names("sending-"), [])

    def test_missing_setting_is_reported(self):
        out, sent = self.fire("PermissionRequest", environ={}, tool_name="Bash")
        self.assertEqual(sent, [])
        self.assertIn(".env", out["systemMessage"])

    def test_records_hold_no_text_and_expire(self):
        self.fire("Stop", last_assistant_message=self.SECRET + "ですか？")
        directory = N.Records(self.root).dir
        for name in os.listdir(directory):
            with open(os.path.join(directory, name), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "")
            self.assertEqual(os.stat(os.path.join(directory, name)).st_mode & 0o077, 0)
        self.now += N.RECORD_KEEP_SECONDS + 1
        N.Records(self.root, lambda: self.now).new_id()
        self.assertEqual(len(os.listdir(directory)), 1)

    def test_has_question(self):
        yes = ["どちらにしますか？", "進めてよいですか。", "A と B のどちらがよいでしょうか", "案を選んでください。", "承認をお願いします。",
               "Which one?", "**進めますか？**\n\n- A\n- B", "> 引用\n\nどちらにしますか？", "```\nx\n```\n> 引用\n続けてよいですか？",
               "進めましょうか。", "どちらにしましょうか", "ご判断ください。", "ご確認ください。", "どれにするか教えて。", "どれにするか教えて",
               "結果をお知らせください。", "ご意見をお聞かせください。"]
        no = ["完了しました。", "テストは 10 件通りました。", "> どうしますか？\nと書いてありました。", "```\na ? b\nok?\n```\n以上です。",
              "a?b の形式を直した。", "", "設定の値を教えてもらった。", "ご確認いただいた内容で直しました。", "利用者に判断を任せる設計にした。"]
        for text in yes:
            self.assertTrue(N.has_question(text), text)
        for text in no:
            self.assertFalse(N.has_question(text), text)


class MainTest(unittest.TestCase):
    def run_main(self, argv, raw=b""):
        """main を実行し、(終了コード, 出力の全文) を返す。"""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = N.main(argv, io.BytesIO(raw))
        return code, out.getvalue()

    def test_arguments_are_not_echoed(self):
        for argv in ([URL], ["send", URL], ["send", "--url", URL], []):
            code, out = self.run_main(argv)
            self.assertEqual(code, 2)
            self.assertNotIn(TOKEN, out)
        code, out = self.run_main(["send", "--input", URL])
        self.assertEqual(code, 1)
        self.assertNotIn(TOKEN, out)

    def test_unexpected_error_hides_detail(self):
        with mock.patch.object(N, "read_settings", side_effect=RuntimeError(URL)):
            code, out = self.run_main(["send"], json.dumps(notice()).encode())
        self.assertEqual(code, 1)
        self.assertNotIn(TOKEN, out)

    def test_hook_does_nothing_in_ci(self):
        with mock.patch.dict(os.environ, {"CI": "true"}), mock.patch.object(N, "Hook", side_effect=AssertionError):
            self.assertEqual(self.run_main(["hook"], b"{}"), (0, ""))

    def test_dry_run_does_not_read_url(self):
        with mock.patch.object(N, "read_settings", side_effect=AssertionError), \
                mock.patch.object(N, "publish", side_effect=AssertionError):
            self.assertEqual(self.run_main(["send", "--dry-run"], json.dumps(notice()).encode())[0], 0)


if __name__ == "__main__":
    unittest.main()
