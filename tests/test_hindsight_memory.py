"""Exercise the normal private memory hooks without starting models or changing personal data."""

import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
from threading import RLock
import unittest
from unittest.mock import MagicMock, patch

from kokoro.core import long_memory
from kokoro.codex import memory_io
from kokoro.memory import hindsight as hs, native, workspace
from kokoro.web.memory import snapshot

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts/hindsight"), *sys.path]):
    from scripts.hindsight import service
    from scripts.hindsight import control, m3, runtime
    from scripts.hindsight.runtime import quality_config


class NativeMemory(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(tmp).resolve()
        self.home = root / "home"
        self.sid = "d" * 32
        space = root / ".kokoro"
        self.folder = space / "state/memory" / self.sid
        long_memory.initialize(self.folder, [], use_workspace=True)
        self.db = self.enterContext(closing(workspace.connect(self.folder)))
        config = space / "hindsight"
        config.mkdir()
        (space / "id").write_text("local")
        (config / "enabled.json").write_text(json.dumps({"space": "local", "start": {self.sid: 0}}))
        self.enterContext(patch.object(hs, "SPACE", space))
        self.enterContext(patch.object(hs, "HOME", config))
        self.request = self.enterContext(patch.object(hs, "request", return_value={"items": []}))
        self.luna = self.enterContext(patch.object(native, "submit", side_effect=AssertionError))
        self.classic = self.enterContext(patch.object(memory_io, "associate", side_effect=AssertionError))

    def send(self, text):
        return memory_io.hook(self.db, {"prompt": text, "turn_id": "t"}, self.home, self.folder)

    def test_binding(self):
        self.assertEqual(hs.binding(self.folder), 0)
        self.assertIsNone(hs.binding(self.folder.parent / "not-a-sid"))
        self.assertIsNone(hs.binding(self.folder.parent.parent / self.sid))
        (hs.SPACE / "id").write_text("other")
        self.assertIsNone(hs.binding(self.folder))

    def test_private_only(self):
        self.assertIsNone(self.send("【私聊】同伴"))
        self.request.assert_not_called()
        self.assertEqual(self.db.execute("select count(*) from node").fetchone()[0], 0)

    def test_primary_and_snapshot(self):
        self.request.return_value = {"items": [{"kind": "observation", "text": "每周四开会"}]}
        result = self.send("哪天开会？")
        self.assertIn("每周四", result["hookSpecificOutput"]["additionalContext"])
        self.assertEqual([x.args[1] for x in self.request.call_args_list], ["recall", "sync"])
        memory_io.record_final(self.db, "t", "周四")
        self.request.assert_called_with(self.folder, "sync", timeout=0.08)
        self.request.return_value = {"documents": 1, "counts": {"world": 2}}
        space = SimpleNamespace(
            database=self.folder.parents[1] / "space.sqlite",
            home=self.home,
            lock=RLock(),
            scope=None,
            by_sid=lambda sid: dict(profile=None, owner_sid=None, closed_at=None, memory=True),
        )
        view = snapshot(space, self.sid)
        self.assertEqual(view["hindsight"]["counts"]["world"], 2)
        self.assertFalse(view["can_switch"])
        self.assertEqual(view["events"][0]["hindsight"]["items"][0]["text"], "每周四开会")

    def test_healthy_empty_vs_outage(self):
        with self.db:
            long_memory.add(self.db, "x", "E", "咖啡机", "当前输入")
        self.assertIsNone(self.send("咖啡机"))
        self.request.return_value = None
        self.assertIn("原文候选", str(self.send("咖啡机")))
        self.assertEqual(json.loads(workspace.meta(self.db, "last"))["status"], "hindsight_fallback")

    def test_quality_is_opt_in_and_requires_local_models(self):
        self.assertEqual(quality_config(hs.HOME), {})
        (hs.HOME / "quality").touch()
        with self.assertRaises(RuntimeError):
            quality_config(hs.HOME)
        model = hs.HOME / "reranker"
        model.mkdir()
        for name in ("model.onnx", "config.json", "tokenizer.json"):
            (model / name).touch()
        settings = quality_config(hs.HOME)
        self.assertEqual(settings["RERANKER_PROVIDER"], "onnx")
        self.assertEqual(settings["RERANKER_MAX_CANDIDATES"], 16)
        self.assertFalse(any("EMBEDDINGS" in k or "LLM" in k for k in settings))
        self.send("请回忆")
        self.assertEqual(self.request.call_args_list[0].kwargs["timeout"], 3)

    def test_model_selection_scoped_to_space(self):
        self.assertEqual(runtime.selected_model(hs.HOME), "qwen")
        runtime.select_model(hs.HOME, "luna")
        self.assertEqual(runtime.selected_model(hs.HOME), "luna")
        self.assertEqual(json.loads((hs.HOME / "model.json").read_text()), {"space": "local", "model": "luna"})
        (hs.SPACE / "id").write_text("elsewhere")
        with self.assertRaises(ValueError):
            runtime.selected_model(hs.HOME)
        runtime.select_model(hs.HOME, "qwen")
        self.assertEqual(runtime.selected_model(hs.HOME), "qwen")
        model = hs.HOME / "model.json"
        model.rename(hs.HOME / "copied.json")
        model.symlink_to(hs.HOME / "copied.json")
        with self.assertRaises(ValueError):
            runtime.selected_model(hs.HOME)

    def test_luna_uses_codex_login_and_local_indexes(self):
        login = self.home / "codex"
        env = {"CODEX_HOME": str(login), "https_proxy": "http://localhost:1234", "OPENAI_API_KEY": "unused",
               "HINDSIGHT_API_LLM_BASE_URL": "inherited", "HINDSIGHT_API_RETAIN_LLM_MODEL": "wrong"}
        with patch.dict(os.environ, env, clear=True), patch.object(runtime, "HOME", hs.HOME), \
                patch.object(runtime.subprocess, "Popen", side_effect=AssertionError):
            path = runtime.isolate("luna", self.home)
            self.assertEqual(path, login)
            self.assertEqual(os.environ["https_proxy"], env["https_proxy"])
            for key in ("CODEX_HOME", "OPENAI_API_KEY", "HINDSIGHT_API_LLM_BASE_URL", "HINDSIGHT_API_RETAIN_LLM_MODEL"):
                self.assertNotIn(key, os.environ)
            with runtime.memory_llm(path) as (process, model):
                self.assertIsNone(process)
                config = runtime.engine_config(hs.HOME / "sock", True, model)
            self.assertEqual(config["HINDSIGHT_API_LLM_PROVIDER"], "openai-codex")
            self.assertEqual(config["HINDSIGHT_API_LLM_MODEL"], "gpt-6-luna")
            self.assertEqual(config["HINDSIGHT_API_LLM_CODEX_HOME"], str(login))
            self.assertEqual(config["HINDSIGHT_API_EMBEDDINGS_ONNX_DIMENSIONS"], "1024")
            self.assertEqual(config["HINDSIGHT_API_EMBEDDINGS_PROVIDER"], "onnx")
            self.assertNotIn("HINDSIGHT_API_LLM_BASE_URL", config)
            self.assertNotIn("HINDSIGHT_API_LLM_API_KEY", config)

    def test_new_memory_bank_shares_model_but_not_owner(self):
        runtime.select_model(hs.HOME, "luna")
        later = self.folder.parent / ("e" * 32)
        long_memory.initialize(later, [])
        with closing(sqlite3.connect(hs.SPACE / "state/space.sqlite")) as db, db:
            db.execute("CREATE TABLE agents(sid TEXT,memory TEXT,owner_sid TEXT,closed_at TEXT,profile TEXT)")
            db.execute("INSERT INTO agents(sid,memory) VALUES(?,?)", (later.name, "{}"))
        types = {
            "hindsight_api.engine.response_models": SimpleNamespace(Budget=None),
            "hindsight_api.models": SimpleNamespace(RequestContext=object),
        }
        with (
            patch.dict(sys.modules, types),
            patch.dict(os.environ, {}, clear=True),
            patch.object(service, "HOME", hs.HOME),
            patch.object(service, "OWNERS", self.folder.parent),
            patch.object(runtime, "HOME", hs.HOME),
        ):
            login = runtime.isolate(runtime.selected_model(hs.HOME), self.home)
            with runtime.memory_llm(login) as (process, config):
                os.environ.update(runtime.engine_config(hs.HOME / "sock", True, config))
                server = service.Service(SimpleNamespace(embeddings=SimpleNamespace(dimension=1024)), process)
                service.advance(self.folder, 7)
                for folder, cursor in [(self.folder, 7), (later, 0)]:
                    status = asyncio.run(server.handle({"sid": folder.name, "op": "status"}))
                    self.assertEqual(status["cursor"], cursor)
                    self.assertEqual(status["memory_llm"], "gpt-6-luna")
                    self.assertEqual(status["memory_provider"], "openai-codex")
                with self.assertRaisesRegex(ValueError, "binding"):
                    asyncio.run(server.handle({"sid": "f" * 32, "op": "sync"}))

    def test_qwen_rollback_is_offline(self):
        process = MagicMock()
        process.poll.return_value = None
        http = MagicMock()
        http.open.return_value.__enter__.return_value.read.return_value = b'{"models":[{"name":"qwen2.5vl:7b"}]}'
        with patch.dict(os.environ, {"CODEX_HOME": "ignored", "https_proxy": "ignored"}, clear=True), \
                patch.object(runtime, "build_opener", return_value=http), \
                patch.object(runtime.subprocess, "Popen") as launch:
            launch.return_value.__enter__.return_value = process
            self.assertIsNone(runtime.isolate("qwen", self.home))
            self.assertNotIn("https_proxy", os.environ)
            self.assertNotIn("CODEX_HOME", os.environ)
            with runtime.memory_llm(None) as (llm, config):
                self.assertIs(llm, process)
                self.assertEqual(config["LLM_PROVIDER"], "ollama")
                self.assertEqual(config["LLM_MODEL"], "qwen2.5vl:7b")
                self.assertTrue(config["LLM_BASE_URL"].startswith("http://127.0.0.1:"))
                self.assertEqual(launch.call_args.kwargs["env"]["OLLAMA_NO_CLOUD"], "1")
                self.assertNotIn("LLM_CODEX_HOME", config)
            process.terminate.assert_called_once()

    def test_thoughts_select_falls_back_to_original_model(self):
        from kokoro.memory import thoughts

        (hs.HOME / "thoughts.json").write_text(json.dumps(dict(space="local", autoInject="thoughts")))
        (hs.HOME / "ollama-local").mkdir()
        (hs.HOME / "ollama-local/ollama").touch()
        with patch.object(control, "owners", return_value=[self.folder]), \
                patch.object(control, "stop_observer"), \
                patch.object(control, "watcher", side_effect=[RuntimeError("failed"), None]), \
                patch.object(thoughts, "signal_worker", return_value=thoughts.LEGACY_MODEL):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                control.select_observer("qwen3.5:4b")
        self.assertEqual(thoughts.local_model(), thoughts.LEGACY_MODEL)
        self.assertFalse((hs.HOME / "model.json").exists())

    def test_model_command_checks_running_service(self):
        self.request.return_value = {"memory_llm": "qwen2.5vl:7b"}
        with patch.object(control, "owners", return_value=[self.folder]), patch.object(os, "umask"), \
                patch.object(hs, "SOCKET", hs.HOME / "enabled.json"), \
                patch.object(sys, "argv", ["control.py", "model", "luna"]):
            with self.assertRaisesRegex(SystemExit, "did not load"):
                control.main()
            self.assertEqual(runtime.selected_model(hs.HOME), "luna")
            self.assertEqual([x.args[1] for x in self.request.call_args_list], ["sync", "status"])

    def test_m3_uses_local_pinned_weights_and_cls(self):
        conf = m3.embedding_config(hs.HOME)
        self.assertEqual(conf["EMBEDDINGS_ONNX_DIMENSIONS"], 1024)
        self.assertEqual(conf["EMBEDDINGS_ONNX_POOLING"], "cls")
        self.assertEqual(conf["EMBEDDINGS_ONNX_QUERY_PREFIX"], "")
        self.assertEqual(conf["EMBEDDINGS_ONNX_PASSAGE_PREFIX"], "")
        self.assertEqual(conf["EMBEDDINGS_ONNX_MODEL_PATH"].parent, hs.HOME / "bge-m3")
        self.assertFalse(any("LLM" in key for key in conf))
        with self.assertRaises(FileNotFoundError):
            m3.verify(hs.HOME)
        (hs.HOME / "bge-m3").mkdir()
        (hs.HOME / "bge-m3/config.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "checksum"):
            m3.verify(hs.HOME)

    def test_example_is_attributed_to_assistant(self):
        with self.db:
            key = long_memory.add(self.db, "q", "E", "请举例", "当前输入")
            example = long_memory.add(self.db, "a", "E", "假设用户从甲城搬到乙城", "本体终答", key)
        items = [dict(kind="world", source=example, text="用户住在乙城"),
                 dict(kind="world", source=key), dict(kind="observation")]
        service.add_origins(self.folder, items)
        self.assertEqual([x["origin"] for x in items], ["本体终答", "当前输入", "归纳"])
        self.assertIn("本体终答", hs.describe({"items": items}))

    def test_review_packet_and_tools(self):
        import io
        from kokoro.memory import recall_feedback as rf
        from benchmarks import recall_feedback as study
        self.assertEqual(study.enable(self.db), 1)
        items = [dict(id="a", text="一", source=1), dict(id="b", text="二")]
        self.request.return_value = {"items": items}
        out = self.send("请回忆")["hookSpecificOutput"]["additionalContext"]
        info = json.loads(workspace.meta(self.db, "last"))
        key = rf.sample_id(info)
        self.assertIn("sample=" + key, out)
        self.assertIn('"rank": 2', out)
        self.assertEqual(study.enable(self.db), 1)
        self.request.reset_mock()
        args = dict(sample=key, ratings="HR", note="第二条已知")
        calls = [{"id": 1, "method": "tools/list"}, {"id": 2, "method": "tools/call",
                 "params": {"name": "feedback", "arguments": args}}]
        stream = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO("".join(json.dumps(c) + "\n" for c in calls))), \
                patch.object(sys, "stdout", stream):
            memory_io.mcp(self.db)
        tools, result = [json.loads(x)["result"] for x in stream.getvalue().splitlines()]
        self.assertEqual([x["name"] for x in tools["tools"]], ["recall", "remember", "reflect", "feedback"])
        self.assertIn("已评 2 条", result["content"][0]["text"])
        self.assertIn("未重复", memory_io.call(self.db, "feedback", args))
        self.request.assert_not_called()
        self.assertEqual(self.db.execute("select count(*) from node").fetchone()[0], 1)
        saved = json.loads(workspace.meta(self.db, "recall:1"))
        self.assertEqual(saved, json.loads(workspace.meta(self.db, "last")))
        self.assertEqual(saved["hindsight"]["items"], items)
        self.assertNotIn("第二条已知", hs.describe(saved["hindsight"]))
        self.assertEqual(len(saved["hindsight"]["evaluation"]["reviews"]), 1)
        space = SimpleNamespace(database=self.folder.parents[1] / "space.sqlite", home=self.home, lock=RLock(),
                                scope=None, by_sid=lambda sid: dict(profile=None, owner_sid=None, closed_at=None, memory=True))
        self.assertEqual(snapshot(space, self.sid)["events"][0]["hindsight"]["evaluation"]["sample"], key)

    def test_reviews_are_bound_to_order_and_do_not_cross_turns(self):
        from kokoro.memory import recall_feedback as rf
        from benchmarks import recall_feedback as study
        study.enable(self.db)
        self.request.return_value = {"items": [{"id": "a"}, {"id": "b"}]}
        self.send("第一轮")
        key = rf.sample_id(json.loads(workspace.meta(self.db, "last")))
        args = dict(sample=key, ratings="HR", note="第二条已知")
        for change in (dict(ratings="H"), dict(ratings="HHH"), dict(ratings="H0"), dict(note=" "),
                       dict(revision=True), dict(revision=1), dict(sid="other"), dict(sample="2-" + "0"*16)):
            with self.assertRaises(ValueError):
                memory_io.call(self.db, "feedback", {**args, **change})
        memory_io.call(self.db, "feedback", args)
        self.request.return_value = {"items": [{"id": "b"}]}
        self.send("第二轮")
        last = workspace.meta(self.db, "last")
        with self.assertRaises(ValueError):
            memory_io.call(self.db, "feedback", dict(args, ratings="HS"))
        memory_io.call(self.db, "feedback", dict(args, ratings="HS", revision=1, note="发现旧值"))
        self.assertEqual(last, workspace.meta(self.db, "last"))
        info = json.loads(workspace.meta(self.db, "recall:1"))
        self.assertEqual([r["ratings"] for r in info["hindsight"]["evaluation"]["reviews"]], ["HR", "HS"])
        info["hindsight"]["items"].reverse()
        with self.db:
            self.db.execute("UPDATE meta SET value=? WHERE key='recall:1'", (json.dumps(info),))
        with self.assertRaises(ValueError):
            memory_io.call(self.db, "feedback", dict(args, revision=2))
        self.send("【私聊】消息")
        with self.assertRaises(ValueError):
            memory_io.call(self.db, "feedback", dict(args, sample=rf.sample_id(json.loads(last)), ratings="R"))

    def test_study_coverage_and_freeze(self):
        from kokoro.memory import recall_feedback as rf
        from benchmarks import recall_feedback as study
        self.request.return_value = {"items": [{"id": "a"}]}
        self.assertNotIn("sample=", str(self.send("试录")))
        key = rf.sample_id(json.loads(workspace.meta(self.db, "last")))
        args = dict(sample=key, ratings="R", note="试录")
        study.enable(self.db)
        with self.assertRaises(ValueError):
            memory_io.call(self.db, "feedback", args)
        rf.save(self.db, args, pilot=True)
        self.request.return_value = {"items": []}
        self.assertIsNone(self.send("空返"))
        self.request.return_value = None
        self.send("离线")
        for text in ("已评", "未评"):
            self.request.return_value = {"items": [dict(id="x", text="一"), dict(id="y", text="二")]}
            self.send(text)
            if text == "已评":
                key = rf.sample_id(json.loads(workspace.meta(self.db, "last")))
                memory_io.call(self.db, "feedback", dict(sample=key, ratings="HU", note="独立短评"))
        pairs = list(study.collect(self.db))
        metrics = study.summarize(pairs)
        self.assertEqual(metrics["pilot"]["events"], 1)
        live = metrics["live"]
        self.assertEqual(live["states"], dict(hits=2, empty=1, hindsight_fallback=1))
        self.assertEqual((live["coverage"], live["items"], live["rated_items"]), (.5, 4, 2))
        self.assertEqual(live["ratings"], {"H": 1, "U": 1})
        with patch.object(study, "OUT", self.home / "bench"):
            folder = study.freeze(pairs)
            self.assertEqual(folder, study.freeze(pairs))
            self.assertNotIn("独立短评", (folder / "deliveries.jsonl").read_text())
            with (folder / "reviews.jsonl").open("a") as stream:
                stream.write("{}\n")
            with self.assertRaises(ValueError):
                study.verify(folder)

    def test_tools(self):
        self.send("问题")
        memory_io.call(self.db, "remember", dict(kind="B", text="独立记录"))
        self.request.assert_called_with(self.folder, "sync", timeout=0.08)
        self.request.reset_mock()
        memory_io.call(self.db, "recall", {"query": "#1"})
        memory_io.call(self.db, "recall", {"query": "@archive 问题"})
        self.request.assert_not_called()
        self.request.return_value = {"text": "反思"}
        self.assertIn("反思", memory_io.call(self.db, "reflect", {"query": "总结"}))
        self.assertEqual(self.request.call_args.args[1], "reflect")
        with self.assertRaises(ValueError):
            memory_io.call(self.db, "feedback", {"text": "未启用"})


if __name__ == "__main__":
    unittest.main()
