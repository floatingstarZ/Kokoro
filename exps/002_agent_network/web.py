"""Compatibility entry for the original Web command."""

import os
from pathlib import Path
import sys

if __name__ == "__main__":
    entry = Path(__file__).resolve().parents[2] / "src/kokoro_web.py"
    os.execv(sys.executable, [sys.executable, "-B", str(entry), *sys.argv[1:]])
