"""Run official local Hindsight in chunks mode against blind PersonaMem-v2 histories."""

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
from importlib.metadata import version
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / ".kokoro/benchmarks/lab"
ASSETS = LAB / "assets"
BASE = LAB.parent / "codex-lab/hindsight"
BLIND = LAB / "qa/blind/panel.json"


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def dump(path, value):
    temporary = path.with_suffix(".pending")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def setup(out):
    out.mkdir(exist_ok=False)
    home = out / "home"
    home.mkdir()
    os.chdir(home)
    os.environ.clear()
    os.environ.update(
        PATH="/opt/homebrew/bin:/usr/bin:/bin",
        HOME=str(home),
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TRANSFORMERS_OFFLINE="1",
        TOKENIZERS_PARALLELISM="false",
        OMP_NUM_THREADS="2",
        OPENBLAS_NUM_THREADS="1",
    )
    models = {}
    for typ, folder in (("bert", "mini-lm"), ("xlm-roberta", "rerank")):
        dest = out / typ
        dest.mkdir()
        shutil.copyfile(ASSETS / folder / "tokenizer.json", dest / "tokenizer.json")
        dump(dest / "config.json", {"model_type": typ})
        for key in ["tokenizer.json", "onnx/model_quantized.onnx"]:
            models[folder + "/" + key] = digest(ASSETS / folder / key)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cfg = dict(
        DATABASE_URL=f"pg0://hs-codex:{port}",
        LLM_PROVIDER="none",
        EMBEDDINGS_PROVIDER="onnx",
        EMBEDDINGS_ONNX_MODEL_PATH=ASSETS / "mini-lm/onnx/model_quantized.onnx",
        EMBEDDINGS_ONNX_TOKENIZER_NAME_OR_PATH=out / "bert",
        EMBEDDINGS_ONNX_DIMENSIONS=384,
        EMBEDDINGS_ONNX_MAX_TOKENS=256,
        EMBEDDINGS_ONNX_QUERY_PREFIX="",
        EMBEDDINGS_ONNX_PASSAGE_PREFIX="",
        RERANKER_PROVIDER="onnx",
        RERANKER_ONNX_MODEL_PATH=ASSETS / "rerank/onnx/model_quantized.onnx",
        RERANKER_ONNX_TOKENIZER_NAME_OR_PATH=out / "xlm-roberta",
        RERANKER_ONNX_MAX_TOKENS=192,
        RERANKER_ONNX_THREADS=5,
        RERANKER_ONNX_BATCH_SIZE=8,
    )
    for k, v in cfg.items():
        os.environ["HINDSIGHT_API_" + k] = str(v)
    deps = {
        n: version(n)
        for n in (
            "hindsight-api-slim",
            "pg0-embedded",
            "transformers",
            "onnxruntime",
            "tokenizers",
        )
    }
    if deps["hindsight-api-slim"] != "1.4.1":
        raise ValueError("wrong API version")
    info = {
        "script": digest(Path(__file__).resolve()),
        "panel": digest(BLIND),
        "models": models,
        "versions": deps,
        "budget": "high",
        "max_tokens": 4096,
        "questions": {},
    }
    dump(out / "receipt.json", info)
    return info


async def run(out, info):
    from hindsight_api.engine.memory_engine import MemoryEngine
    from hindsight_api.engine.response_models import Budget
    from hindsight_api.models import RequestContext

    panel = json.loads(BLIND.read_bytes())
    rows = {k: q for k, q in panel["questions"].items() if q.get("choices")}
    if len(rows) != 14 or len({q["history"] for q in rows.values()}) != 14:
        raise ValueError("expected 14 separate histories")
    e = MemoryEngine()
    await e.initialize()
    results = {}
    try:
        for key, q in rows.items():
            history = panel["histories"][q["history"]]
            docs = [{"content": d["role"] + ": " + d["content"]} for d in history]
            c = RequestContext()
            name = "pm-" + key
            start = perf_counter()
            units = await e.retain_batch_async(name, docs, request_context=c)
            written = perf_counter()
            reply = await e.recall_async(
                name,
                q["question"],
                budget=Budget.HIGH,
                max_tokens=4096,
                request_context=c,
            )
            read = perf_counter()
            ids = {uid for group in units for uid in group}
            if not reply.results or not all(m.id in ids for m in reply.results):
                raise ValueError(f"missing or cross-bank results in {key}")
            results[key] = [m.text for m in reply.results]
            info["questions"][key] = {
                "history": q["history"],
                "turns": len(history),
                "units": len(ids),
                "returned": len(reply.results),
                "retain_s": written - start,
                "recall_s": read - written,
                "ranked_ids": [m.id for m in reply.results],
                "scores": [
                    m.scores.model_dump() if m.scores else None for m in reply.results
                ],
            }
            dump(out / "partial.json", results)
            dump(out / "receipt.json", info)
            print(
                len(results),
                key,
                len(history),
                len(ids),
                len(reply.results),
                round(read - start, 2),
                flush=True,
            )
    finally:
        await e.close()
    dump(out / "native.json", results)
    info["output"] = digest(out / "native.json")
    dump(out / "receipt.json", info)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", help="new local run directory name")
    args = ap.parse_args()
    if not args.run.isalnum():
        raise ValueError("alphanumeric run name required")
    root = BASE / args.run
    asyncio.run(run(root, setup(root)))
