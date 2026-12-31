"""Evidence at CodexLLM's public request/reply boundary. Never capture headers or reasoning."""
import asyncio
import contextvars
import json
import re
import threading
import time
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from hs900_common import D, digest, save, stamp, filehash
from hs900_weekly import guard as weekly_guard, limited

SCOPE = contextvars.ContextVar("hs900_scope", default="initialize")
WIRE = contextvars.ContextVar("hs900_wire", default=None)
CAP = 11
SLOTS = 5


def safe(message):
    text = re.sub(r"(?i)(bearer\s+|sk-|eyJ[\w-]+\.)[A-Za-z0-9._~+/=-]+", "[redacted]", str(message))
    return re.sub(r'(?i)(access_token|refresh_token|account_id|api_key|authorization|id_token)["\s:=]+[^",\s]+',
                  r'\1 [redacted]', text)[:1500]


def error(exc):
    return {"error":type(exc).__name__,"message":safe(exc),
            "status":getattr(exc,"status_code",None)}


class Wire:
    def __init__(self, cap):
        assert 1 <= cap <= CAP
        self.gate = asyncio.Semaphore(cap)
        self.active = self.peak = self.streak = 0
        self.counts = Counter()
        self.halt = None

    def install(self):
        import onnxruntime as ort
        from hindsight_api.engine.providers.codex_llm import CodexLLM

        guard = threading.Lock()
        run = ort.InferenceSession.run
        request = CodexLLM._stream_request
        lines = CodexLLM._iter_sse_lines
        parse = CodexLLM._parse_sse_stream

        def bounded(model,*args,**kwargs):
            with guard:
                options = model.get_session_options()
                assert 1 <= options.intra_op_num_threads <= SLOTS
                return run(model,*args,**kwargs)

        @asynccontextmanager
        async def trace(client,url,payload,headers):
            async with self.gate:
                if self.halt:
                    raise RuntimeError("Hindsight experiment circuit open: " + self.halt)
                try:
                    await asyncio.to_thread(weekly_guard.take, "retain")
                except Exception:
                    self.halt = "Weekly or operator pause"
                    raise
                if self.halt:
                    raise RuntimeError("Hindsight experiment circuit open: " + self.halt)
                assert payload["model"] == "gpt-6-luna" and payload["reasoning"]["effort"] == "low"
                assert set(payload) <= {"model","instructions","input","reasoning","store","stream","text","prompt_cache_key"}
                path = D / "raw" / SCOPE.get() / uuid.uuid4().hex
                path.mkdir(parents=True)
                # aiohttp's default JsonPayload serializer is json.dumps.
                (path/"request.json").write_bytes(json.dumps(payload).encode())
                self.active += 1
                self.peak = max(self.peak,self.active)
                start = time.time()
                info = dict(scope=SCOPE.get(),start=start,concurrent=self.active,
                            request=filehash(path/"request.json"),body=digest(payload))
                save(path/"start.json",info)
                token = WIRE.set((path,info))
                try:
                    async with request(client,url,payload,headers) as response:
                        info["http"] = response.status
                        yield response
                    if not (path/"response.txt").is_file():
                        raise RuntimeError("No public response captured")
                    self.streak = 0
                    self.counts["completed"] += 1
                except BaseException as exc:
                    info.update(error(exc))
                    self.counts["failed"] += 1
                    self.streak += 1
                    detail = safe(getattr(exc,"body",""))
                    if detail:
                        info["error_body"] = detail
                    if (limited(detail+" "+str(exc)) or info.get("http")==429 or
                            "refresh token expired" in (detail+" "+str(exc)).lower()):
                        self.halt = "provider quota or authorization"
                        weekly_guard.notice()
                    if self.streak >= 12:
                        self.halt = "12 consecutive transport failures"
                    raise
                finally:
                    WIRE.reset(token)
                    self.active -= 1
                    info.update(end=time.time(),elapsed=time.time()-start,peak=self.peak)
                    save(path/"receipt.json",info)

        async def capture_lines(client,response):
            path, info = WIRE.get()
            with (path/"visible.sse").open("xb") as f:
                async for line in lines(client,response):
                    if line.startswith("data:"):
                        try:
                            event = json.loads(line[5:])
                        except (ValueError,TypeError):
                            event = {}
                        if isinstance(event,dict):
                            kind = event.get("type","")
                            if kind in ("response.output_text.delta","response.text.delta",
                                        "response.output_text.done","response.refusal.done"):
                                f.write(line.encode()+b"\n")
                            if kind in ("response.completed","response.incomplete","response.failed"):
                                data = event.get("response") or {}
                                info.update(completion=kind,model=data.get("model"),usage=data.get("usage"))
                                for key in ("input_tokens","output_tokens"):
                                    self.counts[key] += (info.get("usage") or {}).get(key,0) or 0
                                self.counts["cached_tokens"] += ((info.get("usage") or {}).get("input_tokens_details") or {}).get("cached_tokens",0) or 0
                    yield line

        async def capture_reply(client,response):
            value = await parse(client,response)
            path,info = WIRE.get()
            (path/"response.txt").write_bytes(value.text.encode())
            info.update(incomplete=value.incomplete,response=filehash(path/"response.txt"))
            return value

        ort.InferenceSession.run = bounded
        CodexLLM._stream_request = trace
        CodexLLM._iter_sse_lines = capture_lines
        CodexLLM._parse_sse_stream = capture_reply
