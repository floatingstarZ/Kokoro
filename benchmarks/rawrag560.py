"""Offline v017 RAW-RAG extension. Only public, frozen retrieval inputs are eligible."""

import argparse
import fcntl
import math
import platform
import re
import sys
from collections import defaultdict
from datetime import UTC, datetime
from importlib.metadata import version
from time import perf_counter
from types import SimpleNamespace as Obj

import ijson
import numpy as np
import rawrag140 as v
from check import HERE, digest, read, require
from lab_methods import Encoder
from lab_sources import LOCK, offline, source
from rawrag140 import ROOT, freeze, safe, sha

OUT = ROOT / "complete/rawrag"
PINS = {
    "replay": (
        "30ccff59580b173b3b3da37648e33b8513db19af30f0db16356842812c8f6881",
        "09421e6b1de01de6dc711269283e3f2dcd16a8510138e0b5b2b14bf4e6dbce6a",
    ),
    "beam": (
        "2e6221b46f739f4a85b2474c2c7b4170921cae500f383c43fb2927afb3157ee7",
        "67264e63278aa1a1d31cfde9ad6aabb23a7c434b7d22cbbee0fe9c59a9b28265",
    ),
    "long": (
        "536ed64387cb61053e548c34f17bf2a69dd1aee65057f9f662a32cd184f56d7b",
        "a7826f28665fd568622847605a24636332d491b2774b0d779ff138d37dea8e36",
    ),
    "life": (
        "6c6d1002ee0d59bf08d79a9ca14488095f9f559d796d092f90c287f1f39f5138",
        "a7ca8a6e3fa23723e0e29ec1d36fc9154490a499142490fed06f7542e181f26d",
    ),
}
BASELINE = "db178e285fcbc3eb2fe99dc748187db2919201c6b3e6aa06cc73709ceb97388a"
BEAM = re.compile(r"^\[(?:(.*?) \| )?Turn (\d+)\] (User|Assistant): (.*)$", re.DOTALL)
LIFE = re.compile(r"^\[([^ ]+) \| ([^\]]+)\] (.+?): (.*)$", re.DOTALL)
REPLAY = re.compile(r"^\[(SYSTEM|USER|ASSISTANT)\] (.*)$", re.DOTALL)


def now():
    return datetime.now(UTC).isoformat()


def load(suite):
    panel = ROOT / "mini700" / suite
    blind, history = [safe(panel / f"{name}.json") for name in ("blind", "history")]
    require((digest(blind), digest(history)) == PINS[suite], "frozen panel drift")
    rows = defaultdict(dict)
    keys = {"user", "retrieval", "meta.query_timestamp"}
    with blind.open("rb") as f:
        for field, event, value in ijson.parse(f):
            if event != "string":
                continue
            key, _, name = field.partition(".")
            if name in keys:
                require(
                    name not in rows[key] and value.strip(), "duplicate or empty field"
                )
                rows[key][name] = value
    data = read(history)
    if suite in ("replay", "beam"):
        keys.remove("meta.query_timestamp")
    require(
        len(rows) == 140 and all(set(x) == keys for x in rows.values()), "schema drift"
    )
    require(set(data) == {row["user"] for row in rows.values()}, "history drift")
    return data, dict(rows)


def conversation(suite, lines, cutoffs):
    msgs = []
    max_date = None
    for i, (text, role, ts) in enumerate(lines):
        stamp = None
        if suite == "long":
            stamp = datetime.fromisoformat(ts)
            speaker = role
        elif suite == "replay":
            tag, text = REPLAY.fullmatch(text).groups()
            speaker = tag.title()
            require(role == ("assistant" if tag == "ASSISTANT" else "user"), "role")
        elif suite == "beam":
            day, turn, speaker, text = BEAM.fullmatch(text).groups()
            require(int(turn) == i and role == speaker.lower(), "BEAM order")
            stamp = datetime.strptime(day, "%B-%d-%Y") if day else None
            text = f"[Turn {turn}] {text}"
        else:
            day, event, speaker, text = LIFE.fullmatch(text).groups()
            stamp = datetime.fromisoformat(day)
            text = f"[{event}] {text}"
        if suite in ("life", "long"):
            require(
                stamp.tzinfo and (max_date is None or max_date <= stamp), "chronology"
            )
            max_date = stamp
        msgs.append(
            Obj(sender_name=speaker, timestamp=stamp, content=text, metadata={})
        )
    if max_date:
        require(
            cutoffs and all(max_date <= datetime.fromisoformat(t) for t in cutoffs),
            "future history",
        )
    # A LongMemEval user identifier can leak the abstention stratum. Never serialize it.
    a, b = ("user", "assistant") if suite == "long" else ("User", "Assistant")
    if suite == "life":
        a, b = "", ""
    return Obj(
        conversation_id="history",
        metadata={"speaker_a": a, "speaker_b": b},
        messages=msgs,
    )


def build(api, conversation):
    doc = api._format_conversation(conversation)
    chunks = api._create_token_chunks(doc, "history")
    turns = api._build_turn_context(conversation)
    api._annotate_token_chunks_with_turns(chunks, turns["turn_spans"])
    require(
        len(chunks) >= 15 and all("start_turn" in c for c in chunks), "window coverage"
    )
    return chunks, turns, sha(doc)


class Models:
    def __init__(self):
        self.encoder = None
        self.reranker = None

    def vector(self, text):
        if self.encoder is None:
            self.encoder = Encoder()
        return self.encoder.vector(text)

    def score(self, query, doc):
        if self.reranker is None:
            self.reranker = v.CrossEncoder()
        return self.reranker.score(query, doc)


def index(folder, chunks, document, signature, models):
    path = safe(folder / "vectors.npy")
    log = safe(folder / "index.json")
    if not log.exists():
        require(models, "missing vector cache")
        start = perf_counter()
        vectors = np.stack([models.vector(c["content"]) for c in chunks])
        tmp = safe(path.with_suffix(".partial"))
        with tmp.open("wb") as f:
            np.save(f, vectors, allow_pickle=False)
        tmp.replace(path)
        freeze(
            log,
            {
                "doc": document,
                "vectors": digest(path),
                "spec": signature,
                "count": len(chunks),
                "seconds": perf_counter() - start,
                "utc": now(),
            },
        )
    saved = read(log)
    require(
        saved["spec"] == signature
        and saved["doc"] == document
        and saved["count"] == len(chunks)
        and saved["vectors"] == digest(path),
        "index mismatch",
    )
    vectors = np.load(path, allow_pickle=False)
    require(
        vectors.shape == (len(chunks), 384) and np.isfinite(vectors).all(), "bad matrix"
    )
    return vectors.tolist(), saved


def rerank(api, folder, query, signature, models, vectors, chunks):
    path = safe(folder / (sha(query) + ".json"))
    start = perf_counter()
    if path.exists():
        wrapper = read(path)
        stored = wrapper["record"]
        require(
            wrapper["sha256"] == sha(stored)
            and stored["query"] == sha(query)
            and stored["spec"] == signature,
            "bad cached row",
        )
        qv = stored["embedding"]
    else:
        require(models, "missing row")
        qv = models.vector(query).tolist()
        stored = None
    cand = api._get_local_embedding_candidates(chunks, vectors, qv)
    require(len(cand) == min(128, len(chunks)), "missing candidates")
    if stored is None:
        then = perf_counter()
        outputs = [models.score(query, c["content"]) for c in cand]
        stored = {
            "spec": signature,
            "query": sha(query),
            "embedding": qv,
            "scores": [a for a, _ in outputs],
            "pair_truncations": sum(b for _, b in outputs),
            "dense_seconds": then - start,
            "rerank_seconds": perf_counter() - then,
            "utc": now(),
        }
    results = [
        {"index": i, "relevance_score": score}
        for i, score in enumerate(stored["scores"])
    ]
    ranked = api._parse_rerank_results({"results": results}, cand, len(cand))
    require(
        len(ranked) == len(cand) and len({c["index"] for c in ranked}) == len(cand),
        "duplicate ranking",
    )
    selected, _ = api._select_final_rerank_results(ranked)
    require(len(selected) == 15 and selected == ranked[:15], "selection")
    ranking = api._build_all_rerank_results(ranked)
    require(all(math.isfinite(x["similarity_score"]) for x in ranking), "invalid score")
    if not path.exists():
        stored["ranking"] = ranking
    require(stored["ranking"] == ranking, "rerank mismatch")
    if not path.exists():
        freeze(path, {"record": stored, "sha256": sha(stored)})
    return ranking, path


def run(suite, api, budget, models):
    dest = safe(OUT / suite)
    if models:
        dest.mkdir(parents=True, exist_ok=True)
    data, rows = load(suite)
    spec = {
        "suite": suite,
        "blind_history": PINS[suite],
        "baseline": BASELINE,
        "python": platform.python_version(),
        "pipeline": "v017; cl100k 256/32; MiniLM cosine 128; BGE 15; complete turns; no dedup",
        "models": {k: LOCK[k] for k in ("mini-lm", "rerank")},
        "upstream": LOCK["RAW-RAG"]["revision"],
        "files": {
            str(p.relative_to(HERE.parent)): digest(safe(p))
            for p in [
                v.ADAPTER,
                v.CONFIG,
                HERE / "rawrag140.py",
                HERE / "rawrag560.py",
                HERE / "lab_methods.py",
                HERE / "lab_sources.py",
            ]
        },
        "versions": {
            k: version(k)
            for k in (
                "numpy",
                "tiktoken",
                "tokenizers",
                "onnxruntime",
                "pyyaml",
                "ijson",
            )
        },
    }
    freeze(dest / "spec.json", spec)
    signature = sha(spec)
    contexts = {}
    receipts = {}
    indices = {}
    grouped = defaultdict(list)
    for qid, row in sorted(rows.items()):
        grouped[row["user"]].append(qid)
    for user, qids in grouped.items():
        hid = sha(user)
        folder = safe(dest / hid)
        if models:
            folder.mkdir(exist_ok=True)
        dates = {
            rows[q]["meta.query_timestamp"]
            for q in qids
            if "meta.query_timestamp" in rows[q]
        }
        conv = conversation(suite, data[user], dates)
        chunks, turns, document = build(api, conv)
        local = sha([signature, hid, document])
        print(now(), suite, len(contexts), "index", len(chunks), flush=True)
        vectors, info = index(folder, chunks, document, local, models)
        indices[hid] = info
        for qid in qids:
            query = rows[qid]["retrieval"]
            ranks, path = rerank(api, folder, query, local, models, vectors, chunks)
            context, _ = v.render(api, chunks, turns, ranks)
            contexts[qid] = context
            receipts[qid] = {
                "row": str(path.relative_to(dest)),
                "sha256": digest(path),
                "context_sha": sha(context),
                "candidates": len(ranks),
                "o200k": len(budget.encode_ordinary(context)),
            }
            print(
                now(),
                suite,
                len(contexts),
                len(ranks),
                receipts[qid]["o200k"],
                flush=True,
            )
        del vectors, conv, chunks, turns
    require(contexts.keys() == rows.keys(), "coverage")
    freeze(dest / "context.json", contexts)
    freeze(
        dest / "receipt.json",
        {
            "spec": signature,
            "context": digest(dest / "context.json"),
            "indices": indices,
            "rows": receipts,
        },
    )
    print("verified", suite, len(contexts), digest(dest / "context.json"), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suites", choices=list(PINS), nargs="+")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    offline()
    v.VERIFY = args.verify
    require(digest(safe(HERE / "rawrag140.py")) == BASELINE, "v017 drift")
    for p in (v.ADAPTER, v.CONFIG):
        require(digest(safe(p)) == v.PIN[p], "upstream drift")
    for key in ("mini-lm", "rerank"):
        source(key)
    sys.path.append(str(safe(ROOT / "codex-lab/env/lib/python3.12/site-packages")))
    import tiktoken

    api = v.adapter(tiktoken.get_encoding("cl100k_base"))
    budget = tiktoken.get_encoding("o200k_base")
    require(
        (
            api.chunk_size,
            api.chunk_overlap,
            api.embedding_top_k,
            api.rerank_top_k,
            api.expand_turns_on_display,
            api.dedup_turns_on_display,
        )
        == (256, 32, 128, 15, True, False),
        "policy drift",
    )
    safe(OUT).mkdir(exist_ok=True, parents=True)
    if args.verify:
        for suite in args.suites:
            run(suite, api, budget, None)
        return
    with safe(OUT / "lane.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        models = Models()
        for suite in args.suites:
            run(suite, api, budget, models)


if __name__ == "__main__":
    main()
