"""Test the compatibility notification using an isolated owner database on macOS."""
import asyncio
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import service
from kokoro.core.long_memory import initialize, add


async def check():
    with tempfile.TemporaryDirectory() as root, patch.object(service, "cursor", return_value=0):
        folder = Path(root) / ("c" * 32)
        initialize(folder, [])
        event = asyncio.Event()
        service.watch_finals(SimpleNamespace(schedule=lambda path: event.set()), folder)
        await asyncio.sleep(.2)
        with closing(sqlite3.connect(folder/"graph.db")) as db:
            with db:
                key = add(db, "test", "E", "周会", "当前输入")
            await asyncio.sleep(.15)
            assert not event.is_set()
            with db:
                add(db, "test:a", "E", "青玉厅", "本体终答", key)
            await asyncio.wait_for(event.wait(), 2)
        print("Final-only graph change notification passed")


if __name__ == "__main__":
    asyncio.run(check())
