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
        self.assertEqual(set(result), {"agents", "messages", "goal"})
        self.assertEqual(result["agents"], [dict(name="A", sid="a", closed_at=None)])
        self.assertEqual(len(result["messages"]), 30)
        self.assertEqual(result["messages"][0], dict(id="30", body="test"))
        api.return_value["messages"] = None
        self.assertIsNone(mobile(api, request)["messages"])
        api.return_value = {"unchanged": True, "system": {}}
        self.assertEqual(mobile(api, request), {"unchanged": True})

    def test_goal(self):
        api = Mock()
        for action in ("goal-pause", "goal-resume"):
            mobile(api, dict(action=action, sid="a", name="other"))
            api.assert_called_with(action, sid="a")
