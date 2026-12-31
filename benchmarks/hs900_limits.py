"""Derive the exact Hindsight 1.4.1 ingress cap from pinned code for offline verification."""

# ruff: noqa: E402
from functools import lru_cache
from importlib import metadata
import ast
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs900_common import D, read, save, load_inputs, digest, filehash


def calculate():
    import toktok

    manifest = load_inputs()
    protocol = read(D / "ops/protocol.json")
    assert metadata.version("toktok-rs") == protocol["packages"]["toktok-rs"]
    directory = Path(
        metadata.distribution("hindsight-api-slim").locate_file("hindsight_api")
    )
    engine = read(D / "ops/engine-sources.json")
    assert digest(engine) == protocol["engine"]
    for name in ("config.py", "engine/memory_engine.py", "engine/token_encoding.py"):
        assert filehash(directory / name) == engine[name]
    params = {}
    for node in ast.parse((directory / "config.py").read_bytes()).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            key = node.targets[0].id
            if key in ("DEFAULT_RECALL_MAX_QUERY_TOKENS", "DEFAULT_TOKENIZER_ENCODING"):
                params[key] = ast.literal_eval(node.value)
    limit = params["DEFAULT_RECALL_MAX_QUERY_TOKENS"]
    encoding = params["DEFAULT_TOKENIZER_ENCODING"]
    assert limit == 500 and encoding == "o200k_base"
    out = {}
    for r in manifest["banks"]:
        h = read(D / "inputs" / (r["bank"] + ".json"))
        for view in h["snapshots"]:
            for q in view["queries"]:
                full = q["retrieval"]
                text, n = toktok.truncate(full, limit, encoding)
                assert full.startswith(text) and (n > limit) == (text != full)
                out[h["suite"] + "/" + q["id"]] = dict(
                    original_tokens=n,
                    effective_chars=len(text),
                    truncated=text != full,
                    original=digest(full),
                    actual=digest(text),
                )
    assert len(out) == 900
    save(
        D / "audit/query-limits.json",
        dict(manifest=manifest["summary"], tokens=limit, encoding=encoding, rows=out),
    )
    print(
        "Native query cap",
        limit,
        "affected",
        [(k, r["original_tokens"]) for k, r in out.items() if r["truncated"]],
    )


@lru_cache(maxsize=1)
def bounds():
    x = read(D / "audit/query-limits.json")
    assert x["manifest"] == read(D / "inputs/manifest.json")["summary"]
    assert (
        x["tokens"] == 500 and x["encoding"] == "o200k_base" and len(x["rows"]) == 900
    )
    return x["rows"]


def verify_query(s, q, actual):
    ref = bounds()[s + "/" + q["id"]]
    full = q["retrieval"]
    assert digest(full) == ref["original"] and digest(actual) == ref["actual"]
    assert actual == full[: ref["effective_chars"]]
    assert (actual != full) == ref["truncated"] == (ref["original_tokens"] > 500)
    return ref


if __name__ == "__main__":
    os.umask(0o077)
    calculate()
