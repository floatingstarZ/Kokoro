"""Offline conformance checks. All constructed answers and judge decisions are synthetic."""

from __future__ import annotations

import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from . import data, replay, scoring
from .__main__ import offline
from .audit import census
from .data import DET, EVENT, HOME, LME, PAPER, REC, SUM, digest, parse, read
from .protocol import chunks, dated_turns, judge_prompts, reader_prompt
from .scoring import automatic, grade, judge_value
from .selection import PROJECTION, old_questions, question_key, select

ICL = "icl_nlu_8296shot_balance"
RULER = "ruler_qa1_197K"
CR = "factconsolidation_mh_262k"
BOOK = {"source": SUM, "gold": ["Expert summary"], "keypoints": ["One", "Two"]}
CHAT = {
    "source": LME,
    "gold": ["Green"],
    "question": "Which colour?",
    "question_type": "single-session-user",
    "question_id": "x",
}
COUNTS = {"fluency": 1, "precision": 2, "sentence_count": 2, "recall": 1}


class Metrics(unittest.TestCase):
    def test_substring_forms(self):
        self.assertEqual(automatic(RULER, ["New York", "New-York"], "in NEWYORK."), 1)
        self.assertEqual(automatic(CR, ["the hills"], "Analysis\nAnswer: Hills!"), 1)
        self.assertEqual(automatic(EVENT, ["green"], "red\ngreen"), 0)
        self.assertEqual(automatic(EVENT, ["green"], "red\nAnswer: green"), 1)
        # A true substring, even when not a stand-alone word.
        self.assertEqual(automatic(RULER, ["yes"], "yesterday"), 1)

    def test_strict_answer_parsing(self):
        self.assertIn("label: {label}", reader_prompt(ICL, "input"))
        self.assertEqual(automatic(ICL, ["43"], "label: 43"), 0)
        self.assertEqual(automatic(ICL, ["43"], "Answer: 43\nother"), 1)
        self.assertEqual(automatic(DET, ["B. Pearl"], "Answer: B. Pearl"), 1)
        self.assertEqual(automatic(DET, ["B. Pearl"], '{"answer":"B. Pearl"}'), 0)
        with self.assertRaises(ValueError):
            automatic(SUM, ["green"], "green")

    def test_movie_cutoff_and_tie(self):
        titles = {1: "Moon", 2: "Blues", 3: "Bear", 4: "Pear"}
        with patch.object(scoring, "movie_catalog", return_value=(titles, sorted(titles.values()))):
            scoring.nearest.cache_clear()
            self.assertEqual(scoring.nearest("Dear"), "Bear")
            answer = "list\n1. Mon (2020)\n2. Pear\n3. Moon\n4. Moon\n5. Moon\n6. Blues"
            self.assertEqual(automatic(REC, ["1", "2"], answer), 0.5)
            self.assertEqual(automatic(REC, ["1", "2"], "Moon, Blues"), 1)
            scoring.nearest.cache_clear()

    def test_judge_requests(self):
        raw = judge_prompts(CHAT, "Prediction")
        self.assertIn("['Green']", raw["correct"])
        self.assertIn(
            "unanswerable", judge_prompts(dict(CHAT, question_id="z_abs"), "x")["correct"]
        )
        for kind, marker in [
            ("temporal-reasoning", "off-by-one"),
            ("knowledge-update", "updated answer"),
            ("single-session-preference", "Rubric"),
        ]:
            self.assertIn(marker, judge_prompts(dict(CHAT, question_type=kind), "x")["correct"])
        tasks = judge_prompts(BOOK, "Prediction")
        self.assertEqual(set(tasks), {"fluency", "precision", "recall"})
        self.assertIn("1. One\n2. Two", tasks["recall"])
        self.assertIn("Expert summary", tasks["precision"])

    def test_summary_quality(self):
        self.assertAlmostEqual(judge_value(BOOK, COUNTS), 2 / 3)
        self.assertEqual(judge_value(BOOK, dict(COUNTS, fluency=0)), 0)
        self.assertEqual(judge_value(BOOK, dict(COUNTS, precision=0, sentence_count=0)), 0)
        for bad in [
            {"recall": 3},
            {"precision": -1},
            {"sentence_count": 1},
            {"fluency": True},
            {"extra_score": 1},
            {"precision": 1.2},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                judge_value(BOOK, COUNTS | bad)
        with self.assertRaises(ValueError):
            judge_value(CHAT, {"correct": 1})

    def test_receipt_binding_and_coverage(self):
        keys = {"a": CHAT, "b": BOOK, "c": {"source": CR, "gold": ["pear"]}, "d": CHAT}
        sub = {"sample": "X", "outputs": {"a": "Something", "b": "A book", "c": "pear"}}
        req, report = grade("X", keys, sub)
        self.assertEqual(report["by_source"][LME]["states"], {"missing": 1, "pending_judge": 1})
        self.assertIsNone(report["by_source"][SUM]["mean_if_complete"])
        self.assertEqual(report["by_source"][CR]["mean_if_complete"], 1)
        self.assertNotIn("overall", report)
        receipt = {
            "request": digest(req),
            "policy": "synthetic",
            "decisions": {"a": {"correct": False}, "b": COUNTS},
        }
        _, done = grade("X", keys, sub, receipt)
        self.assertEqual(done["items"]["a"]["value"], 0)
        self.assertIsNone(done["by_source"][LME]["mean_if_complete"])
        self.assertAlmostEqual(done["items"]["b"]["value"], 2 / 3)
        with self.assertRaises(ValueError):
            grade("X", keys, sub, dict(receipt, decisions={"c": COUNTS}))
        sub["outputs"]["b"] = "Other answer"
        with self.assertRaises(ValueError):
            grade("X", keys, sub, receipt)

    def test_bad_submissions(self):
        for bad in ['{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}']:
            with self.assertRaises(ValueError):
                parse(bad)
        for bad in [
            {"sample": "Y", "outputs": {}},
            {"sample": "X", "outputs": {"z": "x"}},
            {"sample": "X", "outputs": {"a": False}},
            {"sample": "X", "outputs": []},
            {"sample": "X", "outputs": {}, "notes": {}},
        ]:
            with self.assertRaises(ValueError):
                grade("X", {"a": CHAT}, bad)


class Population(unittest.TestCase):
    def test_source_counts(self):
        counts = census()
        for scope, expected in [
            ("release", (22, 146, 136, 3671, 2231)),
            ("table6", (14, 130, 123, 2071, 1431)),
        ]:
            self.assertEqual(
                tuple(
                    counts[scope][k]
                    for k in ("sources", "rows", "contexts", "questions", "distinct_qa_pair_ids")
                ),
                expected,
            )
        self.assertEqual(counts["sstar"]["later_session"], 294)
        self.assertEqual(counts["sstar"]["reference_sessions_found_asof"], 276)
        self.assertEqual(counts["sstar"]["reference_sessions_found_full"], 299)
        self.assertEqual(
            counts["table6"]["metric_counts"],
            {
                "substring_exact_match": 900,
                "exact_match": 571,
                "fluency_x_f1": 100,
                "judge_binary": 300,
                "recall@5": 200,
            },
        )

    def test_old_cr_and_projection(self):
        records = list(data.rows(PROJECTION))
        old = old_questions(records)
        self.assertEqual(len(old), 32)
        for _, _, row in records:
            self.assertEqual(set(row), {"questions", "metadata"})
            self.assertEqual(set(row["metadata"]), {"source", "question_ids"})
        plan = select("test", 10, False)
        self.assertEqual(plan, select("test", 10, False))
        self.assertEqual(len(plan["locations"]), 140)
        cr = {i: r["questions"] for split, i, r in records if split == "Conflict_Resolution"}
        self.assertTrue(
            all(
                question_key(cr[i][j]) not in old
                for split, i, j in plan["locations"]
                if split == "Conflict_Resolution"
            )
        )
        with self.assertRaises(ValueError):
            select("bad", 72, False)

    def test_local_guards(self):
        for name in ("../path", "../../other", "", "foo/bar", "/abs"):
            with self.assertRaises(ValueError):
                replay.panel_path(name)
        with tempfile.TemporaryDirectory(dir=HOME) as directory:
            path = Path(directory) / "stub"
            path.write_text("wrong")
            with (
                patch.object(data, "source_file", return_value=path),
                self.assertRaises(ValueError),
            ):
                data.verified("dataset", "README.md")

    def test_packing_and_temporal_boundaries(self):
        self.assertEqual(
            list(chunks("One two three four five. Next.", 1)), ["One two three four five.", "Next."]
        )
        times = [f"2022/01/0{i} (Mon) 00:00" for i in range(1, 4)]
        context = []
        for stamp, text in zip(times, ["early", "middle", "future"], strict=True):
            context.extend(["Chat Time: " + stamp, [{"role": "user", "content": text}]])
        meta = {"source": LME, "question_dates": times[1::-1]}
        row = {
            "metadata": meta,
            "context": repr(context),
            "questions": ["Current Date: " + d + ", ask" for d in meta["question_dates"]],
        }
        with patch.object(replay, "_batches", return_value=[("test", 0, row, [0, 1])]):
            events = list(replay.build_events([], "asof"))
            self.assertEqual(
                [e["op"] for e in events], ["reset", "write", "query", "write", "query"]
            )
            self.assertEqual([events[2]["through"], events[4]["through"]], [1, 2])
            self.assertNotIn("future", repr(events))
            full = list(replay.build_events([], "table6"))
            self.assertIn("future", full[1]["content"])
            self.assertEqual(
                {e["id"] for e in events if e["op"] == "query"},
                {e["id"] for e in full if e["op"] == "query"},
            )
        context[1][0]["has_answer"] = True
        with self.assertRaises(ValueError):
            list(dated_turns(repr(context)))

    def test_blind_round_trip_and_corruption(self):
        plan = select("unit-smoke", 1, False)
        with tempfile.TemporaryDirectory(dir=HOME) as tmp:
            root = Path(tmp)
            manifest = replay.write_panel(root, plan, "asof")
            self.assertEqual(replay.verify_panel(root), manifest)
            keys = read(root / "private/key.json")
            self.assertEqual(set(k["source"] for k in keys.values()), set(PAPER))
            blind = root / "blind"
            template = read(blind / "template.json")
            self.assertEqual(set(template["outputs"]), set(keys))
            counts = Counter()
            for e in replay.replay(blind, manifest["sample"]):
                counts[e["op"]] += 1
                self.assertFalse(
                    set(e)
                    & {
                        "question_id",
                        "qa_pair_id",
                        "gold",
                        "answers",
                        "keypoints",
                        "source",
                        "question_type",
                        "metadata",
                        "has_answer",
                        "demo",
                    }
                )
            self.assertEqual(counts["query"], 14)
            self.assertEqual(counts["reset"], 14)
            self.assertGreater(counts["write"], counts["reset"])
            blank = grade(manifest["sample"], keys, template)[1]
            self.assertEqual({r["state"] for r in blank["items"].values()}, {"blank"})
            outputs = dict.fromkeys(keys, "synthetic test only")
            req, report = grade(manifest["sample"], keys, dict(template, outputs=outputs))
            self.assertEqual(sum(map(len, req["prompts"].values())), 4)
            self.assertEqual(
                Counter(r["state"] for r in report["items"].values()),
                {"graded": 12, "pending_judge": 2},
            )
            with self.assertRaises(ValueError):
                next(replay.replay(blind, "wrong"))
            (root / "private/key.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                replay.verify_panel(root)
            with (blind / "events.jsonl").open("ab") as stream:
                stream.write(b"\n")
            with self.assertRaises(ValueError):
                next(replay.replay(blind))


if __name__ == "__main__":
    sys.addaudithook(offline)
    unittest.main(verbosity=2)
