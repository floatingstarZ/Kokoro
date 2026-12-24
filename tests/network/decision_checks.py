"""Exercise decision twins with the real Codex CLI, an isolated Space and an offline model."""

import json
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

from web_checks import WebLab

from kokoro.core import delivery
from kokoro.core.space import Space
from kokoro.runtime import public_dir


class Twins(WebLab):
    def test_auto(self):
        self.server.release.set()
        s = self.s
        s.action(dict(action="send", name="dev", text="I prefer keyboard shortcuts"))
        self.until(lambda: self.done("dev", 1))
        source = s.agent("dev")["sid"]
        request = dict(action="decision", sid=source)
        child = s.action(request, key="first")
        self.assertEqual(child["decision_sid"], source)
        self.assertIsNone(child["parent_sid"])
        self.assertIsNone(child["owner_sid"])
        self.assertEqual(s.action(request, key="first")["sid"], child["sid"])
        self.assertIn(
            "I prefer keyboard shortcuts", s.history(child["name"])[0]["body"]
        )
        self.assertNotIn("分身命名", s.history(child["name"])[0]["body"])
        self.until(lambda: self.done("dev", 2) and self.done("offline-ok", 1))
        self.assertEqual(s.by_sid(child["sid"])["name"], "offline-ok")
        self.assertEqual(s.action(request, key="first")["name"], "offline-ok")
        self.assertNotEqual(s.agent("dev")["thread"], s.agent("offline-ok")["thread"])
        bodies = [json.loads(body) for body in self.server.inputs]
        twin = next(body for body in bodies if "首次对齐" in str(body["input"]))
        self.assertIn("你是决策分身", str(twin))
        self.assertFalse(any("multi_agent" in t.get("name", "") for t in twin["tools"]))
        self.assertNotIn("你是决策分身", str(bodies[0]))
        s.sessions.rename(source, "负责人")
        s.close()
        self.start_space()
        self.assertEqual(self.s.agent("offline-ok")["decision_sid"], source)
        self.s.action(dict(action="send", name="offline-ok", text="second"))
        self.until(lambda: self.done("offline-ok", 2))
        self.assertIn("你是决策分身", str(json.loads(self.server.inputs[-1])))

    def test_manual_and_collisions(self):
        s = self.s
        source = s.agent("dev")["sid"]
        s.sessions.create("offline-ok")
        auto = s.action(dict(action="decision", sid=source))
        other = s.action(dict(action="decision", sid=source))
        self.assertNotEqual(auto["name"], other["name"])
        s.sessions.rename(other["sid"], "手选")
        self.server.release.set()
        self.until(lambda: self.done("dev", 2))
        self.assertEqual(s.by_sid(auto["sid"])["name"], auto["name"])
        self.assertEqual(s.by_sid(other["sid"])["name"], "手选")
        with self.assertRaises(ValueError):
            s.action(dict(action="decision", sid=source, name="qa"))
        self.assertIsNone(s.agent("qa")["decision_sid"])
        s.action(dict(action="close", sid=source))
        with self.assertRaises(ValueError):
            s.action(dict(action="decision", sid=source))

    def test_portable(self):
        s = self.s
        source = s.agent("dev")["sid"]
        child = s.action(
            dict(
                action="decision",
                sid=source,
                name="星策",
                goal=dict(objective="portable", count=2, patrol={}),
            )
        )
        self.assertEqual(s.history("dev"), [])
        self.server.release.set()
        self.until(lambda: self.done("星策", 1))
        work = self.work / "moved"
        work.mkdir()
        s.close()
        for name in ("星策", "星策-巡检", "dev"):
            shutil.copytree(s.archive.agents / name, public_dir(work) / "agents" / name)
        self.s = moved = Space(work)
        self.assertFalse(moved.archive.errors)
        self.assertTrue(moved.snapshot("星策")["goal"]["paused"])
        self.assertIsNone(moved.agent("星策-巡检")["patrol_due"])
        self.assertEqual(moved.agent("星策-巡检")["patrol_sid"], child["sid"])
        moved.action(dict(action="goal-resume", sid=child["sid"]))
        self.assertGreater(moved.agent("星策-巡检")["patrol_due"], time.time())
        self.assertEqual(moved.snapshot("星策")["goal"]["count"], 2)
        self.assertEqual(moved.by_sid(child["sid"])["decision_sid"], source)
        moved.action(dict(action="close", sid=source))
        moved.action(dict(action="delete", sid=source, name="dev"))
        moved.sessions.create("dev")
        self.assertIsNone(
            next(a for a in moved.agents() if a["name"] == "星策")["decision_name"]
        )
        self.assertIn(
            "你是决策分身", moved.thread_options("星策")["developerInstructions"]
        )

    def test_duplicate_goal_import(self):
        s = self.s
        lead = s.action(dict(action="decision", sid=s.agent("dev")["sid"], name="星策",
                             goal=dict(objective="迁移验收", count=2)))
        source = s.archive.agents / lead["name"] / "manifest.json"
        original = json.loads(source.read_text())
        item = dict(id="task1", title="第一项", evidence="检查记录")
        for i, second in enumerate((dict(item, title="第二项"), dict(item, id="task2")), 1):
            name = f"copy{i}"
            path = s.archive.agents / name
            path.mkdir()
            goal = dict(original["goal"], accepted=[item, second])
            manifest = dict(original, name=name, sid=str(i)*32, goal=goal)
            (path / "manifest.json").write_text(json.dumps(manifest))
        s.archive.scan()
        self.assertEqual(set(s.archive.errors), {"copy1", "copy2"})
        self.assertEqual({a["name"] for a in s.agents()}, {"dev", "qa", "星策"})
        self.assertEqual(s.snapshot("星策")["goal"]["accepted"], [])

    def test_peer(self):
        self.server.plan = {"make-decision": ["kokoro", "星策"]}
        self.server.release.set()
        self.s.action(dict(action="send", name="dev", text="make-decision"))
        self.until(lambda: self.done("dev", 1) and self.done("星策", 1))
        twin = self.s.agent("星策")
        self.assertEqual(twin["decision_sid"], self.s.agent("dev")["sid"])
        self.server.release.clear()
        self.s.action(dict(action="send", name="星策", text="hold"))
        self.until(
            lambda: (
                len(self.server.inputs) >= 4
                and self.s.history("星策")[-1]["state"] == "running"
            )
        )

        def act(op, **kwargs):
            return self.s.peer(twin["thread"], dict(action=op, **kwargs))

        for op in ("send", "timer", "create", "reply", "rework-start"):
            with self.assertRaises(ValueError):
                act(op, name="qa", text="not a worker")
        worker = act("worker", name="实现")
        self.assertEqual(worker["owner_sid"], twin["sid"])
        act("send", name="实现", text="go", return_result=True)
        self.server.release.set()
        self.until(lambda: self.done("实现", 1) and self.done("星策", 3))

    def test_goal(self):
        s = self.s
        self.server.plan = {
            "create-goal": [
                "kokoro",
                "领航",
                "--goal",
                "改善体验",
                "--count",
                "3",
                "--focus",
                "键盘优先",
            ]
        }
        shutil.copytree(
            Path(__file__).resolve().parents[2] / "shared/skills/kokoro",
            s.skills / "kokoro",
        )
        self.server.release.set()
        s.action(dict(action="send", name="dev", text="create-goal"))
        self.until(lambda: self.done("dev", 1) and self.done("领航", 1))
        self.assertIn("kokoro/SKILL.md", self.server.inputs[0])
        first = next(json.loads(body)["input"] for body in self.server.inputs
                     if "首次对齐" in str(json.loads(body)["input"]))
        self.assertIn("键盘优先", str(first))
        self.server.plan = {"[KoKoRo peer: 工程]": lambda _: self.server.release.clear()}
        twin = s.agent("领航")
        self.assertEqual(json.loads(twin["goal"])["patrol"]["minutes"], 30)

        def act(op, **kwargs):
            return s.peer(twin["thread"], dict(action=op, **kwargs))

        def hold():
            self.until(lambda: not self.server.release.is_set() and s.history("领航")[-1]["state"] == "running")

        self.server.release.clear()
        s.action(dict(action="send", name="领航", text="start"))
        hold()
        act("worker", name="工程")
        with self.assertRaises(ValueError):
            act("goal-accept", title="提前", evidence="无")
        for i in range(3):
            job = act("send", name="工程", text=f"work {i}")
            self.server.release.set()
            self.until(lambda i=i: self.done("工程", i + 1))
            hold()
            item = dict(title=f"成果 {i}", evidence=f"检查 {i}")
            self.assertEqual(s.history("领航")[-1]["reply_to"], job["id"])
            for _ in range(2):
                self.assertEqual(act("goal-accept", **item)["remaining"], 2 - i)
            with self.assertRaises(ValueError):
                act("goal-accept", title="重复", evidence="无")
            if not i:
                s.action(dict(action="goal-pause", sid=twin["sid"]))
                with self.assertRaises(ValueError):
                    act("send", name="工程", text="暂停")
                s.action(dict(action="goal-resume", sid=twin["sid"]))
        with self.assertRaises(ValueError):
            act("send", name="工程", text="超额")
        self.server.release.set()
        self.until(lambda: self.done("领航", 6))
        self.assertEqual(len(s.snapshot("领航")["goal"]["accepted"]), 3)
        s.close()
        self.start_space()
        self.assertEqual(len(self.s.snapshot("领航")["goal"]["accepted"]), 3)

    def test_goal_skill_loop(self):
        s = self.s
        self.server.release.set()
        twin = s.action(
            dict(
                action="decision",
                sid=s.agent("dev")["sid"],
                name="星策",
                goal=dict(objective="检查键盘操作", count=1),
            )
        )
        s.sessions.create("验证", owner_sid=twin["sid"])
        self.server.plan = {
            "首次对齐": ["send", "验证", "run"],
            "[KoKoRo peer: 验证]": ["goal-accept", "键盘操作", "快捷键测试通过"],
        }
        self.until(lambda: self.done("星策", 2))
        self.assertEqual(s.snapshot("星策")["goal"]["accepted"][0]["title"], "键盘操作")
        self.assertEqual(len(s.history("验证")), 1)

    def test_patrol(self):
        s = self.s
        self.server.release.set()
        task = dict(action="decision", sid=s.agent("dev")["sid"], name="星策", request_id="new-goal",
                    goal=dict(objective="检查键盘操作", count=1, patrol={}))
        sid = s.action(task, key=task["request_id"])["sid"]
        self.assertEqual(s.action(task, key=task["request_id"])["sid"], sid)
        w = "星策-巡检"
        self.assertEqual(s.agent(w)["patrol_sid"], sid)
        self.assertIsNone(s.agent(w)["owner_sid"])
        self.assertAlmostEqual(s.agent(w)["patrol_due"], time.time()+1800, delta=3)
        self.assertEqual(s.thread_options(w)["config"]["web_search"], "live")
        self.until(lambda: self.done("星策", 1))
        self.assertFalse(s.history(w))
        with s.db:
            s.db.execute("UPDATE agents SET patrol_due=1 WHERE name=?", (w,))
        self.server.final = lambda body: "【正常】等待在途任务"
        delivery.timers(s)
        with self.assertRaises(ValueError):
            s.action(dict(action="goal-check", sid=sid))
        self.until(lambda: self.done(w, 1))
        self.assertTrue(self.done("星策", 1))
        self.server.final = lambda body: "【建议】检查移动端焦点"
        s.action(dict(action="goal-check", sid=sid))
        self.until(lambda: self.done("星策", 2))
        self.assertEqual(s.history("星策")[-1]["reply_to"], s.history(w)[-1]["id"])
        self.assertFalse(s.snapshot("星策")["goal"]["accepted"])
        s.sessions.create("验证", owner_sid=sid)
        self.server.final = lambda body: "【已修复】恢复测试环境，复验通过"
        self.server.plan = {
            "[KoKoRo peer: 星策-巡检]": ["send", "验证", "检查键盘"],
            "[KoKoRo peer: 验证]": ["goal-accept", "键盘操作", "快捷键测试通过"],
        }
        s.action(dict(action="goal-check", sid=sid))
        self.until(lambda: self.done("星策", 4))
        self.assertTrue(self.done(w, 3))
        self.assertTrue(self.done("验证", 1))
        self.assertEqual(len(s.snapshot("星策")["goal"]["accepted"]), 1)
        self.assertIsNone(s.agent(w)["patrol_due"])

    def test_patrol_late_report_after_resume(self):
        s = self.s
        sid = s.action(dict(action="decision", sid=s.agent("dev")["sid"], name="星策",
                            goal=dict(objective="恢复巡检", count=1, patrol={})))["sid"]
        watcher = "星策-巡检"
        for reviewed in (False, True):
            mid = s.action(dict(action="goal-check", sid=sid))["id"]
            with s.db:
                s.db.execute("UPDATE messages SET state='running',turn=id WHERE id=?", (mid,))
            s.lost()
            self.assertEqual(s.history(watcher)[-1]["state"], "unknown")
            if reviewed:
                s.action(dict(action="review", name=watcher, id=mid))
            s.action(dict(action="goal-pause", sid=sid))
            s.action(dict(action="goal-resume", sid=sid))
            turn = dict(id=mid, status="completed", items=[dict(type="agentMessage", text="【异常】迟到报告")])
            delivery.handle_event(s, dict(method="turn/completed", params=dict(turn=turn)))
            self.assertEqual(s.history(watcher)[-1]["output"], "【异常】迟到报告")
            self.assertFalse(s.action(dict(action="status", id=mid))["replies"])
        self.assertGreater(s.agent(watcher)["patrol_due"], time.time())

    def test_patrol_naming(self):
        s = self.s
        self.server.release.set()
        lead = s.action(dict(action="decision", sid=s.agent("dev")["sid"],
                             goal=dict(objective="test", count=1, patrol={})))
        self.until(lambda: self.done("dev", 1) and self.done("offline-ok", 1))
        self.assertEqual(s.agent("offline-ok-巡检")["patrol_sid"], lead["sid"])

    def test_patrol_lifecycle(self):
        s = self.s
        for minutes in (-1, 0, True, 1.2, "60", 525601):
            with self.assertRaises(ValueError):
                s.action(dict(action="decision", sid=s.agent("dev")["sid"], name="星策",
                              goal=dict(objective="test", count=1, patrol=dict(minutes=minutes))))
        sid = s.action(dict(action="decision", sid=s.agent("dev")["sid"], name="星策",
                            goal=dict(objective="test", count=1, patrol=dict(minutes=7, search=False))))["sid"]
        w = "星策-巡检"
        self.assertEqual(s.thread_options(w)["config"]["web_search"], "disabled")
        self.assertAlmostEqual(s.agent(w)["patrol_due"], time.time()+420, delta=3)
        s.sessions.rename(sid, "新星")
        s.action(dict(action="goal-check", sid=sid))
        self.assertIn("新星", s.history(w)[-1]["body"])
        s.action(dict(action="goal-pause", sid=sid))
        self.assertEqual(s.history(w)[-1]["state"], "cancelled")
        self.assertIsNone(s.agent(w)["patrol_due"])
        s.action(dict(action="goal-resume", sid=sid))
        due = s.agent(w)["patrol_due"]
        s.close()
        self.start_space()
        s = self.s
        self.assertEqual(s.agent(w)["patrol_due"], due)
        for key in (sid, s.agent(w)["sid"]):
            s.action(dict(action="close", sid=key))
            self.assertIsNone(s.agent(w)["patrol_due"])
            with self.assertRaises(ValueError):
                s.action(dict(action="goal-check", sid=sid))
            s.action(dict(action="reopen", sid=key))
            self.assertGreater(s.agent(w)["patrol_due"], time.time())
        s.action(dict(action="delete", sid=sid, name="新星", direct=True))
        self.assertIsNone(s.agent(w)["patrol_due"])

    def test_goal_restart(self):
        self.server.release.set()
        source = self.s.agent("dev")["sid"]
        twin = self.s.action(
            dict(action="decision", sid=source, name="领航",
                 goal=dict(objective="恢复测试", focus="原线程", count=2))
        )
        worker = self.s.sessions.create("验证", owner_sid=twin["sid"])
        open_ws, expect = self.terminal_helpers()
        self.server.plan = {
            "首次对齐": ["send", "验证", "检查 1"],
            "继续检查": ["send", "验证", "检查 2"],
            "核对结果": ["send", "验证", "禁止重复派工"],
            "[KoKoRo peer: 验证]": ["goal-accept", "成果 1", "依据 1"],
        }
        self.until(lambda: self.done("领航", 2))
        for i, command in enumerate(("继续检查", "核对结果"), 1):
            goal = self.s.snapshot("领航")["goal"]
            jobs = self.s.history("验证")
            self.assertEqual(len(jobs), i)
            self.assertEqual(
                goal["accepted"],
                [dict(id=m["id"], title=f"成果 {n}", evidence=f"依据 {n}") for n, m in enumerate(jobs, 1)],
            )
            thread = self.s.by_sid(twin["sid"])["thread"]
            history = self.s.history("领航")
            self.s.close()
            self.start_space()
            self.assertFalse(self.s.archive.errors)
            self.assertEqual(self.s.by_sid(twin["sid"])["decision_sid"], source)
            self.assertEqual(self.s.by_sid(worker["sid"])["owner_sid"], twin["sid"])
            manifest = self.s.archive.agents / "领航" / "manifest.json"
            self.assertEqual(json.loads(manifest.read_text())["goal"], goal)
            ws = open_ws("领航")
            expect(ws, "OpenAI Codex")
            native = self.s.client.request("thread/read", dict(threadId=thread, includeTurns=True))["thread"]
            self.assertEqual(self.s.by_sid(twin["sid"])["thread"], thread)
            self.assertEqual([t["id"] for t in native["turns"]], [m["turn"] for m in history])
            self.assertEqual(self.s.history("领航"), history)
            self.assertEqual(self.s.history("验证"), jobs)
            self.assertEqual(self.s.snapshot("领航")["goal"], goal)
            self.server.plan["[KoKoRo peer: 验证]"] = ["goal-accept", "成果 2", "依据 2"]
            ws.send(command.encode())
            time.sleep(0.35)  # End the CLI paste burst before Enter.
            ws.send(b"\r")
            self.until(lambda: self.done("领航", 4 if i == 1 else 5))
            ws.close()
        self.assertTrue(any("Goal 已暂停或已达成" in str(json.loads(body)["input"]) for body in self.server.inputs))
        self.assertEqual(self.s.history("验证"), jobs)
        self.assertEqual(self.s.snapshot("领航")["goal"], goal)

    def test_goal_parallel(self):
        s = self.s
        twin = s.action(
            dict(
                action="decision",
                sid=s.agent("dev")["sid"],
                name="星策",
                goal=dict(objective="测试", count=1),
            )
        )
        s.sessions.create("验证", owner_sid=twin["sid"])
        self.until(lambda: s.history("星策")[-1]["state"] == "running")
        thread = s.agent("星策")["thread"]

        def send(key):
            return s.peer(
                thread, dict(action="send", name="验证", text="go", request_id=str(key))
            )

        for i in range(10):
            self.assertEqual(send(i)["id"], send(i)["id"])
        self.assertEqual(len(s.history("验证")), 10)
        self.assertTrue(all(m["state"] == "queued" for m in s.history("验证")))
        self.server.release.set()

    def test_capacity(self):
        s = self.s
        sid = s.agent("dev")["sid"]
        self.server.release.set()
        s.action(dict(action="send", name="dev", text="source"))
        self.until(lambda: self.done("dev", 1))
        for i in range(18):
            s.sessions.create(f"agent{i}")
        s.sessions.create("extra")
        s.action(dict(action="fork", name="dev", sid=sid, new_name="branch"))
        s.action(dict(action="worker", name="worker", owner_sid=sid))
        s.action(dict(action="decision", sid=sid, name="知意"))
        qa = s.agent("qa")["sid"]
        s.action(dict(action="close", sid=qa))
        s.action(dict(action="reopen", sid=qa))
        self.assertEqual(sum(not a["closed_at"] for a in s.agents()), 24)
        self.assertEqual(s.running_count(), 0)

    def test_running_limit(self):
        s = self.s
        names = [f"v{i}" for i in range(22)]
        for name in names:
            s.sessions.create(name)
            s.action(dict(action="send", name=name, text="first"))
        s.action(dict(action="send", name="v0", text="second"))
        s.tick()
        self.assertEqual(s.snapshot(None)["running_count"], 20)
        self.assertEqual([s.history(n)[0]["state"] for n in names], ["running"] * 20 + ["queued"] * 2)
        self.assertIsNone(s.agent("v20")["thread"])
        self.assertEqual(s.history("v0")[1]["state"], "queued")
        s.action(dict(action="interrupt", name="v1", id=s.history("v1")[0]["id"]))
        self.until(lambda: s.history("v20")[0]["state"] == "running")
        self.assertEqual(s.running_count(), 20)
        self.assertEqual(s.history("v21")[0]["state"], "queued")
        self.server.release.set()
        self.until(lambda: s.running_count() == 0 and not s.one("SELECT 1 FROM messages WHERE state='queued'"))
        self.assertEqual(len(s.history("v0")), 2)
        self.assertTrue(self.done("v21", 1))

    def test_upgrade_and_tree(self):
        from kokoro.tui.dashboard import agent_tree

        s = self.s
        root = s.agent("dev")["sid"]
        for i in range(18):
            s.sessions.create(f"old{i}")
        child = s.action(dict(action="decision", sid=root, name="星策"))
        worker = s.sessions.create("验收", owner_sid=child["sid"])
        s.action(dict(action="pin", sid=worker["sid"], pinned=True))
        s.close()
        self.start_space()
        rows = self.s.agents()
        self.assertEqual(len(rows), 22)
        self.assertFalse(any(a["closed_at"] for a in rows))
        self.assertFalse(self.s.agent("验收")["closed_at"])
        self.assertEqual([r[0]["name"] for r in agent_tree(rows, set(), root)][:3],
                         ["dev", "星策", "验收"])
        folded = list(agent_tree(rows, {root}, root))
        self.assertNotIn("星策", [r[0]["name"] for r in folded])

    def test_invalid_goals(self):
        s = self.s
        for count in (0, -1, 101, 1.5, True, "2"):
            with self.assertRaises(ValueError):
                s.action(
                    dict(
                        action="decision",
                        sid=s.agent("dev")["sid"],
                        goal=dict(objective="test", count=count),
                    )
                )
        self.assertEqual(len(s.agents()), 2)
        self.assertEqual(s.history("dev"), [])

    def test_patrol_authority(self):
        s = self.s
        self.server.release.set()
        sid = s.action(dict(action="decision", sid=s.agent("dev")["sid"], name="星策",
                            goal=dict(objective="test", count=1, patrol={})))["sid"]
        self.until(lambda: self.done("星策", 1))
        self.server.release.clear()
        self.server.final = lambda body: "【异常】检查到任务中断"
        s.action(dict(action="goal-check", sid=sid))
        self.until(lambda: s.history("星策-巡检")[-1]["state"] == "running")
        watcher = s.agent("星策-巡检")
        with self.assertRaises(ValueError):
            s.peer(watcher["thread"], dict(action="worker", name="越权"))
        self.server.plan = {"[KoKoRo peer: 星策-巡检]": lambda _: self.server.release.clear()}
        self.server.release.set()
        self.until(lambda: not self.server.release.is_set() and s.history("星策")[-1]["state"] == "running")
        with self.assertRaises(ValueError):
            s.peer(s.agent("星策")["thread"], dict(action="goal-accept", title="巡检", evidence="报告"))
        self.server.release.set()
        self.until(lambda: self.done("星策", 2))
        self.assertEqual(s.history("星策")[-1]["body"], "【异常】检查到任务中断")
        self.server.release.clear()
        s.action(dict(action="goal-check", sid=sid))
        self.until(lambda: s.history("星策-巡检")[-1]["state"] == "running")
        s.action(dict(action="goal-pause", sid=sid))
        self.server.release.set()
        self.until(lambda: self.done("星策-巡检", 2))
        self.assertTrue(self.done("星策", 2))

    def test_browser(self):
        url = f"http://127.0.0.1:{self.http.server_port}"
        s = self.s
        sid = s.agent("dev")["sid"]
        s.sessions.rename(sid, "织心")
        s.sessions.rename(s.agent("qa")["sid"], "绘心")
        self.server.release.set()
        s.action(dict(action="send", name="织心", text="优先改善 TUI，保持代码简洁。"))
        self.until(lambda: self.done("织心", 1))
        s.action(dict(action="fork", sid=sid, name="织心", new_name="交互实验"))
        s.sessions.create("织心-复核", owner_sid=sid)
        browser = ["node", Path(__file__).with_suffix(".cjs"), url, self.http.access]
        subprocess.run(browser, check=True, timeout=40)
        lead = s.agent("知意")["sid"]
        s.sessions.create("交互验证", owner_sid=lead)
        self.server.final = lambda body: "【异常】键盘操作测试中断，建议由交互验证复查。"
        s.action(dict(action="goal-check", sid=lead))
        self.until(lambda: self.done("知意", 3))
        subprocess.run([*browser, "report"], check=True, timeout=40)
        subprocess.run([*browser, "memory"], check=True, timeout=40)
        main = s.agent("初见")
        self.assertEqual(json.loads(main["memory"])["count"], 1)
        self.assertEqual(s.agent("初见-执行")["owner_sid"], main["sid"])
        self.assertFalse(s.one("SELECT 1 FROM heartbeats WHERE sid=?", main["sid"]))


if __name__ == "__main__":
    names = sys.argv[1:] or [
        n for n in Twins.__dict__ if n.startswith("test_") and n != "test_browser"
    ]
    suite = unittest.TestSuite(Twins(name) for name in names)
    raise SystemExit(
        not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()
    )
