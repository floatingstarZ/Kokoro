from datetime import datetime
from pathlib import Path
import unittest

from kokoro.gate import ProactiveGate
from kokoro.models import ActionMode, Event, InterventionContext, NeedHypothesis, Permission
from kokoro.replay import replay


class ProactiveGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = ProactiveGate()
        self.event = Event("event", datetime.fromisoformat("2026-09-02T09:00:00+08:00"), "terminal", "failure", "failed")

    def test_auto_action_requires_reversible_permission(self) -> None:
        hypothesis = NeedHypothesis("fix", ("event",), 0.97, 1.0, 0.1, urgency=0.8)
        allowed = InterventionContext(0.02, 0.0, 0.0, Permission.AUTO_REVERSIBLE, True, 2000)
        blocked = InterventionContext(0.02, 0.0, 0.0, Permission.ASK_BEFORE_RUN, True, 2000)
        self.assertEqual(self.gate.decide(self.event, hypothesis, allowed).mode, ActionMode.ACT)
        self.assertEqual(self.gate.decide(self.event, hypothesis, blocked).mode, ActionMode.PROPOSE)

    def test_do_not_disturb_defaults_to_silence(self) -> None:
        hypothesis = NeedHypothesis("review", ("event",), 0.8, 0.8, 0.2, urgency=0.3)
        context = InterventionContext(0.0, 0.0, 0.0, Permission.ASK_BEFORE_RUN, True, 2000, True)
        decision = self.gate.decide(self.event, hypothesis, context)
        self.assertEqual(decision.mode, ActionMode.SILENT)
        self.assertEqual(decision.reason, "do-not-disturb")

    def test_example_replay_is_deterministic(self) -> None:
        path = Path(__file__).parents[1] / "examples/replay.jsonl"
        rows, metrics = replay(path, self.gate)
        self.assertEqual(len(rows), 6)
        self.assertEqual(metrics.exact_accuracy, 1.0)
        self.assertEqual(metrics.false_alarms, 0)


if __name__ == "__main__":
    unittest.main()
