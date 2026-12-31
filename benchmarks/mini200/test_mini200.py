"""Offline invariants. All new score records are synthetic and temporary."""

import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import panel, score
else:
    import panel
    import score


class PanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.all = panel.frozen()
        cls.train = [r for r in cls.all if r["split"] == "train"]

    def test_baselines(self):
        self.assertEqual(
            panel.summaries(self.all), (panel.HERE / "baselines.csv").read_bytes()
        )
        self.assertFalse(set(panel.PROBES) & set(panel.REFERENCES))
        with (panel.HERE / "baselines.csv").open() as fp:
            test = {r["method"]: r for r in csv.DictReader(fp) if r["split"] == "test"}
        self.assertEqual(len(test), 8)
        self.assertEqual(test["mem0"]["index"], "68.125000")
        self.assertEqual(test["native"]["index"], "48.875000")
        self.assertEqual(test["upstream"]["index"], "68.533333")
        self.assertEqual(test["W2"]["invalid"], "1")

    def test_integrity(self):
        for change in ("digest", "deletion"):
            lock = panel.load(panel.HERE / "lock.json")
            if change == "digest":
                lock["sha256"]["panel.csv"] = "0" * 64
            else:
                del lock["sha256"]["panel.csv"]
            with (
                patch.object(panel, "load", return_value=lock),
                self.assertRaises(ValueError),
            ):
                panel.frozen()

    def test_cross_split_history(self):
        rows = [dict(r) for r in self.all]
        val = next(r for r in rows if r["split"] == "val" and r["suite"] == "long")
        val["history"] = self.train[0]["history"]
        with self.assertRaisesRegex(ValueError, "history reused"):
            panel.verify_members(rows)

    def test_isolated_ids(self):
        seen = set()
        for split in ("train", "val", "test"):
            result = panel.keys(split)
            self.assertEqual(len(result), 5 * panel.SIZES[split])
            for row in result:
                self.assertEqual(set(row), {"suite", "key", "qid"})
                self.assertNotIn(row["key"], seen)
                seen.add(row["key"])
        with self.assertRaisesRegex(ValueError, "requires --amb"):
            panel.keys("fresh")

    def ledger(self, edits=None, take=None, track="M20"):
        records = [
            {
                "key": x["key"],
                "score": 0.5 if x["suite"] == "beam" else 1,
                "invalid": 0,
                "agent_tokens": 2500,
                "judge_tokens": 250,
                "memory_tokens": 500,
                "skill_tokens": 44,
                "tool_calls": 2,
                "model_calls": 3,
                "elapsed_ms": (i + 1) * 100,
            }
            for i, x in enumerate(self.train)
        ]
        if edits:
            records[0].update(edits)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.csv"
            path.write_bytes(panel.table(records[:take], score.FIELDS))
            return score.read(path, self.train, track)

    def test_wrong_rows(self):
        for change in (
            {"key": self.train[1]["key"]},
            {"key": self.all[-1]["key"]},
            {"score": "nan"},
            {"score": 0.5},
            {"agent_tokens": -1},
            {"invalid": 1},
            {"tool_calls": 0},
            {"skill_tokens": 513},
            {"memory_tokens": 4097},
            {"tool_calls": 21},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.ledger(change)
        with self.assertRaisesRegex(ValueError, "missing questions"):
            self.ledger(take=49)
        self.assertEqual(len(self.ledger({"memory_tokens": 8192}, track="Open")), 50)

    def test_metrics(self):
        run = self.ledger({"score": 0, "invalid": 1})
        a = score.summary(self.train, run)
        self.assertEqual((a["index"], a["invalid"], a["p95_ms"]), (88, 1, 4800))
        self.assertEqual(a["mean"]["qa_tokens"], 2750)
        ref = self.ledger()
        for connected, count in ((False, 10), (True, 6)):
            b = score.paired(self.train, run, ref, connected=connected)
            self.assertEqual(
                (b["wins"], b["ties"], b["losses"], b["delta_pp"]), (0, 49, 1, -2)
            )
            self.assertEqual(b["clusters"]["long"], count)
            self.assertLessEqual(b["cluster_95_pp"][1], 0)


if __name__ == "__main__":
    unittest.main()
