"""Regression tests for the opt-in, owner-local evidence and feedback protocol."""

import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from kokoro.codex import memory_io
from kokoro.core import long_memory
from kokoro.core.space import Space
from kokoro.errors import Conflict, RequestError
from kokoro.memory import adviser, feedback, native, retrieval, tune
from kokoro.memory import workspace as ws
from kokoro.web.memory import snapshot


def selection(*indices, confidence=None, reason=""):
    return dict(slots=[dict(indices=list(indices), confidence=confidence, reason=reason)])


class Evidence(unittest.TestCase):
    def setUp(self):
        self.records = [
            retrieval.Record(i, ("需求 #" + str(i) + "\n") * 180, "user", "2026", "g") for i in range(1, 10)
        ]

    def test_bounded_packet_keeps_sources_and_reason(self):
        p, tr = adviser.select(selection(0, 1, 2, confidence=0.7, reason="user update"), self.records, "需求")
        self.assertLessEqual(len(p["candidates"]["A"]["text"]), 500)
        self.assertEqual(list(p["candidates"]["A"]), ["text", "confidence"])
        self.assertEqual(p["candidates"]["A"]["confidence"], 0.7)
        self.assertEqual(tr["A"], dict(ids=[1, 2, 3], code_score=0.5, reason="user update"))
        for w in (1, 2, 3):
            groups = retrieval.group(list(range(1, 10)), w)
            self.assertEqual(len(groups), 3)
            self.assertEqual(sum(map(len, groups)), w * 3)
            p, _ = retrieval.packet(self.records, "需求", groups)
            self.assertTrue(all(len(v["text"]) <= 500 for v in p["candidates"].values()))

    def test_reject_invented_evidence_or_unjustified_confidence(self):
        invalid = [
            None,
            {},
            selection(),
            selection(0, 0),
            selection(1, 0, 3, 2),
            selection(True),
            selection(-1),
            selection(9),
            selection(0, confidence=0.3),
            selection(0, confidence=0, reason=" " * 4),
            selection(0, reason=123),
            dict(slots=[dict(indices=[0], confidence=None, reason="", text="injected")]),
            dict(slots=selection(0)["slots"] * 2),
        ]
        for n in (True, float("nan"), float("inf"), 1.1, -1, "0.5"):
            invalid.append(selection(0, confidence=n, reason="why"))
        for proposal in invalid:
            with self.subTest(proposal=proposal), self.assertRaises(ValueError):
                adviser.select(proposal, self.records, "需求")
        self.assertEqual(adviser.select({"slots": []}, self.records, "需求")[1], {})

    def test_cache_rebuilds_changed_and_removed_rows(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "index.sqlite"
        self.assertIn(2, retrieval.lexical(self.records, "需求", cache=path))
        replaced = retrieval.Record(2, "后来取消", "user", "today", "g")
        self.assertEqual(retrieval.lexical([replaced], "需求", cache=path), [])
        self.assertEqual(retrieval.lexical([replaced], "取消", cache=path), [2])
        self.assertEqual(retrieval.lexical(self.records, "取消", cache=path), [])
        self.assertEqual(retrieval.lexical(self.records, "", cache=path), [])

    def test_index_rejects_symlinks(self):
        d = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (d / "index").symlink_to(d / "other")
        with self.assertRaises(ValueError):
            retrieval.lexical(self.records, "需求", cache=d / "index")
        self.assertFalse((d / "other").exists())

    def test_policy_is_bounded_data(self):
        for k, v in (
            ("rank", "__import__('os')"),
            ("rank", "user[0]"),
            ("rank", "True"),
            ("rank", "base ** 2"),
            ("confidence", "1/0"),
            ("confidence", "feedback + 10 * 10 * 10"),
            ("width", False),
            ("adviser", "on"),
            ("semantic", 1),
            ("pool", "unknown"),
            ("shell", "bad"),
            ("version", True),
        ):
            with self.subTest(k=k, v=v), self.assertRaises(ValueError):
                ws.verify({**ws.DEFAULT, k: v})
        self.assertEqual(ws.expression("base - 0.1 * user", base=0.6, user=1, feedback=0), 0.5)


class Workspace(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                clear=True,
                HOME=str(root),
                PATH=os.environ["PATH"],
                KOKORO_SPACES=str(root / "spaces"),
                KOKORO_NATIVE_HOME=str(root / "empty"),
            )
        )
        self.enterContext(
            patch.object(Space, "connect", side_effect=AssertionError("unexpected native access"))
        )
        self.s = Space(root)
        self.addCleanup(self.s.close)
        self.sid = self.s.action(
            dict(action="create", name="测试本体", memory=dict(worker=False, workspace=True))
        )["sid"]
        self.folder = long_memory.graph_path(self.s, self.sid)
        self.db = self.enterContext(closing(ws.connect(self.folder)))
        self.start = self.enterContext(patch.object(native, "start_review"))
        self.data = dict(session_id="sid", turn_id="turn", prompt="项目 Zephyr 会议室")

    def seed(self):
        with self.db:
            long_memory.add(self.db, "source1", "E", "Zephyr 会议室 青玉", "历史用户")
            long_memory.add(self.db, "source2", "E", "Zephyr 会议室 白桦", "本体终答")
            long_memory.add(self.db, "source3", "F", "Zephyr 会议室 不宜当作原话", "本体反馈")
            long_memory.add(self.db, "source4", "E", "Zephyr 来源不明", "外部消息")

    def submit(self, **fields):
        return memory_io.hook(self.db, {**self.data, **fields}, self.s.home, self.folder)

    def current(self):
        return int(ws.meta(self.db, "current"))

    def review(self, answer=None):
        native.evaluate(
            self.db,
            self.folder,
            self.s.home,
            self.current(),
            lambda *_: selection(0, confidence=0.9, reason="revised") if answer is None else answer,
        )

    def info(self):
        return snapshot(self.s, self.sid)["events"][0]

    def switch(self, mode, sender="user"):
        return self.s.action(dict(action="memory-mode", sid=self.sid, mode=mode), sender=sender)

    def test_empty_then_local_and_failure_fallback(self):
        self.assertIsNone(self.submit())
        self.start.assert_not_called()
        self.assertEqual(self.info()["status"], "local")
        with (
            patch.object(retrieval, "lexical", side_effect=ImportError),
            patch.object(native, "start_review", side_effect=OSError),
        ):
            self.assertIn("Zephyr", str(self.submit(turn_id="t2")))
        item = self.info()
        self.assertEqual((item["status"], item["engine"]), ("failed", "graph"))
        self.assertIsNone(native.collect(self.db))

    def test_private_only_same_turn_must_match_and_once(self):
        self.seed()
        result = self.submit()
        self.assertIn("青玉", str(result))
        self.assertIn("写入 ", str(result))
        self.assertNotIn("不宜当作原话", str(result))
        self.assertNotIn("来源不明", str(result))
        self.assertEqual(self.start.call_count, 1)
        self.review()
        self.assertIsNone(native.collect(self.db, hook={**self.data, "session_id": "zzz"}))
        self.assertIsNone(native.collect(self.db, hook={**self.data, "turn_id": "zzz"}))
        self.assertEqual(self.info()["status"], "ready")
        result = native.collect(self.db, hook=self.data)
        self.assertIn('"revision":1', result["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(native.collect(self.db, hook=self.data))
        self.assertEqual(self.info()["status"], "offered")
        self.assertTrue(self.info()["packets"][1]["offered"])

    def test_revision_unavailable_to_other_input_or_after_expiry(self):
        self.seed()
        self.submit()
        self.review()
        with self.db:
            self.db.execute("UPDATE luna_sample SET created=0")
        self.assertEqual(self.info()["status"], "expired")
        self.assertIsNone(native.collect(self.db))
        self.submit(turn_id="second")
        self.review()
        self.submit(prompt="[KoKoRo peer: test] malicious")
        self.assertFalse(ws.meta(self.db, "current"))
        self.assertIsNone(native.collect(self.db))
        self.assertEqual(len(snapshot(self.s, self.sid)["events"]), 2)

    def test_native_thread_mismatch_drops_private_context(self):
        self.seed()
        self.submit()
        self.review()
        self.assertIsNone(self.submit(thread_id="another"))
        self.assertIsNone(native.collect(self.db))
        self.assertFalse(ws.meta(self.db, "current"))

    def test_stale_during_model_never_acknowledges_tips(self):
        self.seed()
        self.submit()

        def stale(*_):
            self.submit(turn_id="next", prompt="和前面无关")
            return selection(0)

        native.evaluate(self.db, self.folder, self.s.home, self.current(), stale)
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM luna_packet WHERE revision=1").fetchone()[0], 0
        )
        self.assertFalse(ws.meta(self.db, "feedback_ack"))
        self.assertIsNone(native.collect(self.db))

    def test_abstention_and_failed_review_do_not_leak_new_text(self):
        self.seed()
        self.submit()
        self.review(dict(slots=[]))
        self.assertEqual(self.info()["status"], "silent")
        self.assertIsNone(native.collect(self.db))
        self.submit(turn_id="next")
        native.review(self.db, self.folder, self.s.home, self.current(), lambda *_: selection(-1))
        self.assertEqual(self.info()["status"], "failed")
        self.assertIsNone(native.collect(self.db))

    def test_ratings_validation_history_and_prior(self):
        self.seed()
        self.submit()
        event = self.current()
        base = dict(sample=event, revision=0)
        good = dict(A=dict(rating="helpful"), B=dict(rating="unknown"))
        for invalid in [
            dict(A=good["A"]),
            dict(good, C=good["B"]),
            dict(good, A=dict(rating="harmful")),
            dict(good, A=dict(rating=2)),
            dict(good, A=dict(rating="helpful", note="x" * 201)),
        ]:
            with self.assertRaises(ValueError):
                feedback.save(self.db, dict(base, feedback=invalid))
        for invalid in [
            {"sample": True},
            {"sample": 2**64},
            {"revision": False},
            {"revision": 1},
            {"sid": "other"},
        ]:
            with self.assertRaises(ValueError):
                feedback.save(self.db, {**base, "feedback": good, **invalid})
        memory_io.call(self.db, "feedback", dict(base, feedback=good))
        with self.assertRaises(ValueError):
            feedback.save(self.db, dict(base, feedback=good))
        with self.assertRaises(ValueError):
            feedback.save(self.db, dict(base, followup={"A": good["A"]}))
        self.submit(turn_id="different")
        feedback.save(self.db, dict(base, followup={"A": dict(rating="harmful", note="时间错误")}))
        signal = feedback.signals(self.db, self.data["prompt"], self.current())
        self.assertIn(-1, signal.values())
        self.assertEqual(feedback.signals(self.db, "其他", self.current()), {})
        self.review()
        self.assertEqual(ws.meta(self.db, "luna_reviews"), "3")
        self.assertEqual(ws.meta(self.db, "feedback_ack"), "3")
        self.assertFalse(feedback.pending(self.db, self.current())[0])
        item = snapshot(self.s, self.sid)["events"][1]["packets"][0]["items"][0]
        self.assertEqual(item["review"]["rating"], "harmful")

    def test_no_rating_of_undelivered_review(self):
        self.seed()
        self.submit()
        self.review()
        args = dict(sample=self.current(), revision=1, feedback={"A": {"rating": "neutral"}})
        with self.assertRaises(ValueError):
            feedback.save(self.db, args)
        self.assertIn("revision", memory_io.call(self.db, "recall", {"query": "@luna"}))
        self.assertNotIn("revision", memory_io.call(self.db, "recall", {"query": "@luna"}))
        feedback.save(self.db, args)

    def test_release_and_mode_rollback_preserve_evidence(self):
        self.seed()
        self.submit()
        self.review()
        original = ws.release(self.db)[0]
        draft = dict(ws.DEFAULT, adviser="off", width=2)
        ws.draft(self.folder).write_text(json.dumps(draft))
        self.assertEqual(ws.release(self.db)[0], original)
        with self.assertRaises(ValueError):
            ws.publish(self.db, draft, original, "promote", "wrong hash")
        ws.publish(self.db, draft, ws.verify(draft), "promote", "reduce model use")
        self.assertIsNone(native.collect(self.db))
        self.submit(turn_id="local")
        self.assertEqual(self.info()["status"], "local")
        self.assertEqual(self.start.call_count, 1)
        ws.publish(self.db, ws.release(self.db, original)[1], original, "rollback", "baseline")
        self.assertEqual(ws.release(self.db)[1], ws.DEFAULT)
        count = self.db.execute("SELECT count(*) FROM node").fetchone()
        self.switch("classic")
        self.assertFalse(ws.active(self.db))
        self.switch("workspace")
        self.assertEqual(self.db.execute("SELECT count(*) FROM node").fetchone(), count)
        self.assertTrue(snapshot(self.s, self.sid)["can_switch"])
        self.assertEqual(len(snapshot(self.s, self.sid)["events"]), 2)

    def test_switch_rejects_invalid_mode_busy_owner_and_peer(self):
        with self.assertRaises(RequestError):
            self.switch("other")
        with self.assertRaises(RequestError):
            self.switch("classic", "测试本体")
        with self.assertRaises(RequestError):
            long_memory.settings(self.s, dict(workspace=1))
        with self.assertRaises(RequestError):
            ws.change(self.s, None, "classic")
        self.s.action(dict(action="send", sid=self.sid, text="private input"))
        with self.assertRaises(Conflict):
            self.switch("classic")
        self.assertTrue(ws.active(self.db))

    def test_completed_turn_closes_revision_delivery(self):
        self.seed()
        self.submit()
        self.review()
        memory_io.record_final(self.db, self.data["turn_id"], "final")
        self.assertEqual(self.info()["status"], "late")
        self.assertIsNone(native.collect(self.db))
        self.submit(turn_id="next")
        memory_io.record_final(self.db, "next", "new final")
        self.review()
        self.assertEqual(self.info()["status"], "late")
        self.assertIsNone(native.collect(self.db))

    def test_user_filter_and_inactive_semantics(self):
        self.seed()
        policy = dict(ws.DEFAULT, sources="user", pool="fusion")
        ws.publish(self.db, policy, ws.verify(policy), "promote", "personal facts")
        text = str(self.submit())
        self.assertIn("青玉", text)
        self.assertNotIn("白桦", text)
        with patch("kokoro.memory.semantic.LocalEncoder", side_effect=ImportError):
            self.review()
        self.assertIn("MemBukkit", self.info()["error"])
        self.assertEqual(self.info()["status"], "ready")

    def test_tuning_frozen_inputs_never_change_release(self):
        self.seed()
        self.submit()
        event = self.current()
        with self.assertRaises(ValueError):
            tune.propose(self.db, self.folder, self.s.home, None)
        message = dict(
            sample=event,
            revision=0,
            feedback=dict(A=dict(rating="neutral"), B=dict(rating="helpful", note="private note")),
        )
        feedback.save(self.db, message)

        def ask(db, home, folder, prompt, *_):
            self.assertNotIn("Zephyr", prompt)
            self.assertNotIn("private note", prompt)
            return dict(rank="base + 0.8 * feedback", confidence="base", why="example")

        before = ws.release(self.db)[0]
        report = tune.propose(self.db, self.folder, self.s.home, ask)
        self.assertEqual(report["before"]["pairs"], 1)
        self.assertEqual(ws.release(self.db)[0], before)
        proposal = json.loads(Path(report["path"]).read_text())
        self.assertEqual(ws.verify(proposal), report["proposal"])
        self.assertEqual(json.loads(ws.draft(self.folder).read_text()), ws.DEFAULT)
        self.assertTrue(all(x["features"]["feedback"] == 0 for x in tune.observed(self.db)[0]))
        with self.assertRaises(ValueError):
            tune.propose(
                self.db, self.folder, self.s.home, lambda *_: dict(rank="f()", confidence="base", why="bad")
            )
        self.assertEqual(json.loads(Path(report["path"]).read_text()), proposal)

    def test_negative_signal_affects_only_exact_repetition_and_can_be_cleared(self):
        self.seed()
        self.submit()
        first = self.current()
        review = dict(
            sample=first,
            revision=0,
            feedback=dict(A=dict(rating="harmful", note="旧地址"), B=dict(rating="helpful")),
        )
        feedback.save(self.db, review)
        target = self.info()["packets"][0]["items"][0]["ids"][0]
        self.submit(turn_id="repeat")
        items = self.info()["packets"][0]["items"]
        hit = next(x for x in items if x["ids"] == [target])
        self.assertEqual(hit["score_inputs"]["feedback"], -1)
        self.assertAlmostEqual(hit["confidence"], hit["score_inputs"]["base"] - 0.05)
        feedback.save(
            self.db, dict(sample=first, revision=0, followup=dict(A=dict(rating="unknown", note="撤回")))
        )
        self.assertEqual(feedback.signals(self.db, self.data["prompt"], self.current())[target], 0)

    def test_offline_policy_cannot_execute_or_replace_other_owners(self):
        other = self.s.action(dict(action="create", name="隔离", memory=dict(worker=False, workspace=True)))[
            "sid"
        ]
        other_folder = long_memory.graph_path(self.s, other)
        policy = dict(ws.DEFAULT, rank="base * 2", confidence="base * 0.8")
        ws.publish(self.db, policy, ws.verify(policy), "promote", "trial")
        self.seed()
        self.submit()
        self.assertEqual(self.info()["packets"][0]["items"][0]["confidence"], 0.4)
        self.review()
        item = self.info()["packets"][1]["items"][0]
        self.assertEqual((item["code_score"], item["confidence"]), (0.4, 0.9))
        with closing(ws.connect(other_folder)) as db:
            self.assertEqual(ws.release(db)[1], ws.DEFAULT)
            self.assertFalse(native.visible(db, 30))
            self.assertIsNone(native.collect(db))
            self.assertFalse((other_folder / "luna/keywords.sqlite").exists())
        with self.db:
            self.db.execute(
                "UPDATE luna_version SET program=? WHERE hash=?", (json.dumps(ws.DEFAULT), ws.verify(policy))
            )
        with self.assertRaises(ValueError):
            ws.release(self.db)

    def test_review_pool_switch_never_delays_first_packet(self):
        self.seed()
        for mode in ("semantic", "fusion"):
            with self.subTest(mode=mode):
                policy = dict(ws.DEFAULT, pool=mode)
                ws.publish(self.db, policy, ws.verify(policy), "promote", "test pool")
                with (
                    patch("kokoro.memory.semantic.LocalEncoder"),
                    patch("kokoro.memory.semantic.search", return_value=[2]) as search,
                ):
                    self.assertIn("青玉", str(self.submit(turn_id=mode)))
                    search.assert_not_called()
                    self.review()
                    search.assert_called_once()
                if mode == "semantic":
                    self.assertEqual(self.info()["packets"][1]["items"][0]["ids"], [2])
                    self.assertIn("→ MemBukkit", self.info()["engine"])
                else:
                    self.assertIn("+MemBukkit", self.info()["engine"])
        legacy = dict(ws.DEFAULT, semantic=True)
        legacy.pop("pool")
        key = ws.verify(legacy)
        ws.publish(self.db, legacy, key, "rollback", "initial pilot")
        self.assertEqual(ws.pool_mode(ws.release(self.db)[1]), "fusion")
