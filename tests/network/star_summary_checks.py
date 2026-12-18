"""Star-only HTTP projection. No runner, real Space or model."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import ProxyHandler, Request, build_opener

from kokoro.core.space import Space
from kokoro.web.server import Handler, WebServer


class StarSummary(unittest.TestCase):
    def test_stored_endpoints_survive_reused_name(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, KOKORO_SPACES=str(work / "spaces"), KOKORO_NATIVE_HOME=str(work)))
        space = Space(work)
        self.addCleanup(space.close)
        http = self.enterContext(WebServer(("127.0.0.1", 0), Handler))
        http.space, http.stats = space, SimpleNamespace(latest=None)
        threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(http.terminal.shutdown)
        self.addCleanup(http.shutdown)

        def flow(panel):
            request = Request(
                f"http://127.0.0.1:{http.server_port}/api",
                json.dumps(dict(action="state", panel=panel, flow=True)).encode(),
                {"X-KoKoRo": "1", "Content-Type": "application/json", "X-Space-Key": http.access},
            )
            with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
                return json.load(response)["flow"]

        target = space.sessions.create("校验")["sid"]
        first = space.sessions.create("转交")["sid"]
        with space.db:
            space.enqueue("old", "校验", "转交", "合成记录", None, 2)
            space.db.execute("UPDATE messages SET state='completed' WHERE id='old'")
        space.action(dict(action="close", sid=first))
        space.action(dict(action="delete", sid=first, name="转交"))
        second = space.sessions.create("转交", owner_sid=target)["sid"]
        self.assertNotEqual(first, second)
        with space.db:
            space.enqueue("new", "校验", "转交", "合成记录", None, 2, auto=True)
            space.enqueue("partial", "校验", "转交", "旧版记录", None, 2)
            space.db.execute("UPDATE messages SET sender_sid=NULL WHERE id='partial'")
        self.assertEqual(
            [(m["id"], m["sender_sid"], m["target_sid"]) for m in flow("network")],
            [("partial", None, target), ("new", second, target), ("old", first, target)],
        )
        other = flow("flow")
        self.assertEqual([m["id"] for m in other], ["partial", "new", "old"])
        self.assertFalse(any("sender_sid" in m or "target_sid" in m for m in other))


if __name__ == "__main__":
    unittest.main()
