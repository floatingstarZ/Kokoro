"""One public LongMemEval-S bank. Independent of the app, private banks and leaderboard scoring."""

import asyncio
import os
import json
import sys
import subprocess
import time
import fcntl
from pathlib import Path
from datetime import datetime
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/hindsight"))
sys.path.insert(0, str(ROOT / "benchmarks"))
from runtime import HOME, quality_config  # noqa: E402
from m3 import embedding_config, verify  # noqa: E402

LAB = ROOT / ".kokoro/benchmarks/hs-case"
QID = "4dfccbf8"
BANK = "longmem-one"


def save(name, obj):
    p = LAB / name
    b = json.dumps(obj, ensure_ascii=False, default=str).encode()
    if p.exists():
        if p.read_bytes() != b:
            raise ValueError("immutable " + name)
        return
    p.with_suffix(".tmp").write_bytes(b)
    p.with_suffix(".tmp").replace(p)


def read(name):
    return json.loads((LAB / name).read_bytes())


def public():
    from codex_amb import blob

    docs, dref = blob("data/longmemeval/s/documents.json.gz")
    qs, _ = blob("data/longmemeval/s/queries.json.gz")
    q = next(x for x in qs if x["id"] == QID)
    ds = sorted((d for d in docs if d["user_id"] == q["user_id"]), key=lambda d: d["timestamp"])
    assert len(ds) == 43 and all(d["timestamp"] <= q["meta"]["query_timestamp"] for d in ds)
    return dict(ref=dref, docs=ds, query=q["query"], date=q["meta"]["query_timestamp"])


def inputs():
    p = public()
    save("source.json", p)
    return [
        dict(document_id=f"S{i:02}", event_date=d["timestamp"], content=d["content"])
        for i, d in enumerate(p["docs"], 1)
    ]


def configure():
    verify(HOME)
    net = {
        k: v
        for k, v in os.environ.items()
        if k.lower() in ("https_proxy", "http_proxy", "no_proxy", "ssl_cert_file", "ssl_cert_dir")
    }
    codex = Path.home() / ".codex"
    os.environ.clear()
    os.environ.update(
        net,
        PATH="/opt/homebrew/bin:/usr/bin:/bin",
        HOME=str(LAB),
        LANG="en_US.UTF-8",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        TOKENIZERS_PARALLELISM="false",
        HF_HUB_DISABLE_TELEMETRY="1",
    )
    conf = dict(
        DATABASE_URL="postgresql://kokoro@/postgres?host=" + quote(str(LAB), safe=""),
        LLM_PROVIDER="openai-codex",
        LLM_MODEL="gpt-6-luna",
        LLM_CODEX_HOME=codex,
        LLM_REASONING_EFFORT="low",
        LLM_MAX_CONCURRENT=4,
        LLM_MAX_RETRIES=2,
        ENABLE_AUTO_CONSOLIDATION="false",
        ENABLE_OBSERVATIONS="true",
        RETAIN_CHUNK_SIZE=24000,
        RETAIN_EXTRACTION_MODE="concise",
        REFLECT_MAX_ITERATIONS=4,
        RECALL_TRACE_RERANKER_PROVIDER="true",
        **embedding_config(HOME),
        **quality_config(HOME),
    )
    assert conf["RERANKER_PROVIDER"] == "onnx"
    save("config.json", {k: v for k, v in conf.items() if k not in ("LLM_CODEX_HOME", "DATABASE_URL")})
    os.environ.update({"HINDSIGHT_API_" + k: str(v) for k, v in conf.items()})


def pg(*args):
    subprocess.run([HOME / "pg/bin" / args[0], *args[1:]], check=True)


async def run(docs):
    from hindsight_api.engine.memory_engine import MemoryEngine
    from hindsight_api.engine.response_models import Budget
    from hindsight_api.models import RequestContext

    engine = MemoryEngine()
    await engine.initialize()
    ctx = RequestContext()
    try:
        for j in range(0, len(docs), 8):
            key = f"write-{j:02}.json"
            if (LAB / key).exists():
                continue
            batch = [dict(d, event_date=datetime.fromisoformat(d["event_date"])) for d in docs[j : j + 8]]
            start = time.monotonic()
            print("retain", j, len(batch), flush=True)
            ids, usage = await engine.retain_batch_async(BANK, batch, return_usage=True, request_context=ctx)
            save(
                key,
                dict(
                    ids=ids,
                    usage=usage.model_dump() if hasattr(usage, "model_dump") else vars(usage),
                    elapsed=time.monotonic() - start,
                ),
            )
            print("stored", j, round(time.monotonic() - start, 2), flush=True)
        source = read("source.json")
        if not (LAB / "recall.json").exists():
            t = time.monotonic()
            r = await engine.recall_async(
                BANK,
                source["query"],
                budget=Budget.MID,
                max_tokens=4096,
                question_date=datetime.fromisoformat(source["date"]),
                prefer_observations=None,
                enable_trace=True,
                request_context=ctx,
            )
            save("recall.json", dict(data=r.model_dump(mode="json"), elapsed=time.monotonic() - t))
        if not (LAB / "reflect.json").exists():
            t = time.monotonic()
            r = await engine.reflect_async(
                BANK, source["query"], budget=Budget.MID, max_tokens=800, request_context=ctx
            )
            save("reflect.json", dict(data=r.model_dump(mode="json"), elapsed=time.monotonic() - t))
    finally:
        await engine.close()


def main():
    if sys.argv[1:] != ["--run"]:
        sys.exit("Pass --run for native Hindsight on a public bank.")
    if (LAB / "tables.json").exists():
        sys.exit("Bank already frozen. Use hindsight_case_export.py to verify.")
    os.umask(0o077)
    LAB.mkdir(exist_ok=True, parents=True)
    with (LAB / "lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        docs = inputs()
        configure()
        data = LAB / "data"
        if not data.exists():
            pg(
                "initdb",
                "-D",
                data,
                "--encoding=UTF8",
                "--locale=C",
                "-U",
                "kokoro",
                "--auth-local=trust",
                "--auth-host=reject",
            )
        ctl = ["-D", data, "-w"]
        pg(
            "pg_ctl",
            *ctl,
            "-l",
            LAB / "pg.log",
            "-o",
            f"-h '' -k '{LAB}' -c unix_socket_permissions=0700",
            "start",
        )
        try:
            asyncio.run(run(docs))
        finally:
            pg("pg_ctl", *ctl, "-m", "fast", "stop")


if __name__ == "__main__":
    main()
