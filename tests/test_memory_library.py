"""Research hints remain per-owner and separate from rated Luna evidence."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from kokoro.codex import memory_io
from kokoro.core import long_memory
from kokoro.memory import library, native, workspace
from kokoro.web.memory import inventory, sample


class Library(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(library, "PROJECT", self.root))
        self.sid = "a" * 32
        self.folder = self.root / ".kokoro/state/memory" / self.sid
        long_memory.initialize(self.folder, [], use_workspace=True)
        (self.root / ".kokoro/id").write_text("01")
        self.config = self.folder / "research.json"
        self.config.write_text(
            json.dumps(
                {
                    "sid": self.sid,
                    "space": "01",
                    "retired": {"1": library.digest("旧海豚资料")},
                }
            )
        )
        self.db = self.enterContext(closing(workspace.connect(self.folder)))
        self.db.row_factory = sqlite3.Row
        self.journal = self.root / "research/memory/Notes/ToolMemory/decisions.jsonl"
        self.journal.parent.mkdir(parents=True)
        old = json.dumps(
            {"kind": "decision", "title": "海豚资料", "text": "old", "ref": "a"}
        )
        new = json.dumps(
            {
                "kind": "correction",
                "title": "海豚资料",
                "text": "correct",
                "ref": "b",
                "supersedes": [library.digest(old)],
            }
        )
        self.journal.write_text(old + "\n" + new + "\n")
        self.review = self.enterContext(patch.object(native, "start_review"))

    def submit(self, text):
        return memory_io.hook(
            self.db,
            {"turn_id": "t", "session_id": "s", "prompt": text},
            self.root,
            self.folder,
        )

    def test_binding_and_abstention(self):
        self.assertFalse(library.lookup("帮我买一张火车票"))
        self.assertEqual(len(library.lookup("海豚资料")), 1)
        (self.root / ".kokoro/id").write_text("other")
        self.assertIsNone(self.submit("海豚资料"))
        self.assertIsNone(library.profile(self.folder.with_name("b" * 32)))
        self.assertIsNone(self.submit("【群聊】海豚资料"))
        self.review.assert_not_called()

    def test_library_alone_without_history_or_model(self):
        message = self.submit("海豚资料")
        self.assertIn("correct", str(message))
        self.assertNotIn("old", str(message))
        self.assertIn(
            "correct", memory_io.call(self.db, "recall", {"query": "@library 海豚资料"})
        )
        self.assertEqual(sample(self.db, 1)["library"][0]["ref"], "b")
        self.review.assert_not_called()

    def test_revision_filter_and_exact_lookup(self):
        long_memory.add(self.db, "old", "B", "旧海豚资料", "本体记录")
        long_memory.add(self.db, "new", "E", "新海豚资料", "当前输入")
        self.db.commit()
        message = str(self.submit("海豚资料"))
        self.assertIn("新海豚资料", message)
        self.assertNotIn("旧海豚资料", message)
        self.assertEqual(self.review.call_count, 1)
        self.assertNotIn(
            "旧海豚资料", memory_io.call(self.db, "recall", {"query": "海豚资料"})
        )
        self.assertIn("旧海豚资料", memory_io.call(self.db, "recall", {"query": "#1"}))
        record = sample(self.db, 3)
        self.assertEqual(record["packets"][0]["items"][0]["library"], record["library"])

        def mock_review(db, home, folder, prompt):
            self.assertNotIn("旧海豚资料", prompt)
            return {"slots": []}

        native.evaluate(self.db, self.folder, self.root, 3, mock_review)

    def test_no_hiding_user_or_changed_record(self):
        with self.db:
            long_memory.add(self.db, "old", "E", "旧海豚资料", "历史用户")
            long_memory.add(self.db, "edit", "B", "更新的内容", "本体记录")
        config = {
            "retired": {
                "1": library.digest("旧海豚资料"),
                "2": library.digest("其他内容"),
            }
        }
        self.assertEqual(library.active_ids(self.db, config, [1, 2]), [1, 2])
        self.assertCountEqual(
            [r.id for r in library.current(native.visible(self.db, 3), config)], [1, 2]
        )

    def test_corrupt_cache_no_fallback_or_crash(self):
        cache = self.root / "research/memory/Tools/artifacts/memory.sqlite"
        cache.parent.mkdir(parents=True)
        cache.write_bytes(b"broken")
        self.journal.write_text("broken")
        self.assertEqual(library.lookup("海豚资料"), [])
        self.assertIsNone(self.submit("海豚资料"))
        self.review.assert_not_called()

    def test_classic_retired_id_and_direct_references(self):
        with self.db:
            self.db.execute("UPDATE meta SET value='classic' WHERE key='luna_mode'")
            long_memory.add(self.db, "old", "B", "旧海豚资料", "本体记录")
        with patch.object(memory_io, "associate", return_value=[1]) as associate:
            msg = self.submit("海豚资料")
        self.assertNotIn("旧海豚资料", associate.call_args.args[-1])
        self.assertNotIn("#1", str(msg))
        self.assertIn("correct", str(msg))
        info = json.loads(
            self.db.execute("SELECT value FROM meta WHERE key='last'").fetchone()[0]
        )
        self.assertEqual(info["ids"], [])
        self.assertEqual(info["library"][0]["ref"], "b")
        self.review.assert_not_called()

    def test_real_inventory_and_read_counts(self):
        with self.db:
            long_memory.add(self.db, "old", "B", "旧海豚资料", "本体记录")
        self.submit("海豚资料")
        memory_io.call(self.db, "recall", {"query": "#1"})
        memory_io.call(self.db, "recall", {"query": "@library 海豚资料"})
        memory_io.call(self.db, "recall", {"query": "@library 买菜"})
        memory_io.count_read(self.db, 1, "number")
        reads = dict(
            self.db.execute("SELECT key,value FROM meta WHERE key LIKE 'reads:%'")
        )
        self.assertEqual(list(reads), ["reads:2"])
        self.assertEqual(json.loads(reads["reads:2"]), {"number": 1, "library": 1})
        summary = inventory(self.db, self.folder, "workspace")
        self.assertEqual(summary["inputs"], 1)
        self.assertEqual(summary["retired"], 1)
        self.assertEqual(summary["catalogue"]["journal"], 1)
        self.assertIsNone(summary["catalogue"]["papers"])
        self.config.unlink()
        self.assertIsNone(inventory(self.db, self.folder, "classic")["catalogue"])

    def test_index_counts_distinct_papers_and_current_journal(self):
        cache = self.root / "research/memory/Tools/artifacts/memory.sqlite"
        cache.parent.mkdir(parents=True)
        with closing(sqlite3.connect(cache)) as conn:
            conn.executescript("""
                CREATE TABLE docs(kind,label,ref);
                INSERT INTO docs VALUES ('paper','P1','a.md'), ('paper','P2','a.md'),
                ('repo','tools','b'),('symbol','tool','c'),('code','index','d');
            """)
        result = inventory(self.db, self.folder, "classic")["catalogue"]
        self.assertEqual(
            result,
            {"papers": 1, "repos": 1, "code": 2, "journal": 1, "automatic": True},
        )
