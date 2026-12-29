"""Agent and worker profiles, using isolated Space instances and fake transports."""

import json
import os
import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from kokoro.core import agent_tools, chat, experiment, profiles
from kokoro.core.space import Space
from kokoro.errors import Conflict, RequestError


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(
            patch.dict(
                os.environ,
                HOME=str(self.root),
                KOKORO_SPACES=str(self.root / "spaces"),
                KOKORO_NATIVE_HOME=str(self.root / "native"),
                KOKORO_CODEX="codex",
            )
        )
        self.s = Space(self.root)
        self.addCleanup(lambda: self.s.close())

    def create(self, name="Trial", profile="Clean", **fields):
        return self.s.action(dict(action="create", name=name, profile=profile, **fields))

    def test_tutorial_is_an_idle_isolated_session(self):
        s = self.s
        before = profiles.catalog(s)
        with patch.object(experiment, "start") as start, patch.object(s, "connect") as connect:
            self.assertEqual(s.action({"action": "tutorial"}), {"tutorial": "created"})
            s.tick()
            self.assertEqual(s.action({"action": "tutorial"}), {"tutorial": "skipped"})
            start.assert_not_called()
            connect.assert_not_called()
        agent, = s.agents()
        profile = agent["profile"]
        self.assertEqual(profile["name"], "Tutorial")
        self.assertEqual((profile["history"], profile["tools"]), ("retain", "none"))
        self.assertFalse(profile["preferences"] or profile["memory"] or profile["project_docs"])
        self.assertFalse(agent["owner_sid"] or agent["memory"] or agent["timer_count"])
        self.assertFalse(s.history("Tutorial") or s.schedules())
        self.assertEqual(profiles.catalog(s), before)
        args = experiment.options(s, agent, Mock(cwd=self.root))
        self.assertEqual(args["sandbox"], "read-only")
        self.assertTrue(args["isolatedDynamicTools"])
        self.assertEqual(args["dynamicTools"], [])
        self.assertEqual(args["config"]["web_search"], "disabled")
        self.assertNotIn("model", args)
        self.assertNotIn("model", experiment.turn_options(profile))
        self.assertIsNone(self.create("Alice", None)["profile"])

    def test_daily_and_saved_worker(self):
        s = self.s
        owner = self.create("Owner", None)
        self.assertIsNone(owner["profile"])
        self.assertIn("kokoro-preferences", s.thread_options("Owner")["developerInstructions"])
        preset = dict(profiles.CLEAN, name="Lab", prompt="private prompt")
        self.create(profile=preset, save_profile=True)
        agent = s.action({"action": "worker", "name": "Control", "profile": "Lab"}, sender="Owner")
        self.assertEqual(agent["owner_sid"], owner["sid"])
        self.assertEqual(json.loads(agent["profile"]), preset)
        self.assertNotIn("private prompt", json.dumps(s.action({"action": "list"}, sender="Owner")))
        self.assertIn(preset, s.snapshot("Trial")["profiles"])
        with self.assertRaises(Conflict):
            self.create("Duplicate", preset, save_profile=True)
        self.assertIsNone(s.one("SELECT sid FROM agents WHERE name='Duplicate'"))
        with self.assertRaises(Conflict):
            self.create("Trial", None)
        s.sessions.rename(agent["sid"], "Renamed")
        self.assertEqual(s.agent("Renamed")["profile"], agent["profile"])

    def test_bad_profiles_never_downgrade_to_daily(self):
        for p in (
            "Missing",
            {},
            dict(profiles.CLEAN, preferences=1),
            dict(profiles.CLEAN, mcp=["unknown"]),
            dict(profiles.CLEAN, skills=["kokoro-preferences"]),
            dict(profiles.CLEAN, skills=["../a"]),
            dict(profiles.CLEAN, mcp=["kokoro_memory"]),
            dict(profiles.CLEAN, extra=True),
        ):
            with self.subTest(profile=p), self.assertRaises(RequestError):
                self.create(profile=p)
        with self.assertRaises(RequestError):
            self.create(memory={"worker": False})
        with self.assertRaises(RequestError):
            self.create(profile="Researcher", memory={"worker": False, "heartbeat": 1})
        self.assertFalse(self.s.agents())

    def test_no_backdoors_through_terminal_chat_or_fork(self):
        a = self.create()
        with self.assertRaises(RequestError):
            self.s.terminal(a["sid"], 80, 24)
        with self.assertRaises(RequestError):
            self.s.sessions.fork(a, "Branch", None)
        transient = self.create("Transient", profiles.TOOL_FREE)
        with self.assertRaises(RequestError):
            agent_tools.handle(self.s, transient, {"action": "compact"})
        with self.assertRaises(Conflict):
            chat.eligible(self.s, a["sid"])
        self.assertIsNone(self.s.client)

    def test_clean_native_defaults(self):
        a = self.create()
        client = Mock(cwd=self.root, experiment_skills=[])
        params = experiment.options(self.s, a, client)
        self.assertFalse(profiles.transient(a) or profiles.peer_envelope(a))
        self.assertIsNone(a["memory"])
        self.assertEqual(params["model"], "gpt-6.3-astra")
        self.assertEqual(params["sandbox"], "danger-full-access")
        self.assertEqual(params["approvalPolicy"], "never")
        self.assertEqual(
            params["config"],
            {
                "model_reasoning_effort": "high",
                "web_search": "live",
                "agents.enabled": True,
            },
        )
        for field in (
            "baseInstructions",
            "developerInstructions",
            "isolatedDynamicTools",
            "environments",
        ):
            self.assertNotIn(field, params)
        flags = experiment.flags(profiles.CLEAN, {})
        for key in ("shell_tool", "unified_exec"):
            self.assertEqual(flags[flags.index(key) - 1], "--enable")
        for key in (
            "hooks",
            "memories",
            "external_agent_memory_import",
            "plugins",
            "apps",
        ):
            self.assertEqual(flags[flags.index(key) - 1], "--disable")
        log = experiment.manifest(a, params, {"thread": {"id": "native"}}, client)
        self.assertIsNone(log["base"])
        self.assertIsNone(log["developer"])

    def test_native_prompt_with_explicit_instructions(self):
        a = self.create(
            profile=dict(
                profiles.CLEAN, prompt="audit", developer_instructions="be brief"
            )
        )
        params = experiment.options(self.s, a, Mock(cwd=self.root))
        self.assertNotIn("baseInstructions", params)
        self.assertEqual(params["developerInstructions"], "audit\nbe brief")

    def test_builtin_skills_keep_only_enabled_system_and_selected(self):
        c = Mock(cwd=self.root)
        system = {"name": "builtin", "path": "/system/SKILL.md", "scope": "system", "enabled": True}
        allowed = {"name": "selected", "path": "/selected/SKILL.md", "scope": "user", "enabled": True}
        foreign = {"name": "extra", "path": "/repo/SKILL.md", "scope": "repo", "enabled": True}
        inventory = [system, allowed, foreign]

        def request(method, params):
            if method == "skills/list":
                return {"data": [{"skills": inventory}]}
            self.assertEqual(method, "skills/config/write")
            self.assertEqual(params, {"path": foreign["path"], "enabled": False})
            foreign["enabled"] = False

        c.request.side_effect = request
        names = experiment.restrict_skills(
            c, {"selected": Path("/selected")}, builtin=True
        )
        self.assertEqual(names, ["builtin", "selected"])

    def test_legacy_snapshot_remains_tool_free(self):
        old = dict(profiles.TOOL_FREE, name="Clean")
        del old["builtin_skills"]
        row = {"profile": json.dumps(old), "memory": None}
        p = profiles.config(row)
        self.assertFalse(p["builtin_skills"])
        self.assertTrue(profiles.transient(row))
        args = experiment.options(self.s, row, Mock(cwd=self.root))
        self.assertEqual(args["sandbox"], "read-only")
        self.assertEqual(args["baseInstructions"], "")
        self.assertTrue(args["isolatedDynamicTools"])

    def test_tool_free_dispatch_and_transcript(self):
        s = self.s
        self.create("Owner", None)
        a = s.action(
            {
                "action": "worker",
                "owner_sid": s.agent("Owner")["sid"],
                "name": "Trial",
                "profile": profiles.TOOL_FREE,
            }
        )
        (self.root / "AGENTS.md").write_text("must not load")
        seen = []

        def server(space, row):
            client = Mock(connected=True, events=queue.SimpleQueue(), experiment_skills=[], cwd=self.root / "tmp")

            def request(method, params):
                if method == "thread/start":
                    self.assertEqual(params["baseInstructions"], "")
                    self.assertEqual(params["developerInstructions"], "")
                    self.assertEqual(params["environments"], [])
                    self.assertEqual(params["dynamicTools"], [])
                    self.assertTrue(params["ephemeral"] and params["isolatedDynamicTools"])
                    return {
                        "thread": {"id": "trial-" + str(len(seen)), "ephemeral": True, "environments": []},
                        "isolatedDynamicTools": True,
                        "model": "gpt-6-luna",
                        "reasoningEffort": "high",
                    }
                self.assertEqual(method, "turn/start")
                seen.append(params["input"])
                return {"turn": {"id": "turn-" + str(len(seen))}}

            client.request.side_effect = request
            return client

        with patch.object(experiment, "start", side_effect=server):
            for i in range(2):
                with s.db:
                    s.enqueue(str(i), "Trial", "Owner", "task" + str(i), None, 1)
                s.tick()
                self.assertEqual(seen[i], [{"type": "text", "text": "task" + str(i)}])
                with s.db:
                    s.db.execute("UPDATE messages SET state='completed',output='ok' WHERE id=?", (str(i),))
                s.tick()
                self.assertNotIn(a["sid"], s.experiments)
        self.assertEqual(len(s.snapshot("Trial")["messages"]), 2)
        logs = (s.archive.agents / "Trial" / "experiment.jsonl").read_text().splitlines()
        self.assertEqual(
            [(json.loads(r)["message"], json.loads(r)["thread"]) for r in logs],
            [("0", "trial-0"), ("1", "trial-1")],
        )
        self.assertIsNone(s.client)

    def test_unsupported_server_stops_before_turn(self):
        self.create(profile=profiles.TOOL_FREE)
        c = Mock(cwd=self.root, events=queue.SimpleQueue())
        c.request.return_value = {"thread": {"id": "x"}}
        with patch.object(experiment, "start", return_value=c):
            self.s.enqueue("msg", "Trial", "user", "sample", None, 0)
            self.s.tick()
        self.assertEqual(self.s.one("SELECT state FROM messages WHERE id='msg'")[0], "failed")
        self.assertEqual([call.args[0] for call in c.request.call_args_list], ["thread/start"])
        self.assertIsNone(self.s.client)

    def test_whitelist_and_secrets(self):
        config = self.s.home / "config.toml"
        config.write_text('[mcp_servers.lab]\ncommand="test"\nargs=["private-token"]\n')
        p = dict(profiles.RESEARCH, mcp=["lab"], project_docs=True)
        a = self.create(profile=p)
        (self.root / "AGENTS.md").write_text("explicit")
        c = Mock(cwd=self.root, experiment_skills=[])
        args = experiment.options(self.s, a, c)
        self.assertEqual(args["developerInstructions"], "explicit")
        self.assertEqual(args["config"]["web_search"], "live")
        self.assertEqual(args["config"]["mcp_servers.lab"]["args"], ["private-token"])
        schema = self.s.snapshot("Trial")["profile_schema"]
        self.assertEqual(schema["mcp"], ["lab"])
        self.assertNotIn("private-token", json.dumps(schema))
        log = experiment.manifest(a, args, {"thread": {"id": "t"}}, c)
        self.assertEqual(log["mcp"], ["lab"])
        self.assertNotIn("private-token", json.dumps(log))
        config.write_text("[mcp_servers.lab]\nenabled=false\n")
        with self.assertRaises(RequestError):
            experiment.options(self.s, a, c)

    def test_mismatched_native_skill_inventory_is_rejected(self):
        c = Mock(cwd=self.root)
        c.request.return_value = {"data": [{"skills": [{"enabled": True, "path": "/extra", "name": "foreign"}]}]}
        with self.assertRaises(RequestError):
            experiment.restrict_skills(c, {})

    def test_daily_disconnect_does_not_cancel_experiment(self):
        self.create("DailyAgent", None)
        trial = self.create()
        s = self.s
        with s.db:
            for name in ("DailyAgent", "Trial"):
                s.enqueue(name, name, "user", "hello", None, 0)
            s.db.execute("UPDATE messages SET state='running'")
        client = Mock(events=queue.SimpleQueue(), connected=True)
        s.experiments[trial["sid"]] = client
        s.lost()
        self.assertEqual(
            dict(s.db.execute("SELECT name,state FROM messages")), {"DailyAgent": "unknown", "Trial": "running"}
        )
        client.connected = False
        s.drain()
        self.assertEqual(s.one("SELECT state FROM messages WHERE name='Trial'")[0], "unknown")
        self.assertFalse(s.experiments)
        client.disconnect.assert_called_once()

    def test_reopen_and_reuse_template(self):
        preset = dict(profiles.CLEAN, name="Control", prompt="one")
        self.create(profile=preset, save_profile=True)
        self.s.close()
        self.s = Space(self.root)
        self.assertFalse(self.s.archive.errors)
        self.assertEqual(json.loads(self.create("Again", "Control")["profile"]), preset)
        edited = self.create("Edited", dict(preset, prompt="two"))
        self.assertEqual(json.loads(edited["profile"])["name"], "Custom")
        self.assertEqual(json.loads(self.s.agent("Trial")["profile"]), preset)

    def test_schema_backward_compatibility_and_validation(self):
        schema = self.s.snapshot(None)["profile_schema"]
        old = {k: v for k, v in profiles.TOOL_FREE.items() if k not in schema["fields"]}
        self.assertEqual(
            json.loads(self.create(profile=old)["profile"]),
            dict(profiles.TOOL_FREE, name="Custom"),
        )
        self.assertIn("kokoro-space", schema["skills"])
        for change in (
            dict(history="bogus"),
            dict(tools="none", web_search=True),
            dict(memory=True, hooks="off"),
            dict(plugins=1),
            dict(model_context_window=-1),
            dict(project_doc_max_bytes=True),
            dict(output_schema="[]"),
            dict(auth="secret"),
        ):
            with self.subTest(change=change), self.assertRaises(RequestError):
                self.create("Other", dict(profiles.CLEAN, **change))

    def test_private_memory_saved_worker_gets_new_database(self):
        preset = dict(profiles.CLEAN, name="Private", memory=True)
        a = self.create(profile=preset, save_profile=True)
        b = self.s.action(dict(action="worker", owner_sid=a["sid"], name="PrivateWorker", profile="Private"))
        for name in ("Trial", "PrivateWorker"):
            memory = json.loads(self.s.agent(name)["memory"])
            self.assertFalse(memory["heartbeat"] or memory["worker"] or memory["source"] or memory["count"])
        self.assertNotEqual(a["sid"], b["sid"])
        self.assertFalse(self.s.rows("SELECT * FROM timers"))

    def test_runtime_flags_and_turn_parameters(self):
        p = dict(
            profiles.CLEAN,
            tools="native",
            prompt="source",
            prompt_role="developer",
            developer_instructions="additional",
            peer_envelope="off",
            shell_tool="on",
            hooks="off",
            goals=True,
            sandbox="workspace-write",
            approval_policy="on-request",
            model_auto_compact_token_limit=5000,
            service_tier="fast",
            output_schema='{"type":"object"}',
        )
        a = self.create(profile=p)
        c = Mock(cwd=self.root)
        args = experiment.options(self.s, a, c)
        self.assertFalse(profiles.peer_envelope(a))
        self.assertEqual(args["baseInstructions"], "")
        self.assertEqual(args["developerInstructions"], "source\nadditional")
        self.assertEqual(args["sandbox"], "workspace-write")
        self.assertEqual(args["approvalPolicy"], "on-request")
        self.assertEqual(args["config"]["model_auto_compact_token_limit"], 5000)
        self.assertEqual(args["serviceTier"], "fast")
        self.assertEqual(experiment.turn_options(p)["outputSchema"], {"type": "object"})
        flags = experiment.flags(p, set())
        for feature, flag in (("goals", "--enable"), ("shell_tool", "--enable"), ("hooks", "--disable")):
            self.assertEqual(flags[flags.index(feature) - 1], flag)

    def test_only_selected_skill_and_no_auth_or_proxy(self):
        for skill in ("selected", "unselected"):
            folder = self.s.home / "skills" / skill
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text("local")
        (self.s.home / "auth.json").write_text("dummy")
        a = self.create(
            profile=dict(
                profiles.CLEAN, skills=["selected"], auth="none", inherit_proxy=False, workspace="persistent"
            )
        )
        with (
            patch.dict(os.environ, OPENAI_API_KEY="dummy", HTTPS_PROXY="http://localhost:1234"),
            patch.object(experiment.Codex, "connect"),
            patch.object(experiment, "restrict_skills"),
        ):
            c = experiment.start(self.s, a)
            try:
                home = Path(c.env["CODEX_HOME"])
                self.assertFalse((home / "auth.json").exists())
                for key in ("OPENAI_API_KEY", "HTTPS_PROXY", "KOKORO_SPACE"):
                    self.assertNotIn(key, c.env)
                self.assertEqual([p.name for p in (home / "skills").iterdir()], ["selected"])
                self.assertEqual(c.cwd.name, a["sid"])
            finally:
                c.disconnect()
