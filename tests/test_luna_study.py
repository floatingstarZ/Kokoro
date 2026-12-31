"""No dataset, live inference, network or open source model weights are required."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

LAB = Path(__file__).resolve().parents[1] / "experiments" / "003_luna_memory"
sys.path.insert(0, str(LAB))
try:
    import audit
    import controls
    import legacy
    import model
    import study
    import summarize
finally:
    sys.path.remove(str(LAB))


class Scoring(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_direct_integers_and_abstentions_are_deterministic(self):
        jobs = {
            i: audit.job("When?", x) for i, x in enumerate([20, " 20\n", "-12", 0, None, "No answer.", ""])
        }
        with patch.object(model, "infer", side_effect=AssertionError("should not ask the model")):
            result, refs = audit.normalize(jobs, self.out, live=True)
        self.assertEqual(list(result.values()), [20, 20, -12, 0, None, None, None])
        self.assertEqual(set(refs.values()), {"literal"})
        self.assertEqual(audit.score(20, 20), 1)
        for value in (None, True, False, 1.0, "1"):
            self.assertEqual(audit.score(value, 1), 0)
        with self.assertRaises(ValueError):
            audit.job("?", True)
        with self.assertRaises(ValueError):
            audit.score(1, True)

    def test_prose_blinding_and_deduplication(self):
        jobs = {k: audit.job("Question", "I counted six.") for k in ("system_a", "system_b")}

        def fake(prompt, schema):
            self.assertNotIn("system_a", prompt)
            self.assertEqual(
                json.loads(prompt.splitlines()[-1]), {"question": "Question", "response": "I counted six."}
            )
            return dict(output=dict(value=6), seconds=0.1)

        with patch.object(model, "infer", side_effect=fake) as infer:
            result, refs = audit.normalize(jobs, self.out, live=True)
            self.assertEqual(infer.call_count, 1)
        self.assertEqual(len(set(refs.values())), 1)
        self.assertEqual(result, {"system_a": 6, "system_b": 6})
        self.assertEqual(audit.normalize(jobs, self.out)[0], result)
        self.assertEqual(summarize.cached_output(self.out, refs["system_a"]), {"value": 6})
        with self.assertRaises(ValueError):
            summarize.cached_output(self.out, "../outside")
        file = next(self.out.glob("*.json"))
        d = json.loads(file.read_text())
        d["output"]["value"] = 99
        file.write_text(json.dumps(d))
        with self.assertRaises(ValueError):
            audit.normalize(jobs, self.out)
        with self.assertRaises(ValueError):
            summarize.cached_output(self.out, refs["system_b"])
        with self.assertRaises(FileNotFoundError):
            audit.normalize({1: audit.job("Changed", "Six.")}, self.out)
        with self.assertRaises(ValueError):
            audit.values({1: {"output": {"value": True}}})

    def test_panel_and_pair_integrity(self):
        ids = json.loads(audit.PANEL.read_text())
        archived = legacy.historical(legacy.ARCHIVE)
        self.assertEqual(len(ids), 34)
        self.assertEqual(set(ids), set(archived))
        for k, n in [("mixed", 7), ("user", 12)]:
            self.assertEqual(sum(row[k]["old"] for row in archived.values()), n)
        pairs = summarize.paired(dict.fromkeys(range(7), 0), {i: int(i < 5) for i in range(7)})
        self.assertEqual((pairs["wins"], pairs["losses"], pairs["p"]), (5, 0, 0.0625))
        self.assertEqual(summarize.paired({1: 1}, {1: 1})["p"], 1)
        with self.assertRaises(ValueError):
            summarize.paired({1: 1}, {2: 0})
        with self.assertRaises(ValueError):
            audit.unique([{"id": "a"}, {"id": "a"}], "id")
        with self.assertRaises(ValueError):
            audit.panel(legacy.ARCHIVE)
        spans = dict(
            q=dict(
                marked=[[1, 2]],
                luna=[[1, 2]],
                marked_sessions=[1],
                intact=dict(mixed=[], user=[], luna=[[1, 2]]),
            )
        )
        answers = dict(q=dict(sessions=[1], correct=1))
        counts = summarize.evidence_counts(spans, {"q": {"required": [1, 3]}}, answers)
        self.assertEqual(counts["sessions_without_span"], {"q": [3]})
        self.assertEqual(counts["complete_correct"], 1)
        self.assertEqual(counts["intact"], {"mixed": 0, "user": 0, "luna": 1})
        spans["q"]["luna"] = [[2, 1]]
        with self.assertRaises(ValueError):
            summarize.evidence_counts(spans, {"q": {"required": [1, 3]}}, answers)

    def test_no_labels_or_session_identifiers_in_online_views(self):
        q = dict(
            haystack_dates=["today"],
            haystack_session_ids=["answer_marker"],
            answer="secret_gold",
            haystack_sessions=[
                [
                    dict(content="What room?", role="user", has_answer=True),
                    dict(content="Old room", role="assistant", has_answer=False),
                ]
            ],
        )
        a = controls.online(q)
        b = study.turns(q["haystack_sessions"], q["haystack_dates"])
        self.assertEqual([r.role for r in a], ["assistant", "user"])
        self.assertEqual([r.role for r in b], ["user"])
        for records in (a, b):
            observed = json.dumps(study.adviser.observe("room", records))
            for forbidden in ("answer_marker", "secret_gold", "has_answer"):
                self.assertNotIn(forbidden, observed)
        self.assertNotIn("Old room", str(b))
        q["haystack_sessions"][0][0]["has_answer"] = False
        self.assertEqual(controls.online(q), a)
        self.assertEqual(study.turns(q["haystack_sessions"], q["haystack_dates"]), b)

    def test_delivery_diagnostic_preserves_both_revisions_without_relaxing_primary_budget(self):
        first = {"candidates": {"A": {"text": "a" * 500}}}
        second = {"candidates": {"A": {"text": "b" * 500}}}
        cold = {
            ("1", "fast"): (first, [7]),
            ("1", "review"): (second, [9]),
            ("2", "fast"): (first, [7]),
            ("2", "review"): (first, [7]),
            ("3", "fast"): (None, []),
            ("3", "review"): (None, []),
        }
        out = controls.delivered(cold)
        both, sources = out["1", "delivered"]
        self.assertEqual(sources, [7, 9])
        self.assertEqual([x["revision"] for x in both], [0, 1])
        self.assertEqual(controls.packet_size("delivered", both), 1000)
        self.assertEqual(out["2", "delivered"], (first, [7]))
        self.assertEqual(out["3", "delivered"], (None, []))
        self.assertNotIn("revision", first)
        with self.assertRaises(ValueError):
            controls.packet_size("review", both)
        with self.assertRaises(ValueError):
            controls.packet_size("delivered", list(reversed(both)))
        with self.assertRaises(ValueError):
            controls.packet_size("delivered", {"candidates": {"A": {"text": "x" * 501}}})
