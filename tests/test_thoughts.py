"""Isolated prompt -> session inbox -> post-tool delivery and review tests."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from kokoro.codex import memory_io
from kokoro.core import long_memory
from kokoro.memory import hindsight as hs
from kokoro.memory import recall_feedback, thoughts, workspace


class Live(TestCase):
    def setUp(self):
        space = Path(self.enterContext(TemporaryDirectory())).resolve() / ".kokoro"
        self.folder = space / "state/memory" / ("d" * 32)
        long_memory.initialize(self.folder, [], use_workspace=True)
        self.db = self.enterContext(closing(workspace.connect(self.folder)))
        home = space / "hindsight"
        home.mkdir()
        (space / "id").write_text("space")
        (home / "enabled.json").write_text(json.dumps(dict(space="space", start={self.folder.name: 0})))
        (home / "thoughts.json").write_text(json.dumps(dict(space="space", autoInject="thoughts")))
        self.enterContext(patch.object(hs, "SPACE", space))
        self.enterContext(patch.object(hs, "HOME", home))
        self.req = self.enterContext(patch.object(hs, "request", return_value={"items": []}))
        self.queue = self.enterContext(patch.object(thoughts, "enqueue", return_value=True))
        self.hook = dict(
            session_id="session",
            turn_id="turn",
            tool_use_id="id",
            tool_name="test",
            tool_input={"password": "SECRET"},
            tool_response="outputSECRET",
        )
        self.note = dict(number=12, seq=1, source=dict(document_id="node-1"), text="Maple Hall")
        with self.db:
            self.db.execute("INSERT INTO meta VALUES(?,?)", (recall_feedback.START, "1"))

    def send(self, text="Which venue did the council choose?"):
        return memory_io.hook(self.db, dict(self.hook, prompt=text), hs.HOME, self.folder)

    def event(self):
        return int(workspace.meta(self.db, "current"))

    def test_session_isolation(self):
        self.assertIsNone(self.send("【私聊】排除"))
        self.queue.assert_not_called()
        self.assertIn("Thoughts", str(self.send()))
        self.assertEqual([r.args[1] for r in self.req.call_args_list], ["sync"])
        event = self.event()
        self.assertEqual(thoughts.job(self.db, event)[1][0]["role"], "user")
        self.send("new request")
        thoughts.finish(self.db, event, [self.note], {"thought": 1}, 1)
        self.assertIsNone(thoughts.collect(self.db, event, self.hook))
        self.assertEqual(json.loads(workspace.meta(self.db, "last"))["event"], self.event())
        self.assertEqual(thoughts.metrics(list(thoughts.rows(self.db)))["late"], 1)
        (hs.HOME / "thoughts.json").write_text('{"space":"other","autoInject":"thoughts"}')
        self.assertFalse(thoughts.enabled(self.folder))

    def test_delivery_once(self):
        self.send()
        e = self.event()
        thoughts.finish(self.db, e, [self.note, self.note], {"thought": 1}, 1)
        for key in ("turn_id", "session_id"):
            self.assertIsNone(thoughts.collect(self.db, e, dict(self.hook, **{key: "other"})))
        output = thoughts.collect(self.db, e, self.hook)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PostToolUse")
        self.assertIn("Maple Hall", output["additionalContext"])
        self.assertIsNone(thoughts.collect(self.db, e, self.hook))
        _, batch, _ = thoughts.job(self.db, e)
        self.assertEqual(len(batch), 1)
        self.assertNotIn("SECRET", str(batch) + workspace.meta(self.db, "last"))
        with self.assertRaises(ValueError):
            thoughts.review(self.db, e, "-", "enough", "no")
        thoughts.review(self.db, e, "H", "enough", "useful")
        thoughts.review(self.db, e, "H", "enough", "useful")
        thoughts.review(self.db, e, "R", "enough", "duplicate", 1)
        stats = thoughts.metrics(list(thoughts.rows(self.db)))
        self.assertEqual(stats["ratings"], {"R": 1})
        self.assertEqual(stats["reviewed"], 1)

    def test_no_note_and_manual_read(self):
        self.send()
        e = self.event()
        memory_io.call(self.db, "recall", {"query": "SECRET"})
        self.req.return_value = None
        memory_io.call(self.db, "reflect", {"query": "SECRET"})
        self.assertNotIn("SECRET", workspace.meta(self.db, "last"))
        thoughts.finish(self.db, e, [], {"silent": 1}, 1)
        thoughts.review(self.db, e, "-", "missing", "venue unknown")
        stats = thoughts.metrics(list(thoughts.rows(self.db)))
        self.assertEqual(stats["attempts"], {"recall.empty": 1, "reflect.error": 1})
        self.assertEqual(stats["outcomes"], {"silent": 1})
        self.assertEqual(stats["need"], {"missing": 1})

    def test_final_is_a_barrier(self):
        self.send()
        e = self.event()
        memory_io.record_final(self.db, "turn", "done")
        thoughts.finish(self.db, e, [self.note], {"thought": 1}, 1)
        self.assertIsNone(thoughts.collect(self.db, e))
        self.assertEqual(thoughts.metrics(list(thoughts.rows(self.db)))["late"], 1)

    def test_failure_does_not_revert_to_auto_recall(self):
        self.queue.return_value = False
        self.send()
        self.assertEqual([r.args[1] for r in self.req.call_args_list], ["sync"])
        self.assertEqual(next(thoughts.rows(self.db))["state"], "error")

    def test_review_before_late_reminder(self):
        self.send()
        e = self.event()
        thoughts.review(self.db, e, "-", "unknown", "not ready yet")
        thoughts.finish(self.db, e, [self.note], {"thought": 1}, 1)
        self.assertIn("Maple Hall", thoughts.collect(self.db, e))
        self.assertEqual(thoughts.metrics(list(thoughts.rows(self.db)))["pending_reviews"], 1)
        thoughts.review(self.db, e, "H", "enough", "received venue", 1)
        self.assertEqual(thoughts.metrics(list(thoughts.rows(self.db)))["helpful_events"], 1)

    def test_closed_request_cannot_be_replayed_by_tool(self):
        self.send()
        e = self.event()
        self.assertIsNone(self.send("[KoKoRo peer: other]"))
        self.assertIsNone(thoughts.job(self.db, e))
        self.assertIsNone(thoughts.collect(self.db, e, self.hook))
        with self.assertRaises(ValueError):
            thoughts.review(self.db, e, "-", "unknown", "peer")

    def test_local_model_is_space_scoped_and_packet_keeps_original(self):
        path = hs.HOME / "thoughts-model.json"
        self.assertEqual(thoughts.local_model(), "qwen2.5vl:7b")
        path.write_text(json.dumps(dict(space="space", model="qwen3.5:2b")))
        self.send()
        self.assertEqual(next(thoughts.rows(self.db))["model"], "qwen3.5:2b")
        path.write_text(json.dumps(dict(space="space", model="qwen3.5:4b")))
        self.assertEqual(thoughts.local_model(), "qwen3.5:4b")
        self.assertEqual(next(thoughts.rows(self.db))["model"], "qwen3.5:2b")
        for space, model in (("other", "qwen3.5:2b"), ("space", "cloud"), ("space", "../../tmp")):
            path.write_text(json.dumps(dict(space=space, model=model)))
            with self.assertRaises(ValueError):
                thoughts.local_model()
