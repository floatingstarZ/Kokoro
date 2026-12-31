"""Single local MemoryEngine. SQLite stays the authoritative, recoverable input log."""

import asyncio
import fcntl
import json
import os
import re
import select
import signal
import threading
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from runtime import HOME, ROOT, runtime

sys.path.insert(0, str(ROOT / "src"))
from kokoro.memory import hindsight as bridge, library, workspace
from kokoro.core.long_memory import private_input

OWNERS = ROOT / ".kokoro/state/memory"


def cursor(folder):
    initial = bridge.binding(folder)
    if initial is None:
        raise ValueError("disabled")
    state = HOME / (folder.name + ".cursor")
    return max(initial, int(state.read_text()) if state.exists() else 0)


def advance(folder, key):
    temp = HOME / (folder.name + ".pending")
    temp.write_text(str(key))
    temp.replace(HOME / (folder.name + ".cursor"))


def next_record(folder):
    with closing(workspace.connect(folder, readonly=True)) as db:
        row = db.execute(
            "SELECT id, kind, source, body, at, ref FROM node WHERE id>? ORDER BY id LIMIT 1",
            (cursor(folder),),
        ).fetchone()
        if not row:
            return None
        i, kind, source, text, at, ref = row
        roles = {"当前输入": "用户", "原生补录": "用户", "本体终答": "助手答复", "本体记录": "助手笔记"}
        allowed = (
            source in roles
            and kind in ("E", "B", "I")
            and private_input(text)
            and library.active_ids(db, library.profile(folder), [i])
        )
        if source == "本体终答":
            parent = db.execute("SELECT source,body FROM node WHERE id=?", (ref,)).fetchone()
            allowed = (
                allowed and parent and parent[0] in ("当前输入", "原生补录") and private_input(parent[1])
            )
        if not allowed:
            return i, None
        return i, dict(
            content=roles[source] + "：" + text,
            document_id=f"node-{i}",
            event_date=datetime.fromisoformat(at).replace(tzinfo=timezone.utc),
        )


def add_origins(folder, items):
    """A fact extracted from an assistant example must not look like a user statement."""
    ids = {x["source"] for x in items if "source" in x}
    origins = {}
    if ids:
        try:
            with closing(workspace.connect(folder, readonly=True)) as db:
                marks = ",".join("?" for _ in ids)
                origins = dict(db.execute(f"SELECT id, source FROM node WHERE id IN ({marks})", tuple(ids)))
        except sqlite3.Error:
            pass  # A busy ledger should not turn a successful recall into an outage.
    for item in items:
        item["origin"] = origins.get(item.get("source"), "归纳" if item["kind"] == "observation" else "未知")


class Service:
    def __init__(self, engine, llm):
        self.engine, self.llm = engine, llm
        self.quality = os.environ.get("HINDSIGHT_API_RERANKER_PROVIDER") == "onnx"
        self.active = {}
        self.errors = {}
        self.dirty = set()

    def schedule(self, folder):
        self.dirty.add(folder)
        if folder not in self.active:
            self.active[folder] = asyncio.create_task(self.drain(folder))

    async def drain(self, folder):
        from hindsight_api.models import RequestContext

        bank = "main-" + folder.name
        try:
            while folder in self.dirty:
                self.dirty.discard(folder)
                while (row := next_record(folder)) is not None:
                    key, doc = row
                    if doc:
                        await self.engine.retain_batch_async(bank, [doc], request_context=RequestContext())
                        (HOME / (folder.name + ".written")).touch()
                    advance(folder, key)
                # The worker owns the background queue, so call Hindsight's own
                # consolidator once here, never a second automatic consolidation.
                if (HOME / (folder.name + ".written")).exists():
                    await self.engine.run_consolidation(bank, request_context=RequestContext())
                self.errors.pop(folder, None)
        except Exception as exc:
            self.errors[folder] = type(exc).__name__
        finally:
            self.active.pop(folder, None)

    async def handle(self, data):
        from hindsight_api.engine.response_models import Budget
        from hindsight_api.models import RequestContext

        sid = data["sid"]
        if not re.fullmatch("[0-9a-f]{32}", sid):
            raise ValueError("owner")
        folder = OWNERS / sid
        if bridge.binding(folder) is None or not (folder / "graph.db").is_file():
            raise ValueError("binding")
        bank, op = "main-" + sid, data["op"]
        if op == "sync":
            self.schedule(folder)
            return {"queued": True}
        if self.llm is not None and self.llm.poll() is not None:
            raise RuntimeError("local model stopped")
        ctx = RequestContext()
        if op == "status":
            result = dict(writing=folder in self.active, error=self.errors.get(folder), cursor=cursor(folder))
            result["retrieval"] = "mid-bge16-4096" if self.quality else "low-rrf-1536"
            result["embedding"] = "bge-m3" if self.engine.embeddings.dimension == 1024 else "MiniLM-L6-v2"
            result["dimensions"] = self.engine.embeddings.dimension
            result["memory_llm"] = os.environ["HINDSIGHT_API_LLM_MODEL"]
            result["memory_provider"] = os.environ["HINDSIGHT_API_LLM_PROVIDER"]
            if (HOME / (folder.name + ".written")).exists():
                stats = await self.engine.get_bank_stats(bank, request_context=ctx, force_refresh=True)
                result.update(
                    counts=stats["node_counts"],
                    documents=stats["total_documents"],
                    pending=stats["pending_consolidation"],
                    failed=stats["failed_consolidation"],
                )
            return result
        query = data["query"]
        if not isinstance(query, str) or not 0 < len(query) <= 1800:
            raise ValueError("query")
        if op == "reflect":
            reply = await self.engine.reflect_async(
                bank, query, budget=Budget.LOW, max_tokens=800, request_context=ctx
            )
            return {"text": reply.text}
        if op != "recall":
            raise ValueError("operation")
        reply = await self.engine.recall_async(
            bank, query, budget=Budget.MID if self.quality else Budget.LOW,
            max_tokens=4096 if self.quality else 1536, prefer_observations=None, request_context=ctx
        )
        items = []
        for fact in reply.results:
            item = dict(text=fact.text, kind=fact.fact_type, at=fact.mentioned_at, id=str(fact.id))
            source = re.fullmatch(r"node-(\d+)", fact.document_id or "")
            if source:
                item["source"] = int(source[1])
            items.append(item)
        add_origins(folder, items)
        return {"items": items}

    async def client(self, reader, writer):
        try:
            try:
                msg = await asyncio.wait_for(reader.readline(), 3)
                response = await self.handle(json.loads(msg))
            except Exception:
                response = None
            writer.write(json.dumps(response, ensure_ascii=False).encode() + b"\n")
            await writer.drain()
        except OSError:
            pass
        finally:
            writer.close()


def watch_finals(service, folder):
    """Catch final answers from already-running Web versions without restarting their workers."""
    if not hasattr(select, "kqueue"):
        return
    loop = asyncio.get_running_loop()

    def check():
        try:
            with closing(workspace.connect(folder, readonly=True)) as db:
                newest = db.execute("SELECT id,source FROM node ORDER BY id DESC LIMIT 1").fetchone()
                if newest and newest[1] == "本体终答" and newest[0] > cursor(folder):
                    service.schedule(folder)
        except (OSError, ValueError, sqlite3.Error):
            pass  # Normal notify or subsequent sync will also see the durable rows.

    def listen():
        with (folder / "graph.db").open("rb") as graph, closing(select.kqueue()) as queue:
            event = select.kevent(
                graph.fileno(),
                filter=select.KQ_FILTER_VNODE,
                flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME,
            )
            queue.control([event], 0, 0)
            while True:
                changes = queue.control(None, 1, None)
                if not changes or changes[0].fflags & (select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME):
                    return
                loop.call_soon_threadsafe(check)

    threading.Thread(target=listen, name="memory-final", daemon=True).start()


async def main(llm):
    from hindsight_api.engine.memory_engine import MemoryEngine

    engine = MemoryEngine()
    await engine.initialize()
    service = Service(engine, llm)
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stopped.set)
    bridge.SOCKET.unlink(missing_ok=True)
    try:
        async with await asyncio.start_unix_server(service.client, path=str(bridge.SOCKET)):
            for folder in OWNERS.iterdir():
                if bridge.binding(folder) is not None and (folder / "graph.db").is_file():
                    watch_finals(service, folder)
                    service.schedule(folder)
            await stopped.wait()
    finally:
        bridge.SOCKET.unlink(missing_ok=True)
        for task in list(service.active.values()):
            task.cancel()
        await asyncio.gather(*service.active.values(), return_exceptions=True)
        await engine.close()


if __name__ == "__main__":
    os.umask(0o077)
    with (HOME / "service.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit(0)
        (HOME / "service.pid").write_text(str(os.getpid()))
        try:
            with runtime() as llm:
                asyncio.run(main(llm))
        finally:
            (HOME / "service.pid").unlink(missing_ok=True)
