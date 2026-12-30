"""Companion API scope without a phone, a broker or model credentials."""
import unittest
from unittest.mock import Mock

from kokoro.web.phone import mobile


class Phone(unittest.TestCase):
    def test_send(self):
        api = Mock()
        data = dict(action="send", sid="a", text="hello", request_id="1"*32,
                    name="another", auto=True, return_result=True)
        for _ in range(2):
            self.assertTrue(mobile(api, data)["ok"])
        self.assertEqual(api.call_args_list[0], api.call_args_list[1])
        api.assert_called_with("send", sid="a", text="hello", request_id="phone-"+"1"*32)

    def test_reject(self):
        api = Mock()
        for command in ("create", "delete", "approval", "interrupt", "stop", "timer", "terminal"):
            with self.assertRaises(ValueError):
                mobile(api, dict(action=command, sid="a"))
        for patch in (dict(sid=""), dict(text=" "), dict(text="x"*10001), dict(request_id="")):
            with self.assertRaises(ValueError):
                mobile(api, dict(action="send", sid="a", text="hey", request_id="a"*32) | patch)
        api.assert_not_called()

    def test_state(self):
        agent = dict(name="A", sid="a", closed_at=None, thread="unnecessary")
        rows = [dict(id=str(i), body="test", turn="private") for i in range(60)]
        api = Mock(return_value=dict(agents=[agent, dict(agent, closed_at=1)], messages=rows,
                                    terminal={"token":"private"}, approval={}, events=[1], goal=None))
        request = dict(action="state", sid="a", panel="terminals", watch=["a"], history_version="v")
        result = mobile(api, request)
        api.assert_called_once_with("state", sid="a", panel="", watch=["a"], history_version="v")
        self.assertEqual(set(result), {"agents", "messages", "goal", "has_more", "history_sync"})
        self.assertTrue(result["has_more"])
        self.assertEqual(result["agents"], [dict(name="A", sid="a", closed_at=None)])
        self.assertEqual(len(result["messages"]), 30)
        self.assertEqual(result["messages"][0], dict(id="30", body="test", record="msg:30"))
        api.return_value["messages"] = None
        self.assertIsNone(mobile(api, request)["messages"])
        api.return_value = {"unchanged": True, "system": {}}
        self.assertEqual(mobile(api, request), {"unchanged": True})

    def test_history_preserves_whole_turn_and_fork_keys(self):
        agent = dict(name="A", sid="a", closed_at=None)
        base = [dict(inherited=True, body="same", source_thread="private") for _ in range(3)]
        local = [dict(id="0", body="start"), dict(record="input:0:i", body="additional")]
        local += [dict(id=str(i)) for i in range(1, 30)]
        api = Mock(return_value=dict(agents=[agent], messages=base + local, selected="A"))
        request = dict(action="history", sid="a", watch=["b"], panel="network", history_version="v")
        tail = mobile(api, request)
        api.assert_called_once_with("state", sid="a", panel="")
        self.assertEqual([m["record"] for m in tail["messages"][:2]], ["msg:0", "input:0:i"])
        self.assertTrue(tail["has_more"])
        api.return_value["messages"] = base + local[:2]
        self.assertEqual([m["record"] for m in mobile(api, request)["messages"][:3]],
                         ["base:a:3", "base:a:2", "base:a:1"])
        page = [dict(row, record=f"base:a:{3-i}") for i, row in enumerate(base)]
        api.side_effect = [dict(agents=[agent]), dict(messages=page, has_more=False)]
        older = mobile(api, dict(request, before="msg:0", after="msg:1", limit=10000))
        api.assert_called_with("history", sid="a", before="msg:0", limit=30)
        self.assertFalse(older["has_more"])
        self.assertEqual(older["messages"], mobile(Mock(return_value=api.return_value), request)["messages"][:3])
        self.assertNotIn("source_thread", older["messages"][0])

    def test_history_rejects_closed_and_invalid_cursors(self):
        api = Mock(return_value=dict(agents=[dict(name="A", sid="a", closed_at=1)], messages=[]))
        for before in ("base:b:1", ["msg:0"], "msg:" + "x"*512, ""):
            with self.assertRaises(ValueError):
                mobile(api, dict(action="history", sid="a", before=before))
        api.assert_not_called()
        for before in (None, "msg:0"):
            with self.assertRaises(ValueError):
                mobile(api, dict(action="history", sid="a", before=before))
        self.assertEqual(api.call_count, 2)

    def test_goal(self):
        api = Mock()
        for action in ("goal-pause", "goal-resume"):
            mobile(api, dict(action=action, sid="a", name="other"))
            api.assert_called_with(action, sid="a")
