"""Exercise the actual Sessions API and its embedded session_sync on a disposable synthetic bank."""

import argparse
import json
import os
import time
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import check_luna
import live

from kokoro.codex import memory_io
from kokoro.core.long_memory import initialize
from kokoro.memory import hindsight as hs
from kokoro.memory import thoughts, workspace


async def check():
    from hindsight_api.models import RequestContext

    engine = await live.open_engine()
    sid = "d" * 32
    bank = "main-" + sid
    try:
        await engine.retain_batch_async(
            bank,
            [
                dict(
                    document_id="node-1",
                    content=(
                        "On Monday the city council decided that the Atlas launch ceremony is in Maple Hall, "
                        "room 47. The city council specifically ruled out River Hall because of flooding."
                    ),
                )
            ],
            request_context=RequestContext(),
        )
        await engine.run_consolidation(bank, request_context=RequestContext())
        msg = [
            dict(
                id="input",
                role="user",
                content=(
                    "I am writing the invitations for the Atlas launch ceremony. "
                    "Which exact venue and room did the city council decide on?"
                ),
            )
        ]
        with tempfile.TemporaryDirectory() as root:
            space = Path(root).resolve()
            home = space / "hindsight"
            home.mkdir()
            (space / "id").write_text("synthetic")
            (home / "enabled.json").write_text(json.dumps(dict(space="synthetic", start={sid: 0})))
            (home / "thoughts.json").write_text(json.dumps(dict(space="synthetic", autoInject="thoughts")))
            model = os.getenv("HINDSIGHT_API_LLM_MODEL")
            if model in thoughts.MODELS:
                (home / "thoughts-model.json").write_text(json.dumps(dict(space="synthetic", model=model)))
            folder = space / "state/memory" / sid
            initialize(folder, [])
            with (
                patch.object(hs, "SPACE", space),
                patch.object(hs, "HOME", home),
                patch.object(hs, "notify"),
                patch.object(thoughts, "enqueue", return_value=True),
                closing(workspace.connect(folder)) as db,
            ):
                data = dict(session_id="thread", turn_id="turn", prompt=msg[0]["content"])
                assert memory_io.hook(db, data, home, folder) is None
                then = time.monotonic()
                await live.process(engine, folder, 1)
                print("Observation seconds", round(time.monotonic() - then, 2), flush=True)
                packet = json.loads(workspace.meta(db, "last"))["hindsight"]
                session = packet["session"]
                outcomes = packet["outcomes"]
                print("Session outcomes", outcomes, "notes", len(packet["items"]), flush=True)
                hook = dict(session_id="thread", turn_id="turn", tool_name="test", tool_use_id="demo")
                result = thoughts.collect(db, 1, hook)["hookSpecificOutput"]
                assert result["hookEventName"] == "PostToolUse"
                assert "Maple" in result["additionalContext"] and "47" in result["additionalContext"]
                assert not thoughts.collect(db, 1, hook)
                await live.process(engine, folder, 1)
                assert next(thoughts.rows(db))["offered"] == 1
                print("PostToolUse delivery and tool append verified", flush=True)
        again, outcomes2 = await live.append(engine, bank, session, msg)
        assert not again and outcomes == outcomes2
        quiet, skip = await live.append(engine, bank, "skip", [dict(id="user", role="user", content="ok")])
        print("Short request", skip, flush=True)
        assert not quiet and skip == {"skipped: request names no work": 1}
        print("Verified positive, negative, receipt and replay", flush=True)
        if os.getenv("HINDSIGHT_API_LLM_MODEL") in thoughts.MODELS:
            for key, text in (
                ("zh", "我正准备给市议会写信，涉及 Atlas 启动仪式。请核对会场，告诉我楼厅和房间号，我还没找到最后的决定。"),
                ("other", "今天要整理图书馆的记录，涉及书名、出版年份和页数。请帮我确认，我借的第一本小说叫什么名字？"),
            ):
                then = time.monotonic()
                notes, counts = await live.append(engine, bank, key, [dict(id="one", role="user", content=text)])
                print("Additional probe", key, counts, round(time.monotonic()-then, 2),
                      [n["text"] for n in notes], flush=True)
    finally:
        await engine.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--luna", action="store_true")
    variants.add_argument("--local", choices=thoughts.MODELS)
    args = parser.parse_args()
    check_luna.main(check, "luna" if args.luna else "qwen", args.local)
