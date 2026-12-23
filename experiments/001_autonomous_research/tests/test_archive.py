"""Offline regression tests. No API login, copied user messages or VM."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB / "scripts"))
from prepare import reference
from preserve import preserve


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.src = self.tmp / "input.json"
        self.out = self.tmp / "reference.json"

    def test_preserve(self):
        root = self.tmp / "lab"
        keep = ["desk/archive/nested/design.html", "workspace/shared/replay.tcl", "lab"]
        omit = ["private/note.md", "desk/replay-001/code/run.py", "desk/key.json", "desk/session.jsonl"]
        for name in keep + omit:
            file = root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(name)
        (root / "desk/link.md").symlink_to(root / "private/note.md")
        target = self.tmp / "archive"
        preserve(root, target)
        self.assertEqual(set(json.loads((target / "SHA256.json").read_text())), set(keep))
        for name in keep:
            self.assertEqual((target / name).read_text(), name)
        with self.assertRaises(FileExistsError):
            preserve(root, target)

    def test_reference(self):
        rows = [
            {"from": "human", "value": "保留换行\n和空格  "},
            {"from": "human", "value": "内容" * 4000},
            {"from": "gpt", "value": "answer" * 2000},
        ]
        data = [{"id": "demo", "conversations": rows}]
        self.src.write_text(json.dumps(data))
        self.assertEqual(reference(self.src, self.out), [[1, 3], [4, 5]])
        result = json.loads(self.out.read_text())[0]["conversations"]
        self.assertEqual([m["from"] for m in result], ["user", "user", "agent"])
        self.assertEqual([m["value"] for m in result], [m["value"] for m in rows])
        self.assertEqual(data, json.loads(self.src.read_text()))

    def test_bad_input(self):
        for rows in ([], [{"from": "system", "value": "x"}], [{"from": "user", "value": "x" * 30501}]):
            self.src.write_text(json.dumps({"conversations": rows}))
            with self.assertRaises(ValueError):
                reference(self.src, self.out)
            self.assertFalse(self.out.exists())

    def test_clean_room(self):
        root = self.tmp / "run"
        cmd = [sys.executable, "-B", LAB / "scripts/prepare.py", root, "--engine-only"]
        subprocess.run(cmd, check=True)
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        self.assertFalse((root / "private/native/auth.json").exists())
        self.assertFalse((root / "engine/shared/skills/kokoro-preferences").exists())

        def lab(action):
            return subprocess.check_output([root / "lab", action], cwd=root, text=True, timeout=45).strip()

        self.assertNotEqual(subprocess.run([root / "lab", "launch"], capture_output=True).returncode, 0)
        lab("tests")
        lab("web")
        try:
            lab("report")
            url = lab("board")
            self.assertTrue(url.startswith("http://127.0.0.1:"))
            with build_opener(ProxyHandler({})).open(url, timeout=5) as conn:
                page = conn.read().decode()
            self.assertIn("fork-worker Servant", page)
            self.assertIn("Steward", page)
            self.assertIn("unit tests", page)
            self.assertIn("'paused': True", lab("pause"))
            self.assertIn("'paused': False", lab("resume"))
            with closing(sqlite3.connect(root / "room/.kokoro/state/space.sqlite")) as db:
                self.assertEqual(db.execute("select count(*) from agents").fetchone()[0], 0)
                self.assertEqual(db.execute("select count(*) from messages").fetchone()[0], 0)
        finally:
            lab("stop")


if __name__ == "__main__":
    unittest.main()
