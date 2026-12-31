"""Run the installed Hindsight Sessions watcher in an embedded background worker."""

import asyncio
import fcntl
import json
import os
import signal
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from runtime import HOME, ROOT, engine_config, isolate, memory_llm

sys.path.insert(0, str(ROOT / "src"))
from kokoro.core.long_memory import private_input
from kokoro.memory import hindsight, thoughts, workspace


async def append(engine, bank, session, messages):
    from hindsight_api.engine.sessions.models import (
        SessionAppendRequest,
        SessionOptions,
    )
    from hindsight_api.models import RequestContext

    ctx = RequestContext()
    api = engine.sessions
    # The existing node writer owns Retain. Never extract a second copy from the live log.
    await api.append(
        bank,
        session,
        SessionAppendRequest(
            session=SessionOptions(thoughts=True, document=False, index_tool_output=False), messages=messages
        ),
        request_context=ctx,
    )
    result = await api.append(bank, session, SessionAppendRequest(), request_context=ctx)
    detail = await api.get(bank, session, request_context=ctx)
    return [n.model_dump(mode="json") for n in result.thoughts], detail.outcomes


async def ack(engine, bank, session, seq):
    from hindsight_api.engine.sessions.models import SessionAppendRequest
    from hindsight_api.models import RequestContext

    await engine.sessions.append(
        bank, session, SessionAppendRequest(acked_thought=seq), request_context=RequestContext()
    )


async def open_engine():
    from hindsight_api.engine.memory_engine import MemoryEngine
    from hindsight_api.engine.task_backend import SyncTaskBackend

    # Run session_sync in this worker, never in Codex or the foreground memory daemon.
    engine = MemoryEngine(task_backend=SyncTaskBackend())
    await engine.initialize()
    return engine


async def process(engine, folder, event):
    if not thoughts.enabled(folder):
        return
    with closing(workspace.connect(folder, timeout=2)) as db:
        job = thoughts.job(db, event)
        if not job:
            return
        text, messages, session = job
        if not private_input(text):
            return
        bank = "main-" + folder.name
        notes, outcomes = await append(engine, bank, session, messages)
        thoughts.finish(db, event, notes, outcomes, len(messages))
        if notes:
            # Ack only after the local inbox has committed. Duplicate seqs are harmless.
            await ack(engine, bank, session, notes[-1]["seq"])


async def serve(model):
    queue = asyncio.Queue()
    pending = set()
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stopped.set)

    def enqueue(folder, event):
        key = folder, event
        if key not in pending and thoughts.enabled(folder):
            pending.add(key)
            queue.put_nowait(key)

    async def client(reader, writer):
        try:
            data = json.loads(await asyncio.wait_for(reader.readline(), 1))
            if data == "model":
                writer.write((model + "\n").encode())
            elif data == "ping":
                writer.write(b"ready\n" if ready else b"starting\n")
            else:
                sid, event = data
                if isinstance(sid, str) and type(event) is int:
                    enqueue(hindsight.SPACE / "state/memory" / sid, event)
                    writer.write(b"ok\n")
            await writer.drain()
        except (ValueError, OSError, TypeError, TimeoutError):
            pass
        finally:
            writer.close()

    async def consume():
        while True:
            folder, event = await queue.get()
            pending.discard((folder, event))
            try:
                await process(engine, folder, event)
            except Exception as exc:
                try:
                    with closing(workspace.connect(folder, timeout=2)) as db:
                        thoughts.failure(db, event, type(exc).__name__)
                except Exception:
                    pass

    path = HOME / "thoughts.sock"
    path.unlink(missing_ok=True)
    ready = False
    async with await asyncio.start_unix_server(client, path=str(path), limit=512):
        engine = await open_engine()
        ready = True
        worker = asyncio.create_task(consume())
        try:
            for folder in (hindsight.SPACE / "state/memory").iterdir():
                if thoughts.enabled(folder):
                    with closing(workspace.connect(folder, readonly=True)) as db:
                        enqueue(folder, int(workspace.meta(db, "current", "0")))
            await stopped.wait()
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            await engine.close()


def main():
    os.umask(0o077)
    with (HOME / "thoughts.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        pid = HOME / "thoughts.pid"
        pid.write_text(str(os.getpid()))
        try:
            # Private live prompts, tool activity and retrieved sources must stay on-device.
            # This process has no cloud credentials. It never owns or stops the shared database.
            isolate("qwen", HOME / "home")
            os.chdir(HOME)
            model = thoughts.local_model()
            with memory_llm(None, local_model=model, isolated=model != thoughts.LEGACY_MODEL) as (_, cfg):
                os.environ.update(engine_config(HOME / "sock", (HOME / "data-m3").exists(), cfg))
                asyncio.run(serve(model))
        finally:
            (HOME / "thoughts.sock").unlink(missing_ok=True)
            pid.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
