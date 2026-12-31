"""Per-checkout Hindsight 1.4.1 with local storage and a Space-wide memory model."""

import json
import os
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote
from urllib.request import ProxyHandler, build_opener

if __package__:
    from . import m3
else:
    import m3

ROOT = Path(__file__).resolve().parents[2]
HOME = ROOT / ".kokoro/hindsight"
MODELS = {"qwen": "qwen2.5vl:7b", "luna": "gpt-6-luna"}


def selected_model(home):
    """A copy of another Space's opt-in must never enable cloud inference."""
    path = home / "model.json"
    if home.resolve() != home or path.is_symlink():
        raise ValueError("Invalid Hindsight model path")
    if not path.exists():
        return "qwen"
    value = json.loads(path.read_text())
    space = (home.parent / "id").read_text().strip()
    model = value.get("model") if isinstance(value, dict) else None
    if not isinstance(model, str) or model not in MODELS or not space or value.get("space") != space:
        raise ValueError("Select a Hindsight model for this Space with control.py model")
    return model


def select_model(home, model):
    space = (home.parent / "id").read_text().strip()
    if not space or home.resolve() != home or model not in MODELS:
        raise ValueError("Invalid Hindsight Space or model")
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        path = Path(tmp) / "model.json"
        path.write_text(json.dumps({"space": space, "model": model}))
        path.replace(home / "model.json")


def quality_config(home):
    """Opt in only with a locally staged, verified reranker. Keep the existing vector space."""
    model = home / "reranker"
    if not (home / "quality").is_file():
        return {}
    if not all((model / name).is_file() for name in ("model.onnx", "tokenizer.json", "config.json")):
        raise RuntimeError("Missing reranker assets. Run control.py quality or control.py basic.")
    return dict(
        RERANKER_PROVIDER="onnx",
        RERANKER_ONNX_MODEL_PATH=model / "model.onnx",
        RERANKER_ONNX_TOKENIZER_NAME_OR_PATH=model,
        RERANKER_ONNX_MAX_TOKENS=192,
        RERANKER_ONNX_THREADS=5,
        RERANKER_ONNX_BATCH_SIZE=8,
        RERANKER_MAX_CANDIDATES=16,
    )


def isolate(model, home):
    """Resolve Codex login before replacing HOME. Never copy credentials into this checkout."""
    network = {}
    codex = None
    if model == "luna":
        codex = Path(os.getenv("KOKORO_NATIVE_HOME") or os.getenv("CODEX_HOME") or "~/.codex").expanduser().resolve()
        network = {
            k: v
            for k, v in os.environ.items()
            if k.lower() in ("http_proxy", "https_proxy", "no_proxy", "ssl_cert_file", "ssl_cert_dir")
        }
    os.environ.clear()
    os.environ.update(
        PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        HOME=str(home),
        LANG="en_US.UTF-8",
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TRANSFORMERS_OFFLINE="1",
        TOKENIZERS_PARALLELISM="false",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        OMP_NUM_THREADS="2",
        OPENBLAS_NUM_THREADS="1",
        **network,
    )
    return codex


@contextmanager
def memory_llm(codex, *, local_model=None, isolated=False):
    if codex is not None:
        yield None, dict(
            LLM_PROVIDER="openai-codex",
            LLM_MODEL=MODELS["luna"],
            LLM_CODEX_HOME=codex,
            LLM_REASONING_EFFORT="low",
            CONSOLIDATION_LLM_BATCH_SIZE=8,
        )
        return

    local_model = local_model or MODELS["qwen"]
    binary = str(HOME / "ollama-local/ollama") if isolated else "ollama"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        addr = f"127.0.0.1:{sock.getsockname()[1]}"
    http = build_opener(ProxyHandler({}))
    with subprocess.Popen(
        [binary, "serve"],
        env=dict(
            os.environ,
            OLLAMA_HOST=addr,
            OLLAMA_MODELS=str(HOME / "models"),
            OLLAMA_NOPRUNE="1",
            OLLAMA_NO_CLOUD="1",
            OLLAMA_NUM_PARALLEL="1",
            OLLAMA_CONTEXT_LENGTH="16384",
            OLLAMA_KEEP_ALIVE="5m",
        ),
    ) as llm:
        try:
            for _ in range(200):
                if llm.poll() is not None:
                    raise RuntimeError("Ollama failed")
                try:
                    with http.open("http://" + addr + "/api/tags", timeout=1) as resp:
                        if local_model not in {m["name"] for m in json.load(resp)["models"]}:
                            raise RuntimeError(f"Missing local model {local_model}")
                        break
                except OSError:
                    time.sleep(0.15)
            else:
                raise RuntimeError("Ollama unavailable")
            yield llm, dict(
                LLM_PROVIDER="ollama",
                LLM_MODEL=local_model,
                LLM_BASE_URL="http://" + addr + "/v1",
                LLM_OLLAMA_NUM_CTX=16384,
                CONSOLIDATION_LLM_BATCH_SIZE=3,
            )
        finally:
            llm.terminate()


def engine_config(run, use_m3, llm):
    config = dict(
        DATABASE_URL="postgresql://kokoro@/postgres?host=" + quote(str(run), safe=""),
        REFLECT_MAX_ITERATIONS=4,
        LLM_MAX_CONCURRENT=1,
        LLM_MAX_RETRIES=1,
        RETAIN_MAX_COMPLETION_TOKENS=4096,
        RETAIN_EXTRACTION_MODE="concise",
        ENABLE_OBSERVATIONS="true",
        ENABLE_AUTO_CONSOLIDATION="false",
        EMBEDDINGS_PROVIDER="onnx",
        EMBEDDINGS_ONNX_MODEL_PATH=HOME / "model/mini.onnx",
        EMBEDDINGS_ONNX_TOKENIZER_NAME_OR_PATH=HOME / "model",
        EMBEDDINGS_ONNX_DIMENSIONS=384,
        EMBEDDINGS_ONNX_MAX_TOKENS=256,
        EMBEDDINGS_ONNX_QUERY_PREFIX="",
        EMBEDDINGS_ONNX_PASSAGE_PREFIX="",
        RERANKER_PROVIDER="rrf",
        **llm,
    )
    config.update(quality_config(HOME))
    if use_m3:
        config.update(m3.embedding_config(HOME))
    return {"HINDSIGHT_API_" + k: str(v) for k, v in config.items()}


@contextmanager
def runtime():
    os.umask(0o077)
    model = selected_model(HOME)
    codex = isolate(model, HOME / "home")
    os.chdir(HOME)
    # The migration publishes a fully stopped, verified clone with one directory rename.
    database = HOME / "data-m3"
    use_m3 = database.exists()
    if use_m3:
        m3.verify(HOME)
    else:
        database = HOME / "data"
    pg = [str(HOME / "pg/bin/pg_ctl"), "-D", str(database)]
    run = HOME / "sock"
    if subprocess.run([*pg, "status"], stdout=subprocess.DEVNULL).returncode:
        subprocess.run(
            [
                *pg,
                "-l",
                str(HOME / "postgres.log"),
                "-o",
                f"-h '' -k '{run}' -c unix_socket_permissions=0700",
                "-w",
                "start",
            ],
            check=True,
        )
    try:
        with memory_llm(codex) as (llm, config):
            os.environ.update(engine_config(run, use_m3, config))
            yield llm
    finally:
        subprocess.run([*pg, "-w", "-m", "fast", "stop"], check=True)
