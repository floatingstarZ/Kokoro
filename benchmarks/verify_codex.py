"""Read-only independent checks of completed Codex batches. No model or upstream service."""

import json
import unittest
from collections import Counter, defaultdict
from unittest.mock import patch

import codex_reader
from codex_reader import BASE, HERE, QA, read


class PilotTest(unittest.TestCase):
    def test_predictions(self):
        catalog = json.loads((HERE / "leaderboard/references.js").read_text()[18:-2])
        report = catalog["codex"]
        all_events = set()
        for suite, count in [("pm14", 14), ("replay", 20)]:
            if suite == "pm14":
                gold = {
                    k: v["gold"]
                    for k, v in read(QA.parents[1] / "judge/key.json").items()
                    if v["suite"] == "PersonaMem-v2"
                }
            else:
                gold = read(BASE / "replay/key.json")
            self.assertEqual(len(gold), count)
            arms = defaultdict(dict)
            for path in (BASE / suite / "runs").glob("*.json"):
                record = read(path)
                spec = record["spec"]
                entry = record["attempts"][-1]
                self.assertNotIn(entry["event_sha"], all_events)
                all_events.add(entry["event_sha"])
                self.assertEqual(entry["items"], ["agent_message"])
                arm = spec["arm"]
                qid = spec["qid"]
                self.assertNotIn(qid, arms[arm])
                arms[arm][qid] = entry["prediction"]
            rows = report["panels"][suite]["rows"]
            self.assertEqual(set(rows), set(arms))
            for arm, pred in arms.items():
                r = rows[arm]
                self.assertEqual(pred.keys(), gold.keys())
                pairs = Counter(
                    (arms["none"][k] == v, pred[k] == v) for k, v in gold.items()
                )
                self.assertEqual(r["wins"], pairs[False, True])
                self.assertEqual(r["losses"], pairs[True, False])
                self.assertEqual(r["hits"], pairs[True, True] + pairs[False, True])
                self.assertEqual(r["failures"], sum(p is None for p in pred.values()))
                if suite == "replay":
                    self.assertEqual(
                        r["sensitivity"],
                        [
                            sum(
                                pred[k] == v
                                for k, v in gold.items()
                                if k != "2bfdcdc8-1052-4c38-902f-1a023d41509d"
                            ),
                            19,
                        ],
                    )
        self.assertEqual(len(all_events), 184)

    def test_reuse(self):
        # A missing cache entry must fail this test instead of causing a paid rerun.
        with patch.object(
            codex_reader, "attempt", side_effect=AssertionError("cache missed")
        ) as invoke:
            for suite in ["pm14", "replay"]:
                for path in (BASE / suite / "runs").glob("*.json"):
                    codex_reader.execute((read(path)["spec"], "unused"))
            invoke.assert_not_called()

    def test_bad_cache(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        src = next((BASE / "pm14/runs").glob("*.json"))
        with TemporaryDirectory() as tmp, patch.object(codex_reader, "BASE", Path(tmp)):
            changed = read(src)
            changed["attempts"][0]["usage"]["input_tokens"] += 1
            codex_reader.save(Path(tmp) / "pm14/runs" / src.name, changed)
            with self.assertRaisesRegex(ValueError, "cache mismatch"):
                codex_reader.execute((changed["spec"], "unused"))


if __name__ == "__main__":
    unittest.main()
