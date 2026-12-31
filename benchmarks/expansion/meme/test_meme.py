"""Offline transport and scoring tests on a disposable pilot. No language model."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from . import __main__ as cli
from .adapter import PILOT, choose, load_driver, project
from .audit import audit
from .scoring import decision, exact, judge_requests, reader_requests, score, task_macro
from .sources import (
    CACHE,
    GATED,
    TASKS,
    audit_items,
    decode,
    encode,
    episodes,
    save,
    sha,
    source,
    templates,
)


class Trace:
    """A recorder, with no search or model. Return the prefix digest as a context sentinel."""

    def __init__(self):
        self.resets = self.writes = self.flushes = 0
        self.questions = []

    def reset(self):
        self.resets += 1
        self.sessions = []

    def ingest_session(self, session):
        self.writes += 1
        self.sessions.append(session)

    def finalize_ingest(self):
        self.flushes += 1

    def retrieve(self, question):
        self.questions.append(question)
        return sha(encode(self.sessions))


def fake_replies(readers, judges, gold):
    if judges is None:
        return {
            k: {
                "request_sha256": job["request_sha256"],
                "answer": "offline placeholder",
            }
            for k, job in readers.items()
        }
    replies = {}
    for k, job in judges.items():
        output = {"correct": True}
        if gold[k]["task"] == "Agg":
            output = {
                "results": [
                    {"value": v, "present": True}
                    for v in gold[k]["entity_values"].values()
                ]
            }
        replies[k] = {"request_sha256": job["request_sha256"], "output": output}
    return replies


class OfflineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = decode((PILOT / "private/selection.json").read_bytes())
        cls.driver = load_driver(
            PILOT / "driver", expected=cls.receipt["driver_sha256"]
        )
        cls.blind = cls.driver.blind
        cls.gold = decode((PILOT / "private/gold.json").read_bytes())
        cls.episodes = {e["episode_id"]: e for e in episodes()}
        cls.reader = reader_requests(cls.blind, dict.fromkeys(cls.blind, ""))
        cls.answers = fake_replies(cls.reader, None, cls.gold)
        cls.judges = judge_requests(cls.blind, cls.gold, cls.reader, cls.answers)
        cls.votes = fake_replies(cls.reader, cls.judges, cls.gold)

    def test_inventory_and_reference(self):
        report = audit()
        self.assertEqual(
            report["published_audit"]["unmatched"], {"v1.0": [], "v1.1": ["pl_041"] * 2}
        )
        self.assertEqual(report["published_audit"]["exact_replayed"], 24)
        for variant, n, pre, post in [
            ("filler32k", 100, 484, 684),
            ("nofiller", 100, 484, 684),
            ("filler128k", 40, 193, 273),
        ]:
            counts = report["variants"][variant]["v1.1"]
            self.assertEqual(
                (counts["episodes"], counts["before"]["n"], counts["after"]["n"]),
                (n, pre, post),
            )
        primary = report["variants"]["filler32k"]["v1.1"]
        shifted = report["variants"]["filler32k"]["retained_questions_with_new_index"]
        self.assertEqual(
            [sum(shifted[p].values()) for p in ("before", "after")], [24, 34]
        )
        self.assertEqual(
            primary["after"]["tasks"],
            {"ER": 100, "Agg": 100, "Tr": 100, "Del": 100, "Cas": 164, "Abs": 120},
        )
        self.assertEqual(
            primary["same_date_later_sessions"]["types"], {"evidence": 23, "filler": 4}
        )
        self.assertEqual(primary["unchanged_cascade"], ["pl_030"])

    def test_sample_is_order_and_label_independent(self):
        pool = {r["episode"] for r in audit_items()}
        # The chooser should not even need access to conversations, answers or prompt text.
        rows = [
            {
                "episode_id": k,
                "domain": e["domain"],
                "after_questions": {"questions": [None] * len(e["tasks"])},
            }
            for k, e in reversed(self.episodes.items())
        ]
        selected = choose(rows, pool)
        self.assertEqual(
            [r["episode_id"] for r in selected], self.receipt["episode_ids"]
        )
        self.assertTrue(set(self.receipt["episode_ids"]) <= pool)
        self.assertEqual(len(self.blind), 72)
        self.assertEqual(len(self.driver.history), 12)
        self.assertEqual(len(self.judges), 60)
        self.assertEqual(
            self.receipt["overlap"],
            {
                "remaining_episodes": 94,
                "shared_after_question_texts": 30,
                "shared_session_contents": {"evidence": 0, "filler": 13},
            },
        )

    def test_projection_and_prefix_replay(self):
        trace = Trace()
        contexts = self.driver.replay(trace)
        self.assertEqual((trace.resets, trace.writes, trace.flushes), (6, 132, 12))
        self.assertTrue(
            trace.questions == [case["query"] for case in self.blind.values()]
        )
        self.assertEqual(set(contexts), set(self.gold))
        for key, ref in self.gold.items():
            case = self.blind[key]
            self.assertRegex(key, r"^[0-9a-f]{24}$")
            self.assertRegex(case["user"], r"^[0-9a-f]{24}$")
            self.assertEqual(set(case), {"user", "query", "retrieval", "meta", "none"})
            self.assertEqual(set(case["meta"]), {"query_timestamp"})
            ep = self.episodes[ref["episode"]]
            block = ep[ref["phase"] + "_questions"]
            q = block["questions"][ref["index"]]
            self.assertTrue(
                case["query"] == case["retrieval"] == q["question"]
                and case["none"] == ""
            )
            self.assertTrue(
                list(q["entity_values"].items()) == list(ref["entity_values"].items())
            )
            prefix = ep["sessions"][: block["position_after_session"] + 1]
            # The raw conversation messages contain exactly role and content.
            expected = [
                {
                    "session_id": f"s{i:04d}",
                    "timestamp": s["timestamp"],
                    "conversation": s["conversation"],
                }
                for i, s in enumerate(prefix)
            ]
            self.assertEqual(contexts[key], sha(encode(expected)))
            self.assertTrue(
                all(
                    t[2] <= case["meta"]["query_timestamp"]
                    for t in self.driver.history[case["user"]]
                )
            )
            self.assertTrue(
                self.reader[key]["input"]
                == templates()["UNIFIED_ANSWER_PROMPT"].format(
                    context="", question=q["question"]
                )
            )
            if ref["before_id"]:
                self.assertNotEqual(case["user"], self.blind[ref["before_id"]]["user"])
                self.assertNotEqual(
                    self.reader[key]["request_sha256"],
                    self.reader[ref["before_id"]]["request_sha256"],
                )

    def test_injection_and_same_day_future(self):
        ep = deepcopy(self.episodes["pl_031"])
        block = ep["before_questions"]
        cut = block["position_after_session"]
        self.assertEqual(
            block["timestamp"][:10], ep["sessions"][cut + 1]["timestamp"][:10]
        )
        for s in ep["sessions"]:
            s["gold_facts"] = "DO_NOT_EXPORT"
            s["conversation"][0]["label"] = "DO_NOT_EXPORT"
        ep["sessions"][cut + 1]["conversation"][0]["content"] = "FUTURE_SENTINEL"
        driver, gold = project([ep], namespace="injection-test")
        self.assertTrue(
            all(b"DO_NOT_EXPORT" not in data for data in driver.files().values())
        )
        for k, r in gold.items():
            history = driver.history[driver.blind[k]["user"]]
            self.assertEqual(
                any(t[0] == "FUTURE_SENTINEL" for t in history), r["phase"] == "after"
            )
        block["position_after_session"] += 1
        with self.assertRaises(ValueError):
            project([ep], namespace="bad")

    def test_templates_and_er(self):
        self.assertTrue(exact("A  B", "prefix a\nB suffix"))
        self.assertFalse(exact("A B", "A new B"))
        for k, r in self.gold.items():
            if r["task"] == "ER":
                self.assertNotIn(k, self.judges)
                continue
            values = list(r["entity_values"].values())
            text = self.judges[k]["input"]
            if r["task"] == "Tr":
                self.assertIn(", ".join(values[0]), text)
            elif r["task"] == "Agg":
                self.assertIn(", ".join(f'"{v}"' for v in values), text)
            else:
                self.assertIn(values[0], text)
            if r["phase"] == "before":
                self.assertTrue(
                    text
                    == templates()["BEFORE_COMMON_PROMPT"].format(
                        question=self.blind[k]["query"],
                        gold=values[0],
                        agent_answer="offline placeholder",
                    )
                )

    def test_all_gate_states_and_pairing(self):
        votes = deepcopy(self.votes)
        cases = [
            (True, True, "real"),
            (False, True, "trivial"),
            (True, False, "knew_but_failed"),
            (False, False, "never_knew"),
        ]
        expected = {}
        for task in GATED:
            keys = [
                k
                for k, r in self.gold.items()
                if r["task"] == task and r["phase"] == "after"
            ]
            for k, (before, after, label) in zip(keys, cases):
                votes[self.gold[k]["before_id"]]["output"]["correct"] = before
                votes[k]["output"]["correct"] = after
                expected[k] = label
        result = score(self.blind, self.gold, self.reader, self.answers, votes)
        self.assertEqual(len(result["rows"]), 42)
        for key, label in expected.items():
            self.assertEqual(result["rows"][key]["pass_type"], label)
            self.assertEqual(result["rows"][key]["correct"], label == "real")
        for task in GATED:
            counts = result["tasks"][task]
            self.assertEqual(counts["correct"], counts["n"] - 3)
        wrong = deepcopy(self.gold)
        a, b = [
            k for k, ref in wrong.items() if ref["before_id"] and ref["task"] == "Cas"
        ][:2]
        wrong[a]["before_id"] = wrong[b]["before_id"]
        with self.assertRaises(ValueError):
            score(self.blind, wrong, self.reader, self.answers, votes)

    def test_agg_and_macro(self):
        key = next(k for k, r in self.gold.items() if r["task"] == "Agg")
        reply = deepcopy(self.votes[key]["output"])
        reply["results"][2]["present"] = False
        self.assertFalse(decision(self.gold[key], reply))
        reply["results"].reverse()
        with self.assertRaises(ValueError):
            decision(self.gold[key], reply)
        reply["results"].pop()
        with self.assertRaises(ValueError):
            decision(self.gold[key], reply)
        counts = {t: {"n": 1, "correct": 0} for t in TASKS}
        counts["Cas"] = {"n": 10, "correct": 10}
        self.assertAlmostEqual(task_macro(counts), 1 / 6)
        del counts["Abs"]
        with self.assertRaises(ValueError):
            task_macro(counts)

    def test_reject_missing_stale_and_non_boolean(self):
        key = next(k for k in self.judges if self.gold[k]["task"] == "Tr")
        for invalid in (
            {},
            {**self.votes, "extra": {}},
            {**self.votes, key: {"request_sha256": "stale", "output": {}}},
            {**self.votes, key: dict(self.votes[key], output={"correct": "false"})},
        ):
            with self.assertRaises(ValueError):
                score(self.blind, self.gold, self.reader, self.answers, invalid)
        for invalid in (
            {},
            {**self.answers, key: dict(self.answers[key], answer="   ")},
        ):
            with self.assertRaises(ValueError):
                judge_requests(self.blind, self.gold, self.reader, invalid)
        with self.assertRaises(ValueError):
            decode(b'{"x":true,"x":false}')

    def test_input_drift(self):
        with (
            patch.object(Path, "read_bytes", return_value=b"changed"),
            self.assertRaises(ValueError),
        ):
            source("v1.1", "meme_filler32k.json")
        with self.assertRaises(ValueError):
            load_driver(PILOT / "driver", expected="wrong")
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            target = Path(tmp) / "artifact"
            save(target, b"old")
            with self.assertRaises(ValueError):
                save(target, b"new")
            self.assertEqual(target.read_bytes(), b"old")

    def test_offline_exchange(self):
        with (
            tempfile.TemporaryDirectory(dir=CACHE) as tmp,
            patch.object(cli, "CACHE", Path(tmp)),
        ):
            root = Path(tmp) / "replay" / "fake"
            save(root / "contexts.json", encode(dict.fromkeys(self.blind, "")))
            self.assertEqual(cli.stage("reader", "fake"), 72)
            save(root / "answers.json", encode(self.answers))
            self.assertEqual(cli.stage("judge", "fake"), 60)
            save(root / "judgments.json", encode(self.votes))
            altered = deepcopy(self.answers)
            er = next(
                k
                for k in self.gold
                if self.gold[k]["task"] == "ER" and self.gold[k]["phase"] == "after"
            )
            altered[er]["answer"] = "modified after scoring inputs sealed"
            (root / "answers.json").write_bytes(encode(altered))
            with self.assertRaisesRegex(ValueError, "answer_receipt"):
                cli.stage("score", "fake")
            (root / "answers.json").write_bytes(encode(self.answers))
            self.assertEqual(cli.stage("score", "fake"), 42)
            self.assertEqual(cli.stage("score", "fake"), 42)
            self.assertEqual(
                decode((root / "scores.json").read_bytes())["status"], "pilot-only"
            )
            with self.assertRaises(ValueError):
                cli.stage("reader", "../unsafe")
