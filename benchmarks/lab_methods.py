"""Narrow adapters for audited upstream retrieval components. No upstream model setup."""

import ast
import os
import tempfile
from collections import defaultdict
from dataclasses import dataclass, fields, replace
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch

import numpy as np
from check import require
from lab_sources import LOCK, source
from sklearn.metrics.pairwise import cosine_similarity


@dataclass
class Hit:
    id: int
    similarity: float | None = None
    bm25_score: float | None = None


@lru_cache(None)
def function(repo, name, cls=None):
    # Only the hash-locked, reviewed definitions below are compiled, never module imports.
    path = source(repo) / next(iter(LOCK[repo]["files"]))
    tree = ast.parse(path.read_bytes())
    body = tree.body
    if cls:
        body = next(
            n for n in body if isinstance(n, ast.ClassDef) and n.name == cls
        ).body
    names = {name}
    if repo == "hindsight":
        names.add("_merge_retrieval")
    defs = [n for n in body if isinstance(n, ast.FunctionDef) and n.name in names]
    require(
        {n.name for n in defs} == names and not any(n.decorator_list for n in defs),
        name,
    )
    env = {
        "np": np,
        "cosine_similarity": cosine_similarity,
        "defaultdict": defaultdict,
        "RetrievalResult": Hit,
        "MergedCandidate": Obj,
        "ArmScores": Obj,
        "fields": fields,
        "replace": replace,
    }
    import __future__

    exec(  # noqa: S102 — pinned upstream functions, module imports excluded
        compile(
            ast.Module(defs, type_ignores=[]),
            str(path),
            "exec",
            flags=__future__.annotations.compiler_flag,
        ),
        env,
    )
    return env[name]


def merge(method, dense, sparse, k=5):
    if method == "graphiti":
        return function("graphiti", "rrf")([dense, sparse])[0][:k]
    if method == "hindsight":
        rows = function("hindsight", "reciprocal_rank_fusion")(
            [[Hit(i) for i in r] for r in (dense, sparse)]
        )
        return [r.retrieval.id for r in rows[:k]]
    if method == "SimpleMem":
        # Source-level merge with no structured channel and 3 semantic hits.
        inputs = {
            name: [Obj(entry_id=i) for i in rank]
            for name, rank in (("semantic", dense[:3]), ("keyword", sparse))
        }
        res = function(method, "_merge_and_deduplicate", "HybridRetriever")(
            None, inputs
        )
        return [r.entry_id for r in res[:k]]
    raise ValueError(method)


def amem(query, vectors, k=5):
    state = Obj(
        corpus=range(len(vectors)),
        embeddings=vectors,
        model=Obj(encode=lambda _: [query]),
    )
    return function("A-mem", "search", "SimpleEmbeddingRetriever")(
        state, "", k
    ).tolist()


def memos(query, vectors, k=5):
    scores = function("MemOS", "batch_cosine_similarity")(query, vectors)
    return sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:k]


class Light:
    def __init__(self, vectors):
        from qdrant_client import QdrantClient, models

        self.client = QdrantClient(":memory:")
        self.collection_name = "docs"
        self.client.create_collection(
            "docs",
            vectors_config=models.VectorParams(
                size=vectors.shape[1], distance=models.Distance.COSINE
            ),
        )
        self.client.upsert(
            "docs",
            [
                models.PointStruct(id=i, vector=v.tolist())
                for i, v in enumerate(vectors)
            ],
        )

    def rank(self, q, k=5):
        hits = function("LightMem", "search", "Qdrant")(
            self, q.tolist(), limit=k, return_full=True
        )
        return [r["id"] for r in hits]

    def close(self):
        self.client.close()


class Mem0:
    """Raw writes, no LLM extraction, no personal memory or remote store."""

    def __init__(self, docs, encoder):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        os.environ.setdefault("MEM0_DIR", self.tmp.name)
        from mem0.memory import main

        cfg = {
            "vector_store": {
                "provider": "qdrant",
                "config": {"path": str(root / "index"), "embedding_model_dims": 384},
            },
            "history_db_path": str(root / "history.sqlite"),
        }
        with (
            patch.object(main.EmbedderFactory, "create", return_value=encoder),
            patch.object(main.LlmFactory, "create", return_value=None),
        ):
            self.mem = main.Memory.from_config(cfg)
        self.ids = {}
        for i, text in enumerate(docs):
            response = self.mem.add(
                text, user_id="fixture", infer=False, metadata={"source": i}
            )
            for item in response["results"]:
                self.ids[item["id"]] = i

    def rank(self, q, k=5):
        rows = self.mem.search(
            q, top_k=k, filters={"user_id": "fixture"}, threshold=0.0
        )
        return [self.ids[item["id"]] for item in rows["results"]]

    def close(self):
        self.mem.vector_store.client.close()
        if self.mem._entity_store is not None:
            self.mem._entity_store.client.close()
        self.mem.db.connection.close()
        self.tmp.cleanup()


class Encoder:
    def __init__(self, name="mini-lm"):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        folder = source(name)
        self.tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tok.no_padding()
        self.tok.enable_truncation(max_length=256 if name == "mini-lm" else 512)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.net = ort.InferenceSession(
            str(folder / "onnx/model_quantized.onnx"),
            options,
            providers=["CPUExecutionProvider"],
        )
        self.inputs = {a.name for a in self.net.get_inputs()}

        self.vector = lru_cache(maxsize=2500)(self._vector)

    def _vector(self, text, pair=None):
        tokens = self.tok.encode(text, pair)
        args = {
            "input_ids": tokens.ids,
            "attention_mask": tokens.attention_mask,
            "token_type_ids": tokens.type_ids,
        }
        output = self.net.run(
            None, {k: np.asarray([args[k]], dtype=np.int64) for k in self.inputs}
        )[0][0]
        if pair is not None:
            return float(output[0])
        require(
            all(tokens.attention_mask) and len(output) == len(tokens.ids),
            "padding or shape drift",
        )
        vec = output.mean(axis=0)
        return vec / max(1e-12, np.linalg.norm(vec))

    def embed(self, text, memory_action=None, **kwargs):
        return self.vector(text).tolist()


def raw(query, vectors):
    scores = function("RAW-RAG", "cosine_similarity")(query, vectors)
    return np.argsort(-scores, kind="stable")[:10].tolist()
