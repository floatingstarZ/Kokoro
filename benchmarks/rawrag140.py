"""Offline RAW-RAG source replay with local model substitutions on blind Mini700 LoCoMo."""

import __future__

import argparse
import ast
import hashlib
import json
import math
import platform
import sys
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import UTC, datetime
from importlib.metadata import version
from time import perf_counter
from types import SimpleNamespace as Obj

import ijson
import numpy as np
import yaml
from check import HERE, digest, read, require
from lab_methods import Encoder
from lab_sources import BASE, LOCK, offline, source

VERIFY = False
ROOT = BASE.parent
OUT = ROOT / "hsops/rawrag140"
PANEL = ROOT / "mini700/locomo"
BLIND, HISTORY = PANEL / "blind.json", PANEL / "history.json"
UP = BASE / "RAW-RAG/methods/EverCore/evaluation"
ADAPTER = UP / "src/adapters/rag_adapter.py"
CONFIG = UP / "config/systems/rag.yaml"
PIN = {
    BLIND: "f631aff94c0de8766446d02249887c688177c1ec14fc32369d019f92707d118b",
    HISTORY: "64cfe3e958b9cb6f3c038ea93591ae964e445592a9f24ed0cd5cd5ae2c8ce4a4",
    ADAPTER: "997c35db93feea77eed897b3d5640bd9cd6f114da40bff5128efae65a6466637",
    CONFIG: "788ffa4c8c33fd6872a03e869790549b030e8486e315fd943a976bfd99f269c6",
}
METHODS = {
    "_format_conversation_header",
    "_format_message_line",
    "_format_conversation",
    "_encode_text_units",
    "_join_turn_lines",
    "_create_token_chunks",
    "_build_turn_context",
    "_turns_overlapping_range",
    "_annotate_token_chunks_with_turns",
    "_get_overlapping_turn_range",
    "_render_turn_range",
    "_format_context",
    "_get_local_embedding_candidates",
    "_cosine_similarity",
    "_parse_rerank_results",
    "_select_final_rerank_results",
    "_build_all_rerank_results",
}


def sha(obj):
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def safe(path):
    require(
        path.resolve() == path and path.is_relative_to(HERE.parent),
        "outside local tree",
    )
    return path


def freeze(path, obj):
    if safe(path).exists():
        require(read(path) == obj, "incompatible cache " + path.name)
        return
    require(not VERIFY, "missing artifact")
    tmp = safe(path.with_suffix(".partial"))
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


def adapter(enc):
    # Compile only pinned pure methods, no imports, service setup, or clients.
    tree = ast.parse(ADAPTER.read_bytes())
    cls = next(
        t for t in tree.body if isinstance(t, ast.ClassDef) and t.name == "RAGAdapter"
    )
    nodes = [
        t for t in cls.body if isinstance(t, ast.FunctionDef) and t.name in METHODS
    ]
    require(
        {t.name for t in nodes} == METHODS and not any(t.decorator_list for t in nodes),
        "source mismatch",
    )
    scope = {"math": math, "bisect_left": bisect_left, "bisect_right": bisect_right}
    exec(  # noqa: S102 - only pinned pure functions above
        compile(
            ast.Module(body=nodes, type_ignores=[]),
            str(ADAPTER),
            "exec",
            flags=__future__.annotations.compiler_flag,
        ),
        scope,
    )
    api = type("Adapter", (), {k: scope[k] for k in METHODS})()
    cfg = yaml.safe_load(CONFIG.read_text())
    args = {**cfg["chunking"], **cfg["dataset_overrides"]["locomo"]["search"]}
    for k, v in args.items():
        setattr(api, k, v)
    api.dynamic_top_k_enabled = False
    api._encoding = enc
    return api


def cases():
    # Whitelist scalar fields only. Never materialize the context-bearing records.
    rows = defaultdict(dict)
    keys = {"query", "retrieval", "user", "meta.speaker_a", "meta.speaker_b"}
    with BLIND.open("rb") as f:
        for prefix, event, value in ijson.parse(f):
            if event != "string":
                continue
            qid, _, name = prefix.partition(".")
            if name in keys:
                rows[qid][name] = value
    require(
        len(rows) == 140
        and all(
            set(row) == keys
            and row["query"] == row["retrieval"]
            and row["query"].strip()
            for row in rows.values()
        ),
        "panel mismatch",
    )
    return dict(sorted(rows.items()))


def bank(api, rows):
    history = read(HISTORY)
    require(
        set(history) == {r["user"] for r in rows.values()} and len(history) == 10,
        "missing history",
    )
    result = {}
    for user, lines in history.items():
        speakers = {
            (r["meta.speaker_a"], r["meta.speaker_b"])
            for r in rows.values()
            if r["user"] == user
        }
        require(len(speakers) == 1, "speaker mismatch")
        a, b = speakers.pop()
        msgs = []
        for line, role, ts in lines:
            name, sep, text = line.partition(": ")
            require(sep and name in {a, b}, "invalid speaker")
            plain, has_caption, caption = text.rpartition(" [image caption: ")
            if has_caption:
                require(caption.endswith("]"), "bad caption")
                text = f"[{name} shared an image: {caption[:-1]}] {plain}"
            msgs.append(
                Obj(
                    sender_name=name,
                    timestamp=datetime.fromisoformat(ts),
                    content=text,
                    metadata={},
                )
            )
        conv = Obj(
            metadata={"speaker_a": a, "speaker_b": b},
            messages=msgs,
            conversation_id=user,
        )
        document = api._format_conversation(conv)
        chunks = api._create_token_chunks(document, user)
        turns = api._build_turn_context(conv)
        api._annotate_token_chunks_with_turns(chunks, turns["turn_spans"])
        require(
            len(chunks) >= 15 and all("start_turn" in c for c in chunks),
            "chunk coverage",
        )
        result[user] = (chunks, turns)
    return result


class CrossEncoder:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        path = source("rerank")
        self.tok = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tok.no_padding()
        self.tok.enable_truncation(max_length=512)
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = 4
        opt.inter_op_num_threads = 1
        self.net = ort.InferenceSession(
            str(path / "onnx/model_quantized.onnx"),
            opt,
            providers=["CPUExecutionProvider"],
        )
        require(
            {k.name for k in self.net.get_inputs()} == {"input_ids", "attention_mask"},
            "unexpected inputs",
        )

    def score(self, q, d):
        pair = self.tok.encode(q, d)
        y = self.net.run(
            None,
            {
                "input_ids": np.asarray([pair.ids], dtype=np.int64),
                "attention_mask": np.asarray([pair.attention_mask], dtype=np.int64),
            },
        )[0]
        return float(y.item()), bool(pair.overflowing)


def render(api, chunks, turns, ranks):
    items = []
    texts = []
    for meta in ranks[: api.rerank_top_k]:
        c = chunks[meta["chunk_index"]]
        items.append({"content": c["content"], "metadata": meta})
        start, end = api._get_overlapping_turn_range(c, turns)
        require(
            (start, end + 1) == (meta["start_turn"], meta["end_turn"]), "range mismatch"
        )
        texts.append(
            api._render_turn_range(
                start, end, turns, c["chunk_index"] == 0 or start == 0
            )
        )
    native = api._format_context(items, {"turn_context": turns})
    require(
        len(texts) == 15 and all(text and text in native for text in texts),
        "missing expanded text",
    )
    return native, "\n\n".join(texts)


def main(verify):
    offline()
    for path, expected in PIN.items():
        require(digest(safe(path)) == expected, "changed " + path.name)
    sys.path.append(str(safe(ROOT / "codex-lab/env/lib/python3.12/site-packages")))
    import tiktoken

    enc = tiktoken.encoding_for_model("gpt-4")
    require(enc.name == "cl100k_base", "tokenizer mismatch")
    api = adapter(enc)
    rows = cases()
    data = bank(api, rows)
    for key in ("mini-lm", "rerank"):
        source(key)
    spec = {
        "python": platform.python_version(),
        "upstream": LOCK["RAW-RAG"]["revision"],
        "files": {
            str(p.relative_to(HERE.parent)): digest(safe(p))
            for p in [
                *PIN,
                HERE / "rawrag140.py",
                HERE / "lab_methods.py",
                HERE / "lab_sources.py",
            ]
        },
        "versions": {
            k: version(k)
            for k in (
                "onnxruntime",
                "numpy",
                "tokenizers",
                "ijson",
                "tiktoken",
                "pyyaml",
            )
        },
        "models": {key: LOCK[key] for key in ("mini-lm", "rerank")},
        "windows": {u: len(entry[0]) for u, entry in data.items()},
        "threads": 4,
        "pipeline": "cl100k_base 256/32; all-MiniLM-L6-v2 cosine top128; BGE v2-m3 top15; full turns; no dedup",
    }
    folder = safe(OUT / "rows")
    if verify:
        require((OUT / "receipt.json").is_file(), "no final receipt")
    folder.mkdir(parents=True, exist_ok=True)
    freeze(OUT / "spec.json", spec)
    sig = sha(spec)
    vectors = {}
    native, plain, receipts = {}, {}, {}
    print("windows", spec["windows"], flush=True)
    for index, (qid, row) in enumerate(rows.items(), 1):
        user = row["user"]
        query = row["retrieval"]
        chunks, turns = data[user]
        path = safe(folder / (sha(qid) + ".json"))
        if not path.exists():
            require(not verify, "missing row")
            if not vectors:
                dense = Encoder()
                cross = CrossEncoder()
            start = perf_counter()
            if user not in vectors:
                vectors[user] = [dense.embed(c["content"]) for c in chunks]
            cand = api._get_local_embedding_candidates(
                chunks, vectors[user], dense.embed(query)
            )
            then = perf_counter()
            scores = []
            trunc = 0
            for i, item in enumerate(cand):
                score, clipped = cross.score(query, item["content"])
                scores.append({"index": i, "relevance_score": score})
                trunc += clipped
            ranked = api._parse_rerank_results({"results": scores}, cand, len(cand))
            selected, _ = api._select_final_rerank_results(ranked)
            ranks = api._build_all_rerank_results(ranked)
            require(len(selected) == 15 and selected == ranked[:15], "invalid top k")
            record = {
                "qid": qid,
                "spec": sig,
                "user": user,
                "query_sha": sha(query),
                "ranking": ranks,
                "pair_truncations": trunc,
                "dense_seconds": then - start,
                "rerank_seconds": perf_counter() - then,
                "utc": datetime.now(UTC).isoformat(),
            }
            freeze(path, {"record": record, "sha256": sha(record)})
            print(index, len(ranks), round(record["rerank_seconds"], 2), flush=True)
        stored = read(path)
        record = stored["record"]
        require(
            sha(record) == stored["sha256"]
            and record["spec"] == sig
            and record["qid"] == qid
            and record["user"] == user
            and record["query_sha"] == sha(query),
            "corrupt row",
        )
        ranks = record["ranking"]
        n = min(len(chunks), 128)
        require(
            len(ranks) == n and len({r["chunk_index"] for r in ranks}) == n,
            "missing candidates",
        )
        dense_order = sorted(ranks, key=lambda r: r["embedding_rank"])
        for i, r in enumerate(ranks):
            require(
                0 <= r["chunk_index"] < len(chunks)
                and r["rerank_rank"] == i + 1
                and dense_order[i]["embedding_rank"] == i + 1,
                "ranking",
            )
            require(
                all(
                    r[k] == v
                    for k, v in chunks[r["chunk_index"]].items()
                    if k != "content"
                ),
                "source drift",
            )
            if i:
                require(
                    ranks[i - 1]["rerank_score"] >= r["rerank_score"]
                    and dense_order[i - 1]["similarity_score"]
                    >= dense_order[i]["similarity_score"],
                    "order",
                )
        native[qid], plain[qid] = render(api, chunks, turns, ranks)
        receipts[qid] = {
            "row": path.name,
            "sha256": digest(path),
            "context_sha": sha(native[qid]),
            "candidates": n,
        }
    freeze(OUT / "text-only.json", plain)
    freeze(OUT / "context.json", native)
    freeze(
        OUT / "receipt.json",
        {
            "spec": sig,
            "rows": receipts,
            "context": digest(OUT / "context.json"),
            "plain": digest(OUT / "text-only.json"),
        },
    )
    print("verified", len(receipts), digest(OUT / "context.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    VERIFY = parser.parse_args().verify
    main(VERIFY)
