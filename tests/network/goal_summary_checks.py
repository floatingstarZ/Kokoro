"""Goal summaries must be safe to show before opening the selected log."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kokoro.core.space import Space


class GoalSummary(unittest.TestCase):
    def setUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, KOKORO_SPACES=str(work / "spaces"), KOKORO_NATIVE_HOME=str(work)))
        self.space = Space(work)
        self.addCleanup(self.space.close)
        self.space.sessions.create("工作台")
        self.sid = self.space.sessions.create("云帆")["sid"]
        self.old = dict(id="archived", title="底图", evidence="原图已核对")
        self.other = dict(id="older", title="栈桥", evidence="图例一致")

    def check_summary(self, items, done, incomplete, *, count=2, paused=False):
        goal = dict(count=count, accepted=items, objective="海图", paused=paused)
        raw = json.dumps(goal, ensure_ascii=False)
        self.space.db.execute("UPDATE agents SET goal=? WHERE sid=?", (raw, self.sid))
        changes = self.space.db.total_changes
        for name in (None, "工作台", "云帆"):
            data = self.space.snapshot(name)
            summary = next(a["goal"] for a in data["agents"] if a["sid"] == self.sid)
            self.assertEqual(summary, dict(count=count, done=done, paused=paused, incomplete=incomplete))
            self.assertEqual(data["goal"], goal if name == "云帆" else None)
        self.assertEqual(self.space.db.total_changes, changes)
        self.assertEqual(self.space.agent("云帆")["goal"], raw)

    def test_history_without_recent_messages(self):
        self.check_summary([], 0, False)
        self.check_summary([self.old], 1, False, paused=True)
        self.check_summary([self.old, dict(self.other, evidence="🌉" * 500)], 2, False)

    def test_partial_below_target(self):
        for invalid in ({}, None, dict(self.other, evidence="  "), dict(self.other, title=[]),
                        dict(self.other, id=""), dict(self.other, evidence="🌉" * 501)):
            with self.subTest(invalid=invalid):
                self.check_summary([self.old, invalid], 1, True, count=5)

    def test_invalid_and_duplicate_rows(self):
        for rows in ([{}, {}], [self.old, self.old], [self.old, dict(self.other, title=self.old["title"])],
                     [self.old, dict(self.other, id=self.old["id"])], [self.old, self.other, {}], {}, None):
            with self.subTest(rows=rows):
                self.check_summary(rows, 0, True)
        self.check_summary([self.old, self.other], 2, False)
