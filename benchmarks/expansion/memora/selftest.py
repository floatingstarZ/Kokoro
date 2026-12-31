"""No SDK imports. Use --upstream for differential tests on pinned method bodies."""

from __future__ import annotations

import argparse
import ast
import builtins
import hashlib
from datetime import datetime
import json
import logging
import sys
import threading
import time
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import Mock

if __package__:
    from . import adapter, audit
else:
    import adapter
    import audit


def sample(n=33):
    return {
        "question_id": "private_abs", "answer": "secret", "question_type": "private",
        "answer_session_ids": ["answer_private"], "question": "hidden during write",
        "haystack_session_ids": ["answer_private", "answer_private"],
        "haystack_dates": ["2024/02/29 (Thu) 00:08", "2024/03/01 (Fri) 15:14"],
        "haystack_sessions": [
            [{"role": "user", "content": str(i), "has_answer": True} for i in range(n)],
            [{"role": "assistant", "content": ""}],
        ],
    }


class Entry:
    def __init__(self, index, value, score=0.0, links=None, original_text=None):
        self.index, self.value, self.score = index, value, score
        self.history, self.timestamp = [], "time"
        self.episodic_memory_ids, self.original_text = links, original_text
        self.memory_type = "episodic" if original_text else "factual"

    def get_memory_value(self, *, return_history, use_original_text=False):
        if not return_history:
            raise AssertionError("history disabled")
        return self.original_text if use_original_text else self.value


def client():
    api = Mock(spec=["count", "add", "query", "advance_query", "get"])
    api.count.return_value = 0
    api.add.return_value = []
    entries = [
        Entry("a", "old", .101, ["e1"]), Entry("b", "new", .903, ["e2", "e1"]),
        Entry("c", "old", .891, ["e1"]), Entry("d", "extra", .894),
    ]
    api.query.return_value = api.advance_query.return_value = entries
    api.get.side_effect = {
        "e1": Entry("e1", "summary", original_text="User: A\nassistant: B\nUSER: C"),
        "e2": Entry("e2", "note", original_text="assistant: fallback"),
    }.get
    return api


class Bridge(unittest.TestCase):
    def test_projection_and_first_block(self):
        api = client()
        info = adapter.ingest(api, adapter.cleaned_sessions(sample()), policy="first_block")
        self.assertEqual(info, dict(calls=2, turns=33, omitted=1, empty_adds=2))
        first, last = api.add.call_args_list
        self.assertEqual(first.kwargs, {"type": "chat", "metadata": {
            "timestamp": "12:08 am on 29 February, 2024", "segment_index": "s0_0"}})
        self.assertEqual(first.args[0], [{"role": "user", "content": str(i)} for i in range(32)])
        self.assertEqual(last.args[0], [{"role": "assistant", "content": ""}])
        self.assertEqual(last.kwargs["metadata"], {
            "timestamp": "3:14 pm on 1 March, 2024", "segment_index": "s1"})

    def test_all_blocks(self):
        for n in (1, 32, 33, 64, 65, 132):
            with self.subTest(n=n):
                api = client()
                info = adapter.ingest(api, adapter.cleaned_sessions(sample(n)), policy="all_blocks")
                self.assertEqual((info["turns"], info["omitted"]), (n + 1, 0))
                calls = api.add.call_args_list
                self.assertTrue(all(0 < len(c.args[0]) <= 32 for c in calls))
                ids = {c.kwargs["metadata"]["segment_index"] for c in calls}
                self.assertEqual(len(ids), len(calls))
                self.assertEqual([m["content"] for c in calls for m in c.args[0]],
                                 list(map(str, range(n))) + [""])

    def test_bad_input(self):
        for key in ("haystack_dates", "haystack_session_ids", "haystack_sessions"):
            row = sample()
            row[key].pop()
            with self.assertRaises(ValueError):
                adapter.cleaned_sessions(row)
        row = sample()
        row["haystack_sessions"][0][0]["role"] = "system"
        with self.assertRaises(ValueError):
            adapter.cleaned_sessions(row)

    def test_isolation_and_failure(self):
        api = client()
        sessions = adapter.cleaned_sessions(sample())
        api.count.return_value = 1
        with self.assertRaises(ValueError):
            adapter.ingest(api, sessions, policy="all_blocks")
        api.add.assert_not_called()
        api.count.return_value = 0
        api.add.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            adapter.ingest(api, sessions, policy="all_blocks")
        self.assertEqual(api.add.call_count, 1)

    def test_amb_ties_cutoff_and_alignment(self):
        day = "2024-02-29T00:00:00+00:00"
        docs = [{"timestamp": day, "content": json.dumps([{"role": "user", "content": x}])}
                for x in ("a", "b")]
        lines = [[x, "user", day] for x in ("a", "b")]
        self.assertEqual(len(adapter.amb_sessions(lines, docs, day)), 2)
        for history, cutoff in [(lines[::-1], day), (lines[:-1], day), (lines + lines, day),
                                (lines, day[:10]), (lines, "2024-02-28T00:00:00+00:00")]:
            with self.assertRaises(ValueError):
                adapter.amb_sessions(history, docs, cutoff)

    def test_native_text(self):
        api = client()
        out = adapter.context(api, "Q")
        api.advance_query.assert_called_once_with("Q", top_k=30, query_type="prompt")
        api.query.assert_not_called()
        self.assertEqual(api.get.call_count, 2)
        self.assertEqual(
            out,
            "=== Episodes ===\n\nConversation on time:\nUser messages: A\nC\n"
            "Summary: summary\n\nConversation on time:\nUser messages: assistant: fallback\n"
            "Summary: note\n\n\n=== Factual Details ===\n\ntime: new\ntime: old\ntime: extra",
        )
        self.assertEqual(adapter.context(api, "Q", strategy="semantic"), out)
        api.query.assert_called_once_with("Q", top_k=30, enable_hybrid_search=True,
                                          where={"memory_type": {"$eq": "factual"}})

    def test_empty_vs_errors(self):
        api = client()
        api.advance_query.return_value = []
        self.assertEqual(adapter.context(api, "Q"), "")
        api.advance_query.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            adapter.context(api, "Q")
        for bad in [Entry("a", "v", float("nan")), Entry("x", "v", .1, ["missing"])]:
            with self.assertRaises(ValueError):
                adapter.render(api, [bad])
        with self.assertRaises(ValueError):
            adapter.context(api, "Q", strategy="grpo")
        with self.assertRaises(ValueError):
            adapter.context(api, " ")


def selected(source, owner, names, **deps):
    """Compile only explicitly reviewed definitions. Never execute module-level code."""
    body = ast.parse(source).body
    if owner:
        body = next(n.body for n in body if isinstance(n, ast.ClassDef) and n.name == owner)
    methods = [n for n in body if isinstance(n, ast.FunctionDef) and n.name in names]
    if len(methods) != len(names) or any(n.decorator_list for n in methods):
        raise ValueError("unexpected methods")
    allow = ("all any dict enumerate Exception float getattr isinstance len list max min "
             "range round set sorted str ValueError zip").split()
    def time_import(name, *args):
        # datetime may import its own format helpers from C.
        if name not in ("time", "_strptime"):
            raise ImportError(name)
        return builtins.__import__(name, *args)

    env = dict(__builtins__={**{k: getattr(builtins, k) for k in allow}, "__import__": time_import},
               logger=logging.getLogger("fixture"), time=time, datetime=datetime,
               threading=threading, print=lambda *a: None, **deps)
    exec(compile(ast.Module(methods, []), "<pinned Memora methods>", "exec"), env)
    return {key: env[key] for key in names}


class Original(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = audit.sources("memora")
        cls.provider = "app/longmemeval/providers/memora/"

    def test_add_matches_first_success_only(self):
        methods = selected(self.files[self.provider + "add.py"], "MemoraADD",
                           ["add_memory", "process_conversation"])
        writer = type("Writer", (), methods)()
        writer.cfg, writer.batch_size = Obj(memory={"force_rebuild": True}), 32
        for n in (1, 32, 33, 64, 65, 132):
            row, native, bridge = sample(n), client(), client()
            row["haystack_session_ids"] = ["s0", "s1"]
            writer.data = [row]
            writer.get_memory_client = lambda _: native
            writer.process_conversation(row, 0)
            adapter.ingest(bridge, adapter.cleaned_sessions(row), policy="first_block")
            self.assertEqual(native.add.call_args_list, bridge.add.call_args_list)

    def test_search_and_hybrid_format(self):
        methods = selected(self.files[self.provider + "search.py"], "MemoraSearch",
                           ["search_memory", "_extract_user_messages", "_format_memories"])
        search = type("Search", (), methods)()
        search.cfg = Obj(memory={"episodic_format": "hybrid"})
        search.top_k, search.return_history, search.enable_hybrid_search = 30, True, True
        memory = selected(self.files["src/memora/core/memory_entry.py"],
                          "MemoryEntry", ["get_memory_value"])["get_memory_value"]
        for mode in ("prompt", "semantic"):
            native, bridge = client(), client()
            for api in (native, bridge):
                hit = api.query.return_value[0]
                hit.get_memory_value = memory.__get__(hit)
                hit.history = [{"timestamp": "yesterday", "value": "history"}]
            search.retrieval_strategy = mode
            search.get_memory_client = lambda _: native
            hits, _ = search.search_memory("history", "Q", max_retries=1)
            expected = "\n".join(search._format_memories(hits, "history"))
            self.assertIn("[yesterday] history", expected)
            self.assertEqual(adapter.context(bridge, "Q", strategy=mode), expected)
            self.assertEqual(native.mock_calls, bridge.mock_calls)

    def test_upstream_three_way_rrf(self):
        modes = Obj(ORIGINAL="raw", PRIMARY_ONLY="primary", CUE_ONLY="cue", BOTH="both")
        misc = selected(self.files["src/memora/utils/misc.py"], None,
                        ["context_to_str", "normalize_content", "index_to_id"], hashlib=hashlib)
        methods = selected(self.files["src/memora/core/memory.py"], "AgentMemory",
                           ["query", "_merge_results_with_rrf"], QueryMode=modes, **misc)
        store = type("Memory", (), methods)()
        store.cfg = Obj(memory=Obj(cue_top_k=20))
        a, b, c, d = (Entry(x, x) for x in "abcd")
        store._query_result = Mock(side_effect=[[a, b], [b, c]])
        store._perform_hybrid_search = Mock(return_value=[c, d])
        hits = store.query("Q", 30, query_mode=modes.BOTH, enhance_query=False,
                           enable_hybrid_search=True)
        self.assertEqual([r.index for r in hits], ["b", "a", "c", "d"])
        self.assertEqual([r.args[1] for r in store._query_result.call_args_list], [30, 20])
        store._perform_hybrid_search.assert_called_once_with("Q", None)
        scores = [2 / 62 + 1 / 61, 2 / 61, 1 / 62 + 1 / 61, 1 / 62]
        for hit, score in zip(hits, scores, strict=True):
            self.assertAlmostEqual(hit.score, (score - min(scores)) / (max(scores) - min(scores)))

    def test_prompt_dispatch_and_step_limit(self):
        source = self.files["src/memora/retriever/prompted_policy_retriever.py"]
        cls = next(c for c in ast.parse(source).body
                   if isinstance(c, ast.ClassDef) and c.name == "PromptedPolicyRetriever")
        init = next(f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name == "__init__")
        self.assertEqual(init.args.args[-1].arg, "max_steps")
        self.assertEqual(ast.literal_eval(init.args.defaults[-1]), 5)
        self.assertIn("self.max_steps = max_steps", ast.unparse(init))
        self.assertIn(b"max_steps: 4", self.files["app/longmemeval/conf/config.yaml"])
        factory = Mock()
        dispatch = selected(self.files["src/memora/memora_client.py"], "MemoraClient",
                            ["advance_query"], PromptedPolicyRetriever=factory)["advance_query"]
        sdk = Obj(_client=Obj(cfg=Obj()))
        dispatch(sdk, "Q", top_k=30, query_type="prompt")
        factory.assert_called_once_with(sdk._client.cfg, memory_client=sdk._client)
        factory.return_value.retrieve.assert_called_once_with(
            query="Q", top_k=30, latency_tracker=None
        )

    def test_prompt_loop_with_scripted_actions(self):
        policy = self.files["src/memora/retriever/prompted_policy_retriever.py"]
        util = selected(self.files["src/memora/utils/memory.py"], None, ["dedup_memories"])
        methods = selected(
            policy, "PromptedPolicyRetriever", ["retrieve", "_select_from_frontier"], **util
        )
        p = type("Policy", (), methods)()
        p.enable_hybrid_search, p.enable_llm_filter, p.query_mode = True, False, "both"
        p.max_steps = 5
        p.expander = Obj(reset=lambda: None, build_frontier=lambda _, hits: {"x": Entry("x", "X")})
        p.memory_client = client()
        p.memory_client.query.side_effect = [[Entry("a", "A")], [Entry("a", "A"), Entry("b", "B")]]
        p.prompted_policy = Mock(side_effect=[{"action": "EXPAND", "frontier_ids": ["x"]},
                                              {"action": "RE_QUERY", "new_query": "Q2"},
                                              {"action": "STOP"}])
        hits = p.retrieve("Q", top_k=2)
        self.assertEqual([e.index for e in hits], ["a", "x", "b"])
        self.assertEqual([c.args[0] for c in p.memory_client.query.call_args_list], ["Q", "Q2"])
        self.assertEqual([s["action"] for s in p.last_trace],
                         ["INIT_RETRIEVE", "EXPAND", "RE_QUERY", "STOP"])


if __name__ == "__main__":
    audit_parser = argparse.ArgumentParser(description=__doc__)
    audit_parser.add_argument("--upstream", action="store_true")
    options = audit_parser.parse_args()
    sys.addaudithook(audit.offline)
    cases = [Bridge, Original] if options.upstream else [Bridge]
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(t) for t in cases)
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
