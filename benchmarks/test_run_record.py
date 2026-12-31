"""Offline fixture. All records and intentional corruption stay in a temporary project."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FIXTURE = """
import json, os, sys
from pathlib import Path
from settings import FACTOR
cfg=json.loads(os.environ['RUN_CONFIG'])
print('seed',cfg['seed'])
if 'fail' in sys.argv:
    raise SystemExit(4)
if 'missing' in sys.argv:
    raise SystemExit(0)
if 'offline' in sys.argv:
    import socket
    socket.socket()
if 'timeout' in sys.argv:
    import time
    time.sleep(10)
if 'escaped' in sys.argv:
    Path('../tamper').write_text('bad')
Path('result.json').write_text(json.dumps(int(Path('input.txt').read_text())*FACTOR))
"""


class TestRunRecord(unittest.TestCase):
    def test_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            folder = base / "benchmarks"
            folder.mkdir()
            shutil.copyfile(
                Path(__file__).with_name("run_record.py"), folder / "run_record.py"
            )
            cfg = {
                "dataset": "toy-v1",
                "model": "none",
                "budget": {"k": 5},
                "seed": 3,
                "inputs": ["input.txt"],
                "dependencies": ["settings.py"],
                "outputs": ["result.json"],
            }
            (base / "cfg.json").write_text(json.dumps(cfg))
            (base / "job.py").write_text(FIXTURE)
            (base / "input.txt").write_text("21")
            (base / "settings.py").write_text("FACTOR=2")

            def run(arg="", repeat=False, success=True, timeout=10):
                cmd = [
                    sys.executable,
                    "-B",
                    "benchmarks/run_record.py",
                    "--config",
                    "cfg.json",
                    "--timeout",
                    str(timeout),
                ]
                if repeat:
                    cmd.append("--repeat")
                cmd.append("job.py")
                if arg:
                    cmd.append(arg)
                r = subprocess.run(
                    cmd, cwd=base, capture_output=True, text=True, check=False
                )
                self.assertEqual(r.returncode, 0 if success else 1, r.stderr)
                state, p = r.stdout.strip().split(" ", 1)
                print(arg or "default", state, Path(p).parent.name[:10])
                return state, Path(p)

            with ThreadPoolExecutor(2) as pool:
                a, b = list(pool.map(run, ["", ""]))
            self.assertEqual({a[0], b[0]}, {"passed", "reused"})
            self.assertEqual(a[1], b[1])
            old = a[1] / "results/result.json"
            self.assertEqual(old.read_text(), "42")
            old.write_text("corrupt")
            state, new = run()
            self.assertEqual(state, "passed")
            self.assertNotEqual(a[1], new)
            self.assertEqual(old.read_text(), "corrupt")
            self.assertEqual(run(), ("reused", new))
            state, fresh = run(repeat=True)
            self.assertEqual(state, "passed")
            self.assertNotEqual(fresh, new)
            self.assertEqual(new.parent, fresh.parent)
            failed = run("fail", success=False)
            self.assertNotEqual(failed, run("fail", success=False))
            for name in ["missing", "escaped", "offline"]:
                self.assertEqual(run(name, success=False)[0], "failed")
            _, timed = run("timeout", success=False, timeout=1)
            self.assertEqual(
                json.loads((timed / "status.json").read_text())["error"], "timeout"
            )
            self.assertNotEqual(run("other")[1].parent, new.parent)
            cfg["seed"] = 4
            (base / "cfg.json").write_text(json.dumps(cfg))
            _, changed = run()
            self.assertNotEqual(changed.parent, new.parent)
            (base / "settings.py").write_text("FACTOR=3")
            _, dep = run()
            self.assertNotEqual(dep.parent, changed.parent)
            (base / "input.txt").write_text("8")
            _, data = run()
            self.assertNotEqual(dep.parent, data.parent)
            self.assertEqual((data / "results/result.json").read_text(), "24")


if __name__ == "__main__":
    unittest.main()
