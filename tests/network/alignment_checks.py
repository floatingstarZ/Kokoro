"""Run against the actual Web handler, temporary Codex homes and a loopback model only."""

import json
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import web_checks
from lifecycle import SlowResponses

ANSWER = {"目标": "上线简洁的主页", "计划": "先看小样", "个人偏好": "保留留白", "下一步": "先看手机效果"}
ATTACK = '</textarea><img src=x onerror="alert(1)">'


class Trials(web_checks.WebLab):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, KOKORO_ALIGNMENT_API_KEY=""))
        self.server.release.set()
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        self.sid = self.s.agent("dev")["sid"]
        self.target = self.s.agent("qa")["sid"]
        self.requests = []
        self.reply = dict(ANSWER)
        self.hold = threading.Event()
        self.addCleanup(self.hold.set)

        def model(handler):
            if handler.headers.get("Authorization"):
                return handler.send_error(403)
            import io
            body = handler.rfile.read(int(handler.headers["Content-Length"]))
            data = json.loads(body)
            if data.get("tools") != [] or not data.get("input"):
                handler.rfile = io.BytesIO(body)
                return web_checks.peer_responses(handler)
            self.requests.append(data)
            text = data["input"][0]["content"]
            if "DELAY" in text:
                self.hold.wait(10)
            if self.reply == "error":
                return handler.send_error(500, "SECRET")
            part = dict(type="output_text", text=json.dumps(self.reply))
            msg = dict(type="message", role="assistant", content=[part], status="completed")
            if self.reply == "tool":
                msg = dict(type="function_call", name="exec_command", arguments="touch NEVER")
            result = dict(status="completed", output=[msg])
            raw = json.dumps(dict(type="response.completed", response=result))
            payload = f"event: response.completed\ndata: {raw}\n\n".encode()
            handler.send_response(200)
            handler.send_header("Content-Length", str(len(payload)))
            handler.send_header("Content-Type", "text/event-stream")
            handler.end_headers()
            handler.wfile.write(payload)

        self.enterContext(patch.object(SlowResponses, "do_POST", model))

    def api(self, op, **kwargs):
        body = dict(action="alignment", sid=self.sid, op=op)
        body.update(kwargs)
        req = Request(self.url + "/api", data=json.dumps(body).encode(),
                      headers={"X-KoKoRo": "1", "X-Space-Key": self.http.access,
                               "Content-Type": "application/json"})
        with urlopen(req, timeout=5) as r:
            return json.load(r)

    def seed(self):
        for text in ("前文：我在设计主页，喜欢简洁。", "当时原话：只看移动版。", "DELAY 后文哨兵", "末尾哨兵"):
            self.s.action(dict(action="send", name="dev", text=text))
        self.s.action(dict(action="send", name="qa", text="其他会话哨兵"))
        self.until(lambda: self.done("dev", 4) and self.done("qa", 1))
        self.s.archive.sync(force=True)
        self.points = [p["id"] for p in self.api("list")["points"]][::-1]
        self.assertEqual(self.points, [r["id"] for r in self.s.history("dev")[1:]])

    def start_trial(self, index=0):
        args = dict(point=self.points[index], target=self.target)
        preview = self.api("preview", **args)
        return self.api("send", trial=preview["trial"], confirm=True, **args)["id"]

    def result(self, trial):
        self.wait_for(lambda: self.api("get", trial=trial)["state"] != "running", 5)
        return self.api("get", trial=trial)

    def test_boundary(self):
        self.seed()
        first, point, after, last = self.s.history("dev")
        log = self.s.archive.rollouts[self.s.agent("dev")["thread"]]
        log.conversation.turns[point["turn"]]["completed_text"] = "原答哨兵"
        with self.s.db:
            self.s.db.execute("UPDATE messages SET output='工具哨兵',ts=0")
            self.s.db.execute("UPDATE messages SET rowid=-1 WHERE id=?", (last["id"],))
        args = dict(point=point["id"], target=self.target)
        view = self.api("preview", **args)
        self.assertIn(first["body"], view["prompt"])
        self.assertIn("offline-ok", view["prompt"])
        self.assertFalse(self.requests)
        args["trial"] = view["trial"]
        with self.assertRaises(HTTPError):
            self.api("send", **args)
        with self.assertRaises(HTTPError):
            self.api("send", **dict(args, point=after["id"]), confirm=True)
        self.api("send", **args, confirm=True, prompt="伪造哨兵")
        self.api("send", **args, confirm=True)
        result = self.result(view["trial"])
        self.assertEqual(result["answer"], ANSWER)
        self.assertNotIn("original", result)
        req, = self.requests
        self.assertEqual(req, dict(input=[dict(role="user", content=view["prompt"])], model=view["model"],
                                   tools=[], store=False, stream=True))
        self.assertNotRegex(str(req), "哨兵|当时原话|environment_context")
        self.assertEqual(len(self.s.history("qa")), 1)

    def test_identity(self):
        self.seed()
        args = dict(target=self.target, point=self.points[0])
        view = self.api("preview", **args)
        self.s.sessions.rename(self.target, "other")
        self.s.sessions.create("qa")
        with self.assertRaises(HTTPError):
            self.api("send", trial=view["trial"], confirm=True, **args)
        with self.assertRaises(HTTPError):
            self.api("send", trial=view["trial"], confirm=True, point=args["point"],
                     target=self.s.agent("qa")["sid"])
        self.assertFalse(self.requests)
        trial = self.start_trial()
        self.assertEqual(self.result(trial)["agent"], "other")
        self.s.sessions.rename(self.sid, "new")
        new = self.s.sessions.create("dev")
        with self.assertRaises(HTTPError):
            self.api("get", sid=new["sid"], trial=trial)
        self.assertEqual(self.api("list", sid=new["sid"])["trials"], [])
        self.assertEqual(self.api("list")["trials"][0]["id"], trial)

    def test_reordered(self):
        self.seed()
        slow = self.start_trial(-1)
        self.wait_for(lambda: len(self.requests) == 1, 4)
        with self.assertRaises(HTTPError):
            self.api("reveal", trial=slow)
        fast = self.start_trial()
        self.result(fast)
        self.assertIn("只看移动版", self.api("reveal", trial=fast)["original"])
        self.assertEqual(self.api("get", trial=slow)["state"], "running")
        self.hold.set()
        self.result(slow)
        self.assertIn("末尾哨兵", self.api("reveal", trial=slow)["original"])
        self.api("save", trial=slow, feedback="agree")
        self.api("save", trial=fast, feedback="correct", correction=ATTACK)
        self.s.close()
        self.start_space()
        self.assertEqual(self.api("get", trial=fast)["correction"], ATTACK)
        self.assertEqual(self.api("get", trial=slow)["feedback"], "agree")

    def test_invalid(self):
        self.assertEqual(self.api("list")["points"], [])
        self.seed()
        for reply in ("error", {}, "tool", dict(ANSWER, 计划=" "), dict(ANSWER, 计划=chr(0xd800))):
            self.reply = reply
            trial = self.start_trial()
            result = self.result(trial)
            self.assertEqual(result["state"], "failed")
            self.assertNotIn("SECRET", str(result))
            with self.assertRaises(HTTPError):
                self.api("reveal", trial=trial)
            with self.assertRaises(HTTPError):
                self.api("save", trial=trial, feedback="agree")
        self.assertFalse((self.work / "NEVER").exists())
        with self.s.db:
            self.s.db.execute("UPDATE messages SET timer_id='clock' WHERE id=?", (self.points[0],))
            self.s.db.execute("UPDATE messages SET sender='qa' WHERE id=?", (self.points[1],))
            self.s.db.execute("UPDATE messages SET state='failed' WHERE id=?", (self.points[2],))
        self.assertEqual(self.api("list")["points"], [])

    def test_stale_preview(self):
        self.seed()
        args = dict(point=self.points[0], target=self.target)
        t = self.api("preview", **args)["trial"]
        turn = self.s.history("dev")[0]["turn"]
        log = self.s.archive.rollouts[self.s.agent("dev")["thread"]]
        log.conversation.turns[turn]["completed_text"] = "变更哨兵"
        with self.assertRaises(HTTPError):
            self.api("send", **args, trial=t, confirm=True)
        log.conversation.turns[turn]["end_sequence"] = log.conversation.sequence + 1
        with self.assertRaises(HTTPError):
            self.api("preview", **args)
        self.assertFalse(self.requests)

    def test_browser(self):
        self.seed()
        self.reply["计划"] += ATTACK
        test = Path(__file__).with_suffix(".cjs")
        subprocess.run(["node", test, self.url, self.http.access], cwd=Path.cwd(), check=True, timeout=45)
        req, = self.requests
        self.assertNotRegex(str(req), "当时原话|哨兵|工具")
        self.assertEqual(self.api("list")["trials"][0]["feedback"], "correct")


if __name__ == "__main__":
    names = sys.argv[1:] or [k for k in Trials.__dict__ if k.startswith("test_") and k != "test_browser"]
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(Trials(k) for k in names)).wasSuccessful())
