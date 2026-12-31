"""Synthetic interface tests. Uses only reviewed, hash-checked definitions from EverOS."""

from __future__ import annotations

import ast
import asyncio
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
import io
from pathlib import PurePosixPath
import sys
from types import SimpleNamespace as Obj
import unittest

import adapter
import offline

STAMP = "2023-02-01T11:00:00+00:00"
HISTORY = [("first", "user", STAMP), ("second", "assistant", STAMP)]
QUERY = "Which day?"


def blind(slot=0):
    return adapter.prepare_blind(HISTORY, retrieval=QUERY, query_timestamp=STAMP, slot=slot)


def result(slot=0):
    return dict(
        query=QUERY, conversation_id=f"longmemeval_{slot}",
        results=[dict(content="Monday", score=0.9, metadata=dict(subject="Plan"))],
        retrieval_metadata=dict(
            final_count=1, reasoning="never forward",
            formatted_context="Episodes memories for conversation between user and assistant:\n\n    Plan: Monday\n---\n",
        ),
    )


class AdapterTests(unittest.TestCase):
    def test_blind_join(self):
        requests = {"private_abs": blind(), "private2": blind(1)}
        batch = adapter.add_batch(list(requests.values()))
        self.assertNotIn("private", repr(batch))
        self.assertNotIn(QUERY, repr(batch))
        self.assertEqual([m.content for m in batch[0].messages], ["first", "second"])
        self.assertEqual(batch[1].messages[1].speaker_id, "assistant_longmemeval_1")
        rows = [result(1), result()]
        combined = adapter.contexts(requests, rows)
        self.assertEqual(combined["private_abs"], rows[1]["retrieval_metadata"]["formatted_context"])
        self.assertNotIn("private", str(list(combined.values())))
        for invalid in ([result()], [result(), result()], [result(1), result(5)]):
            with self.assertRaises(ValueError):
                adapter.contexts(requests, invalid)
        with self.assertRaises(ValueError):
            adapter.add_batch([blind(234)])

    def test_cutoff_and_roles(self):
        for invalid in (
            [], [("x", "system", STAMP)], [("x", "user", STAMP[:19])],
            [("x", "user", "2023-02-01T12:00:00Z")],
            HISTORY + [("x", "user", "2023-02-01T10:00:00Z")],
            [("x", "user", STAMP, "hidden annotation")],
        ):
            with self.assertRaises(ValueError):
                adapter.prepare_blind(invalid, retrieval=QUERY, query_timestamp=STAMP)

    def test_corrupt_readout(self):
        for changes in (
            {"query": "other"}, {"answer": "leak"}, {"results": []},
            {"results": result()["results"] * 11},
            {"retrieval_metadata": {"error": "index missing"}},
            {"retrieval_metadata": {"final_count": 1, "formatted_context": "unverified"}},
        ):
            with self.assertRaises(ValueError):
                adapter.read_context(blind(), result() | changes)
        bad = result()
        bad["results"][0]["score"] = float("nan")
        with self.assertRaises(ValueError):
            adapter.read_context(blind(), bad)

    def test_recount_no_majority_or_dropped_slots(self):
        item = dict(question_id="fixture", category="test",
                    llm_judgments=dict(judgment_1=True, judgment_2=False, judgment_3=True))
        report = dict(total_questions=1, correct=0, accuracy=2/3, metadata=dict(num_runs=3),
                      detailed_results={"default_group": [item]})
        expected = {"fixture": "test"}
        self.assertEqual(adapter.recount(report, expected)["correct_by_run"], [1, 0, 1])
        for change in ({"accuracy": 1}, {"detailed_results": {"x": [item, item]}},
                       {"detailed_results": {}}, {"metadata": {"num_runs": 2}}):
            with self.assertRaises(ValueError):
                adapter.recount(report | change, expected)
        for bad in ({"judgment_1": True}, dict(item["llm_judgments"], judgment_1="false")):
            invalid = {"x": [item | {"llm_judgments": bad}]}
            with self.assertRaises(ValueError):
                adapter.recount(report | {"detailed_results": invalid}, expected)


CORE = "adapters/evermemos/"
STAGE3 = CORE + "stage3_memory_retrivel.py"  # Spelling in the pinned repository.


def function(path, name, **fixtures):
    """Compile one named definition. No upstream module initialization or class decorators."""
    tree = offline.legacy_tree(path)
    if "." in name:
        cls, name = name.split(".")
        tree, = (c for c in tree.body if isinstance(c, ast.ClassDef) and c.name == cls)
    node, = (f for f in tree.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
             and f.name == name)
    node.decorator_list = []
    exec(compile(ast.Module([node], []), path, "exec"), fixtures)
    return fixtures[name]


def config():
    tree = offline.legacy_tree(CORE + "config.py")
    cls, = (n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ExperimentConfig")
    return Obj(**{x.target.id: x.value.value for x in cls.body
                  if isinstance(x, ast.AnnAssign) and isinstance(x.value, ast.Constant)})


class ReferenceTests(unittest.TestCase):
    def test_conversion_privileged(self):
        row = dict(question_id="fixture_abs", question=QUERY, question_type="multi-session",
                   question_date="2023/02/02 (Thu) 10:00", answer=42, answer_session_ids=["S"],
                   haystack_dates=["2023/02/01 (Wed) 11:00", "2023/02/01 (Wed) 11:01"],
                   haystack_session_ids=["S", "T"], haystack_sessions=[
                       [dict(role="user", content="a", has_answer=True),
                        dict(role="assistant", content="b", has_answer=False),
                        dict(role="user", content="字"*8001)],
                       [dict(role="assistant", content="c")]])
        before = deepcopy(row)
        conv, qa = offline.legacy_row(row, 234)
        self.assertEqual(row, before)
        self.assertEqual(qa.evidence, ["D0:0", "D0:1", "D0:2"])
        self.assertEqual(qa.answer, 42)
        self.assertEqual(qa.metadata, {"conversation_id": "longmemeval_234"})
        self.assertEqual(conv.metadata["speaker_a"], "user_fixture_abs")
        self.assertEqual(conv.messages[2].content, "字"*8000)
        self.assertEqual(conv.messages[2].timestamp, datetime(2023, 2, 1, 11, 0, 54))
        self.assertNotIn("has_answer", repr(conv))

    def test_index_text_and_rrf(self):
        text = function(CORE + "stage2_index_building.py", "build_searchable_text")
        doc = dict(event_id="1", subject="a", summary="b", episode="c")
        self.assertEqual(text(doc), "a a a b b c")
        facts = {"atomic_fact": ["F1", {"fact": "F2"}]}
        self.assertEqual(text(doc | {"event_log": facts}), "F1 F2")
        cfg = config()
        self.assertEqual((cfg.cluster_similarity_threshold, cfg.cluster_max_time_gap_days), (0.65, 7))
        self.assertEqual(cfg.hybrid_rrf_k, 40)
        rrf = function(STAGE3, "reciprocal_rank_fusion")
        fused = rrf([(doc, 0.1)], [({"event_id": "2"}, 9), (dict(doc), 2)], k=cfg.hybrid_rrf_k)
        self.assertEqual([x["event_id"] for x, _ in fused], ["1", "2"])
        self.assertAlmostEqual(fused[0][1], 1/41 + 1/42)

    def test_grouping(self):
        group = function("evaluators/llm_judge.py", "LLMJudge._group_by_conversation",
                         defaultdict=defaultdict)
        rows = [{"question_id": "abc"}, {"question_id": "def_abs"}]
        self.assertEqual(group(None, rows), {"default_group": rows})

    def test_real_search_control_flow_with_fixed_responses(self):
        for enough in (True, False):
            with self.subTest(sufficient=enough):
                self.check_path(enough)

    def check_path(self, enough):
        calls, opened = [], []
        cfg = config()
        cfg.llm_config = {}
        req = blind()

        async def ranked(*, query, top_n, emb_candidates, bm25_candidates, rrf_k, **kwargs):
            self.assertEqual((emb_candidates, bm25_candidates, rrf_k), (50, 50, 40))
            calls.append(("retrieve", top_n))
            start = 0 if query == QUERY else 10  # overlapping event IDs, separate objects
            return [(dict(event_id=str(i), subject="Plan", episode=f"event {i}"), 1.0)
                    for i in range(start, start + top_n)]

        async def rerank(*, results, top_n, **kwargs):
            self.assertEqual(len({doc["event_id"] for doc, _ in results}), len(results))
            calls.append(("rank", len(results), top_n))
            return results[::-1][:top_n]

        async def sufficient(*, results, llm_provider, **kwargs):
            self.assertIsNone(llm_provider)
            self.assertEqual(len(results), 10)
            return enough, "fixture", [], []

        async def rewrite(*, num_queries, **kwargs):
            self.assertEqual(num_queries, 3)
            return ["a", "b", "c"], "fixture"

        agentic = function(
            STAGE3, "agentic_retrieval", asyncio=asyncio, print=lambda *a: None,
            hybrid_search_with_rrf=ranked, reranker_search=rerank,
            agentic_utils=Obj(check_sufficiency=sufficient, generate_multi_queries=rewrite),
            multi_rrf_fusion=function(STAGE3, "multi_rrf_fusion"),
        )

        class VirtualPath(PurePosixPath):
            def exists(self):
                return True

        def empty_file(path, mode):
            self.assertEqual(mode, "rb")
            opened.append(path.name)
            return io.BytesIO()

        # No real file, pickle loader, service client, embedding or LLM provider.
        search = function("adapters/evermemos_adapter.py", "EverMemOSAdapter.search",
                          Path=VirtualPath, open=empty_file, pickle=Obj(load=lambda _: {}),
                          stage3_memory_retrivel=Obj(agentic_retrieval=agentic), SearchResult=Obj)
        self_stub = Obj(config={}, llm_provider=None, _convert_config_to_experiment_config=lambda: cfg,
                        _extract_conv_index=function("adapters/evermemos_adapter.py",
                                                     "EverMemOSAdapter._extract_conv_index"))
        index = dict(bm25_index_dir="bm25", emb_index_dir="vectors", use_hybrid_search=True)
        sr = asyncio.run(search(self_stub, req.query, req.conversation.conversation_id, index,
                                conversation=req.conversation))
        self.assertEqual(opened, ["bm25_index_conv_0.pkl", "embedding_index_conv_0.pkl"])
        expected = [("retrieve", 20), ("rank", 20, 10)]
        if not enough:
            expected += [("retrieve", 50)] * 3 + [("rank", 40, 20)]
        self.assertEqual(calls, expected)
        self.assertEqual(sr.retrieval_metadata["final_count"], 10 if enough else 20)
        self.assertEqual(len(sr.results), 10)
        packed = function("core/pipeline.py", "Pipeline._search_result_to_dict")(None, sr)
        native = function("core/stages/answer_stage.py", "build_context")(sr)
        self.assertEqual(adapter.read_context(req, packed), native)
        self.assertIn("event 19" if enough else "event 39", native)


if __name__ == "__main__":
    def block_io(event, args):
        if event in {"socket.connect", "socket.bind", "socket.getaddrinfo", "subprocess.Popen", "os.system"}:
            raise RuntimeError("tests cannot access network or run external programs")

    sys.addaudithook(block_io)
    unittest.main(verbosity=2)
