"""A pair of editing tasks, a Markdown snapshot, and regression checks."""

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mem import Memory

from kokoro.core.long_memory import add

A, B = "1" * 32, "2" * 32
QUERY = "《潮汐》和《山风》都是橙标，各先查什么？"


class Replay(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a = self.enterContext(Memory(self.root, A, "书稿"))
        self.b = self.enterContext(Memory(self.root, B, "书稿"))
        self.a.input("start", "橙标书稿，默认先查插图。私有代号雪鹭。")
        self.b.input("question", QUERY)

    def share(self, text="橙标书稿默认先查插图。", topic="橙标"):
        return self.a.call(
            "remember", {"text": text, "topic": topic, "visibility": "shared"}
        )

    def test_handoff_explicit_exception(self):
        self.share()
        self.a.input("edit", "只这本《潮汐》先查页码，别改默认。内部代号飞鱼。")
        self.assertNotIn("页码", self.b.call("recall", {"query": QUERY}))
        self.share("仅《潮汐》这本先查页码。", "潮汐")
        result = self.b.call("recall", {"query": QUERY})
        self.assertIn("插图", result)
        self.assertIn("页码", result)
        self.assertNotIn("雪鹭", result)
        self.assertNotIn("飞鱼", result)
        self.assertNotIn("#", result)
        for (body,) in self.b.db.execute("SELECT body FROM board.summary"):
            self.assertNotIn("飞鱼", body)

    def test_new_default_and_preserved_history(self):
        self.share()
        with self.a.db:
            add(self.a.db, "start:a", "E", "橙标先查插图。", "本体终答", 1)
        self.a.input("edit", "以后所有橙标都先查页码。")
        self.share("所有橙标先查页码。")
        self.a.input("query", QUERY)
        for reader in (self.a, self.b):
            result = reader.call("recall", {"query": QUERY})
            self.assertIn("页码", result)
            self.assertNotIn("插图", result)
            self.assertNotIn("插图", reader.call("recall", {"query": "S1"}))
        self.assertIn("插图", self.a.call("recall", {"query": "#1"}))

    def test_feedback_is_private_and_reversible(self):
        self.share()
        self.b.call(
            "feedback", {"target": "S1", "action": "mute", "text": "这条不用再提醒"}
        )
        self.assertNotIn("S1", self.b.candidates(QUERY, automatic=True))
        self.assertIn("S1", self.a.candidates(QUERY, automatic=True))
        with Memory(self.root, B, "书稿") as fresh:
            fresh.input("another", QUERY)
            self.assertNotIn("S1", fresh.candidates(QUERY, automatic=True))
            self.assertIn("插图", fresh.call("recall", {"query": QUERY}))
            fresh.call(
                "feedback", {"target": "S1", "action": "restore", "text": "恢复提醒"}
            )
            self.assertIn("S1", fresh.candidates(QUERY, automatic=True))

    def test_repeated_input_and_public_turn(self):
        i = self.a.input("repeat", "整理档案")
        j = self.a.input("repeat", "整理档案")
        self.assertNotEqual(i, j)
        self.assertIsNone(self.a.input("public", "[KoKoRo peer: x] 橙标"))
        with self.assertRaises(ValueError):
            self.share()

    def test_question_reply_preserves_only_the_current_matching_private_turn(self):
        reply = "<send_user_message_question_reply>合成问卷回复</send_user_message_question_reply>"
        event = self.a._current()
        self.assertIsNone(self.a.input("start", reply))
        self.assertEqual(self.a._current(), event)
        self.assertEqual(
            self.a.db.execute("SELECT count(*) FROM node WHERE body=?", (reply,)).fetchone()[0],
            0,
        )
        self.a.call("recall", {"query": "橙标"})

        self.a.input("same-turn", "同轮第一条私有输入")
        second = self.a.input("same-turn", "同轮第二条私有输入")
        op, kind, source = self.a.db.execute(
            "SELECT op,kind,source FROM node WHERE id=?", (second,)
        ).fetchone()
        self.assertEqual((op, kind, source), ("same-turn:1", "E", "当前输入"))
        self.assertIsNone(self.a.input("same-turn", reply))
        self.assertEqual(self.a._current(), second)

    def test_question_reply_clears_current_for_other_turns_and_nonprivate_inputs(self):
        reply = "<send_user_message_question_reply>合成问卷回复</send_user_message_question_reply>"
        self.a.input("private-turn", "合成私有输入")
        self.assertIsNone(self.a.input("different-turn", reply))
        with self.assertRaisesRegex(ValueError, "private input required"):
            self.a._current()

        for turn, text in (
            ("group-turn", "【群聊 测试】合成群消息"),
            ("peer-turn", "[KoKoRo peer: test] 合成同伴消息"),
        ):
            with self.subTest(text=text):
                self.a.input(turn, "合成私有输入")
                self.assertIsNone(self.a.input(turn, text))
                with self.assertRaisesRegex(ValueError, "private input required"):
                    self.a._current()

        self.assertIsNone(self.a.input("without-current", reply))
        with self.assertRaisesRegex(ValueError, "private input required"):
            self.a._current()

    def test_question_reply_does_not_preserve_a_non_input_current_node(self):
        reply = "<send_user_message_question_reply>合成问卷回复</send_user_message_question_reply>"
        event = self.a._current()
        with self.a.db:
            self.a.db.execute("UPDATE node SET source='群聊输入' WHERE id=?", (event,))
        self.assertIsNone(self.a.input("start", reply))
        with self.assertRaisesRegex(ValueError, "private input required"):
            self.a._current()

    def test_explicit_legacy_snapshot(self):
        p = self.root / "fixtures"
        p.mkdir()
        raw = "- **项目 书稿 / 橙标** 橙标先查插图\n- **项目 海报 / 封面** 封面蓝色\n私下闲聊"
        file = p / f"作者--{A}.md"
        file.write_text(raw)
        (p / f"他人--{B}.md").symlink_to(file)
        self.a.import_legacy(p)
        self.assertIn("插图", self.b.call("recall", {"query": "橙标"}))
        self.assertNotIn("蓝色", self.b.call("recall", {"query": "封面"}))
        self.assertNotIn("蓝色", self.b.call("recall", {"query": "S2"}))
        self.share("橙标先查页码")
        self.a.import_legacy(p)
        self.assertNotIn("插图", self.b.call("recall", {"query": "橙标"}))
        self.a.call("forget_shared", {"topic": "橙标"})
        self.a.import_legacy(p)
        self.assertNotIn("橙标", self.b.call("recall", {"query": "橙标"}))
        self.assertEqual(raw, file.read_text())

    def test_no_partial_publication(self):
        self.share()
        self.a.db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON publications BEGIN SELECT RAISE(ABORT,'test'); END"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.share("橙标先查页码")
        self.assertIn("插图", self.b.call("recall", {"query": QUERY}))
        self.assertNotIn("页码", self.b.call("recall", {"query": QUERY}))

    def test_identity_cannot_be_overridden(self):
        self.share()
        with self.assertRaises(ValueError):
            self.b.call("forget_shared", {"topic": "橙标", "sid": A})
        with self.assertRaises(ValueError):
            self.b.call(
                "remember",
                {"text": "覆盖", "visibility": "shared", "topic": "橙标", "author": A},
            )
        self.assertIn("插图", self.b.call("recall", {"query": QUERY}))
