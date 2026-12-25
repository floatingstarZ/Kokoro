"""Local costs only. Each hook sample starts a fresh isolated Python interpreter."""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import median

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from mem import Memory


def report(name, samples):
    print(
        f"{name} n={len(samples)} p50={median(samples):.2f}ms p95={sorted(samples)[94]:.2f}ms"
    )


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sid = "a" * 32
        with Memory(root / "lab", sid, "书稿") as memory:
            memory.input("start", "橙标书稿，默认先查插图。")
            memory.call(
                "remember",
                {"visibility": "shared", "text": "橙标先查插图。", "topic": "橙标"},
            )
            memory.input("edit", "只这本《潮汐》先查页码，别改默认。")
            folder = root / "lab/private/书稿" / sid
        # Use the same layout as the isolated native host.
        target = root / "memory" / sid
        target.parent.mkdir()
        folder.rename(target)
        with Memory(root / "lab", sid, "书稿", graph=target) as memory:
            query = "《潮汐》和《山风》都是橙标，各先查什么？"
            times, lookups = [], []
            for i in range(105):
                # Alternate distinct neutral messages to measure startup without filling the ranking with copies.
                data = json.dumps(
                    {"prompt": f"橙标书稿 第{i}次核对", "turn_id": f"question-{i}"}
                )
                start = time.monotonic()
                out = subprocess.check_output(
                    [
                        sys.executable,
                        "-S",
                        "-I",
                        "-B",
                        str(LAB / "native.py"),
                        str(target),
                        "hook",
                    ],
                    input=data,
                    text=True,
                )
                mid = time.monotonic()
                value = memory.call("recall", {"query": query})
                end = time.monotonic()
                if "S1" not in out or "页码" not in value or "插图" not in value:
                    raise RuntimeError("missing evidence")
                if i >= 5:
                    times.append((mid - start) * 1000)
                    lookups.append((end - mid) * 1000)
            report("hook", times)
            report("warm lookup", lookups)


if __name__ == "__main__":
    main()
