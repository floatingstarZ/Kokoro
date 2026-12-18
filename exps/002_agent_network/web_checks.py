"""Keep the original portable-session acceptance command working."""

from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    tests = root / "tests/network"
    sys.path[:0] = [str(tests), str(root / "src")]
    runpy.run_path(str(tests / "web_checks.py"), run_name="__main__")
