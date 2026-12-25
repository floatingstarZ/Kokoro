"""Offline checks only. Never use live sessions or credentials here."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from luna_trial import CASES, Memory, local, score, setup


class Trial(unittest.TestCase):
    def test_alias_expansion_is_private_search_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            docs = setup(root)
            with Memory(root, "b" * 32, "书稿") as mem:
                before = local(mem, docs, {})
                after = local(mem, docs, {"#5": "素食餐馆", "S9": "素食餐馆"})
                self.assertEqual(before[1]["keys"], [])
                self.assertEqual(after[1]["keys"], ["#5"])
                self.assertNotIn("素食餐馆", mem._lookup("#5"))
                self.assertEqual(before[1]["keys"], local(mem, docs, {})[1]["keys"])
                self.assertEqual(
                    mem.db.execute("SELECT count(*) FROM board.summary").fetchone()[0],
                    1,
                )

    def test_only_answers_with_visible_citations_count(self):
        case = CASES[2]

        def scored(answer, refs, visible):
            return score(
                [{"keys": visible}],
                {"rows": [{"n": 1, "answer": answer, "ids": refs}]},
                [case],
            )[0]["correct"]

        self.assertTrue(scored("页码 / 插图", case[3], case[3]))
        self.assertFalse(scored("页码/插图", case[3], ["#1"]))
        self.assertFalse(scored("页码/插图", ["#1"], case[3]))
        self.assertFalse(scored("插图/页码", case[3], case[3]))

    def test_abstention_and_incomplete_batches(self):
        reply = {"rows": [{"n": 1, "answer": "", "ids": []}]}
        self.assertTrue(score([{"keys": ["#7"]}], reply, [CASES[3]])[0]["correct"])
        self.assertFalse(score([{"keys": []}], reply, [CASES[1]])[0]["correct"])
        with self.assertRaises(ValueError):
            score([{"keys": []}], reply, CASES)
