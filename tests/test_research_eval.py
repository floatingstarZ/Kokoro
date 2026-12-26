import json
import unittest
from collections import defaultdict

from kokoro.core.research_eval import cases, score


class ResearchEvalTests(unittest.TestCase):
    def test_splits_are_independent_and_json_round_trip(self):
        dev = cases("dev")
        test = cases("test")
        self.assertNotEqual(dev, test)
        self.assertTrue({row["group"] for row in dev}.isdisjoint(row["group"] for row in test))
        for rows in (dev, test):
            self.assertEqual(rows, json.loads(json.dumps(rows, ensure_ascii=False)))

        original_dev = cases("dev")
        original_test = cases("test")
        dev[0]["item"]["question"] = "changed outside"
        dev[0]["item"]["evidence"].clear()
        dev[0]["answer"] = "changed outside"
        dev.clear()
        test[0]["item"]["question"] = "changed outside"
        self.assertEqual(original_dev, cases("dev"))
        self.assertEqual(original_test, cases("test"))

    def test_each_group_has_three_variants_with_one_question(self):
        for split in ("dev", "test"):
            grouped = defaultdict(list)
            for row in cases(split):
                grouped[row["group"]].append(row["item"]["question"])
            self.assertGreaterEqual(len(grouped), 2)
            for questions in grouped.values():
                self.assertEqual(len(questions), 3)
                self.assertEqual(len(set(questions)), 1)

    def test_answers_are_unique_citations_to_user_evidence_or_none(self):
        for split in ("dev", "test"):
            for row in cases(split):
                answer = row["answer"]
                if answer is None:
                    continue
                cited = [entry for entry in row["item"]["evidence"] if entry["id"] == answer]
                self.assertEqual(len(cited), 1)
                self.assertEqual(cited[0]["role"], "user")

    def test_candidate_item_does_not_expose_answer_or_group(self):
        for split in ("dev", "test"):
            for row in cases(split):
                item = row["item"]
                self.assertEqual(set(item), {"question", "evidence"})
                self.assertNotIn("answer", item)
                self.assertNotIn("group", item)
                for entry in item["evidence"]:
                    self.assertNotIn("answer", entry)
                    self.assertNotIn("group", entry)

    def test_score_all_correct(self):
        rows = cases("dev")
        result = score(rows, [row["answer"] for row in rows])
        self.assertEqual(
            result,
            {
                "correct": len(rows),
                "total": len(rows),
                "groups_correct": len({row["group"] for row in rows}),
                "groups_total": len({row["group"] for row in rows}),
            },
        )

    def test_score_one_wrong_marks_its_group_wrong(self):
        rows = cases("dev")
        predictions = [row["answer"] for row in rows]
        predictions[0] = "not-a-citation"
        result = score(rows, predictions)
        self.assertEqual(result["correct"], len(rows) - 1)
        self.assertEqual(result["groups_correct"], len({row["group"] for row in rows}) - 1)

    def test_score_all_abstain(self):
        rows = cases("test")
        result = score(rows, [None] * len(rows))
        self.assertEqual(result["correct"], sum(row["answer"] is None for row in rows))
        self.assertEqual(result["total"], len(rows))
        self.assertEqual(result["groups_correct"], 0)
        self.assertEqual(result["groups_total"], len({row["group"] for row in rows}))

    def test_rejects_length_mismatch_and_invalid_prediction_types(self):
        rows = cases("dev")
        with self.assertRaises(ValueError):
            score(rows, [])
        for invalid in (1, False, [], {}):
            predictions = [row["answer"] for row in rows]
            predictions[0] = invalid
            with self.subTest(invalid_type=type(invalid).__name__), self.assertRaises(TypeError):
                score(rows, predictions)

    def test_rejects_unknown_split(self):
        for split in ("validation", None):
            with self.subTest(split_type=type(split).__name__), self.assertRaises(ValueError):
                cases(split)


if __name__ == "__main__":
    unittest.main()
