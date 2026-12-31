"""Prepare offline Dense15 contexts for the frozen mini700 panels, one CPU lane.

Run with locomo replay beam long life. --verify replays sealed inputs without
encoding or writing. --audit also saves independent checks under inputs/audit
and compares only complete legacy deliveries, never feeding back into retrieval.
"""

import argparse
import fcntl
import json
import math
import os
import platform
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
from importlib.metadata import version
from statistics import mean, median
from time import perf_counter

sys.dont_write_bytecode = True
for name in (
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "RAYON_NUM_THREADS",
):
    os.environ[name] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"

import numpy as np
import rawrag140 as v
import rawrag560 as r
from check import HERE, digest, read, require
from lab_sources import LOCK, offline, source
from rawrag140 import ROOT, safe, sha

OUT = ROOT / "ablation700/inputs"
PANELS = HERE / "mini700.lock.json"
PLAN = HERE / "ABLATION700_PLAN.md"
SUITES = ("locomo", "replay", "beam", "long", "life")
RECEIPTS = {
    "locomo": "004669c718a8bb1be966f4001c154b3f8f8d15c9c81d01fdf7730137f70e0124",
    "replay": "291ea80f58fa80bf0aa8e47d1995c33bd6d5a2dd1fa10a4b58705e7995c36cc7",
    "beam": "9aa105fd4e43d27397db344458e20c315831bdde0d146cdf964c921f4012c7e4",
}
FIELDS = (
    "chunk_id",
    "chunk_index",
    "start_turn",
    "end_turn",
    "start_token",
    "end_token",
    "embedding_rank",
    "similarity_score",
)


def publish(path, obj, verify=False):
    require(safe(path).is_relative_to(OUT), "write outside inputs")
    content = (json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode()
    if not verify and not path.exists():
        tmp = safe(path.with_suffix(".partial"))
        tmp.write_bytes(content)
        require(read(tmp) == obj, "bad serialization")
        tmp.replace(path)
    require(path.read_bytes() == content, "sealed data mismatch " + path.name)


def project(ranking, chunks):
    # Drop all reranker fields, restore full cosine order before taking any slice.
    pool = sorted(
        ({k: item[k] for k in FIELDS} for item in ranking),
        key=lambda x: x["embedding_rank"],
    )
    n = min(128, len(chunks))
    require(len(pool) == n and len({m["chunk_index"] for m in pool}) == n, "bad pool")
    for i, m in enumerate(pool, 1):
        idx = m["chunk_index"]
        require(
            type(idx) is int and 0 <= idx < len(chunks)
            and type(m["embedding_rank"]) is int and m["embedding_rank"] == i
            and math.isfinite(m["similarity_score"])
            and all(m[k] == chunks[idx][k] for k in FIELDS[:6]),
            "bad rank/span",
        )
    require(
        pool == sorted(pool, key=lambda x: (-x["similarity_score"], x["chunk_index"])),
        "cosine or tie order mismatch",
    )
    return pool


def render(api, chunks, turns, pool):
    native, plain = v.render(api, chunks, turns, pool[:15])
    bodies, headers = [], []
    for i, m in enumerate(pool[:15], 1):
        a, b = m["start_turn"], m["end_turn"]
        require(0 <= a < b <= len(turns["turn_lines"]), "turn coverage")
        prefix = turns["header"] + "\n\n" if a == 0 or m["chunk_index"] == 0 else ""
        bodies.append(prefix + "\n".join(turns["turn_lines"][a:b]))
        headers.append(
            f"Memory {i} (chunk={m['chunk_index']}, similarity={m['similarity_score']:.6f}"
        )
    require(
        plain == "\n\n".join(bodies)
        and native == "\n\n".join(
            h + ", rerank=None):\n" + body for h, body in zip(headers, bodies)
        ),
        "display drift",
    )
    return "\n\n".join(h + "):\n" + body for h, body in zip(headers, bodies))


def check_spec(spec):
    require(
        spec["models"]["mini-lm"] == LOCK["mini-lm"]
        and spec["upstream"] == LOCK["RAW-RAG"]["revision"]
        and all(digest(safe(HERE.parent / k)) == val for k, val in spec["files"].items()),
        "cache spec mismatch",
    )


def load_cached(path, signature, qid, user, query, locomo):
    wrapper = read(safe(path))
    rec = wrapper["record"]
    require(wrapper["sha256"] == sha(rec) and rec["spec"] == signature, "row signature")
    if locomo:
        require(
            (rec["qid"], rec["user"], rec["query_sha"]) == (qid, user, sha(query)),
            "locomo row identity",
        )
    else:
        require(rec["query"] == sha(query), "query mismatch")
    return rec


class MiniLM(v.Encoder):
    """Same tokenizer/pooling as v017, a single sequential CPU thread."""

    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        folder = source("mini-lm")
        self.tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tok.no_padding()
        self.tok.enable_truncation(max_length=256)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.net = ort.InferenceSession(
            str(folder / "onnx/model_quantized.onnx"),
            options,
            providers=["CPUExecutionProvider"],
        )
        self.inputs = {a.name for a in self.net.get_inputs()}
        self.vector = lru_cache(maxsize=2500)(self._vector)


@lru_cache(None)
def encoder():
    return MiniLM()


def get_spec(suite, base):
    if suite == "locomo":
        spec = read(safe(base / "spec.json"))
    else:
        # Predict the old run's identity even if it has not reached this panel.
        template = safe(r.OUT / "replay/spec.json")
        require(
            digest(template) == "4ea3690ecfd40fa349f86e7261236f96abfb5a335570ca3cf7fbc283efb32d0a",
            "baseline spec drift",
        )
        spec = {**read(template), "suite": suite, "blind_history": list(r.PINS[suite])}
        if safe(base / "spec.json").is_file():
            require(spec == read(base / "spec.json"), "old spec mismatch")
    check_spec(spec)
    require(
        spec["python"] == platform.python_version()
        and all(version(k) == val for k, val in spec["versions"].items()),
        "version drift",
    )
    return spec


def get_vectors(folder, cache, local, chunks, doc, sealed, old, hid):
    # Do not pass an encoder to the legacy reader. It can never fill a legacy gap.
    own = safe(cache / "index.json").is_file()
    if not own and safe(folder / "index.json").is_file():
        vectors, info = r.index(folder, chunks, doc, local, None)
        if old:
            require(old["indices"][hid] == info, "index receipt")
        return vectors, info, "rawrag"
    require(not old and (own or not sealed), "missing index")
    require(safe(cache).is_relative_to(OUT), "wrong cache")
    if not own:
        cache.mkdir(parents=True, exist_ok=True)
    vectors, info = r.index(cache, chunks, doc, local, None if own else encoder())
    return vectors, info, "mini-lm"


def dense_pool(api, chunks, vectors, query_vector):
    require(len(query_vector) == 384 and all(map(math.isfinite, query_vector)), "query vector")
    cand = api._get_local_embedding_candidates(chunks, vectors, query_vector)
    return project([{**x["chunk"], **x} for x in cand], chunks)


def get_row(api, chunks, vectors, local, folder, cache, qid, user, query, locomo, sealed, old):
    name = sha(qid if locomo else query) + ".json"
    path = safe(folder / name)
    own = safe(cache / name)
    if not own.is_file() and path.is_file():
        rec = load_cached(path, local, qid, user, query, locomo)
        if old:
            ref = old["rows"][qid]
            expected = path.name if locomo else str(path.relative_to(folder.parent))
            require(
                ref["row"] == expected and ref["sha256"] == digest(path)
                and ref["candidates"] == len(rec["ranking"]),
                "row receipt",
            )
        pool = project(rec["ranking"], chunks)
        if not locomo:
            require(dense_pool(api, chunks, vectors, rec["embedding"]) == pool, "vector replay")
        return pool, path, "rawrag", rec
    require(not old and not locomo and (not sealed or own.exists()), "missing query")
    if not own.exists():
        own.parent.mkdir(parents=True, exist_ok=True)
        model = encoder()
        start = perf_counter()
        qv = model.vector(query).tolist()
        pool = dense_pool(api, chunks, vectors, qv)
        elapsed = perf_counter() - start
        rec = {
            "spec": local,
            "query": sha(query),
            "embedding": qv,
            "pool_sha": sha(pool),
            "new_dense_seconds": elapsed,
            "utc": r.now(),
        }
        publish(own, {"record": rec, "sha256": sha(rec)})
    rec = load_cached(own, local, qid, user, query, False)
    pool = dense_pool(api, chunks, vectors, rec["embedding"])
    require(sha(pool) == rec["pool_sha"], "own pool mismatch")
    return pool, own, "mini-lm", rec


def process(suite, api, enc, budget, verify, audit=False):
    start = perf_counter()
    dest = safe(OUT / suite)
    if not verify:
        dest.mkdir(exist_ok=True)
    sealed = verify or safe(dest / "ready.json").exists()
    locomo = suite == "locomo"
    base = v.OUT if locomo else r.OUT / suite
    spec = get_spec(suite, base)
    sig = sha(spec)
    old = None
    if suite in RECEIPTS:
        old = read(safe(base / "receipt.json"))
        require(
            digest(base / "receipt.json") == RECEIPTS[suite] and old["spec"] == sig,
            "old receipt mismatch",
        )
    else:
        publish(dest / "source-spec.json", spec, sealed)
    if locomo:
        rows = v.cases()
        data = v.bank(api, rows)
    else:
        data, rows = r.load(suite)
    ids = read(PANELS)["panels"][suite]["ids"]
    require(
        len(ids) == len(rows) == 140 and set(ids) == rows.keys()
        and (not old or set(ids) == old["rows"].keys()),
        "panel mismatch",
    )
    grouped = defaultdict(list)
    for qid in sorted(rows):
        grouped[rows[qid]["user"]].append(qid)
    contexts, evidence, histories = {}, {}, {}
    for user, qids in grouped.items():
        hid = sha(user)
        cache = safe(dest / "cache" / hid)
        vectors = None
        if locomo:
            chunks, turns = data[user]
            folder, local = base / "rows", sig
            require(len(chunks) == spec["windows"][user], "window count")
            histories[hid] = {"count": len(chunks), "chunks_sha": sha(chunks)}
        else:
            dates = {
                rows[q]["meta.query_timestamp"] for q in qids if "meta.query_timestamp" in rows[q]
            }
            chunks, turns, doc = r.build(api, r.conversation(suite, data[user], dates))
            folder, local = safe(base / hid), sha([sig, hid, doc])
            vectors, info, src = get_vectors(folder, cache, local, chunks, doc, sealed, old, hid)
            histories[hid] = {"count": len(chunks), "index": info, "source": src}
        for qid in qids:
            then = perf_counter()
            query = rows[qid]["retrieval"]
            pool, path, src, rec = get_row(
                api, chunks, vectors, local, folder, cache, qid, user, query, locomo, sealed, old
            )
            context = render(api, chunks, turns, pool)
            contexts[qid] = context
            evidence[qid] = {
                "history": hid,
                "query_sha": sha(query),
                "source": src,
                "row": str(path.relative_to(ROOT)),
                "row_sha256": digest(path),
                "pool_sha": sha(pool),
                "ranking": pool,
                "top15": [x["chunk_index"] for x in pool[:15]],
                "context_sha": sha(context),
                "cl100k": len(enc.encode_ordinary(context)),
                "o200k": len(budget.encode_ordinary(context)),
                "historical_dense_seconds": rec.get("dense_seconds"),
                "historical_rerank_seconds": rec.get("rerank_seconds"),
                "new_dense_seconds": rec.get("new_dense_seconds"),
                "prepare_seconds": perf_counter() - then,
            }
        if suite not in RECEIPTS and not sealed:
            print(
                r.now(), suite, len(contexts), "windows", len(chunks),
                "index", histories[hid]["source"], "queries", len(qids), flush=True,
            )
    require(contexts.keys() == evidence.keys() == set(ids), "coverage")
    receipt = {
        "suite": suite,
        "spec": sig,
        "plan": digest(PLAN),
        "panel": digest(PANELS),
        "policy": "dense15-v1",
        "histories": histories,
        "rows": evidence,
    }
    if (dest / "receipt.json").exists():
        saved = read(safe(dest / "receipt.json"))
        for qid, row in evidence.items():
            elapsed = saved["rows"][qid]["prepare_seconds"]
            require(math.isfinite(elapsed) and elapsed >= 0, "bad timing")
            row["prepare_seconds"] = elapsed
    publish(dest / "context.json", contexts, sealed)
    publish(dest / "receipt.json", receipt, sealed)
    ready = {
        "suite": suite,
        "n": len(contexts),
        "context_sha256": digest(dest / "context.json"),
        "receipt_sha256": digest(dest / "receipt.json"),
    }
    publish(dest / "ready.json", ready, sealed)
    print(r.now(), "verified" if sealed else "ready", ready, perf_counter() - start, flush=True)
    if audit:
        require(verify, "audit must use a sealed delivery")
        audit_dense(suite, rows, read(v.HISTORY) if locomo else data, enc)
        audit_raw(suite, base, budget)


def locomo_windows(user, row, history, enc):
    """Rebuild spans from original lines, independently of RAGAdapter."""
    header = (
        f"Conversation ID: {user}\nSpeaker A: {row['meta.speaker_a']}\n"
        f"Speaker B: {row['meta.speaker_b']}\n\n"
    )
    lines, starts, ends = [], [], []
    pos = len(header)
    for text, _, stamp in history:
        speaker, body = text.split(": ", 1)
        if " [image caption: " in body:
            body, caption = body.rsplit(" [image caption: ", 1)
            require(caption.endswith("]"), "image syntax")
            body = f"[{speaker} shared an image: {caption[:-1]}] {body}"
        line = f"[{stamp[:10]}] {speaker}: {body}"
        lines.append(line)
        starts.append(pos)
        ends.append(pos + len(line))
        pos = ends[-1] + 1
    document = header + "\n".join(lines)
    ids = enc.encode_ordinary(document)
    text, offsets = enc.decode_with_offsets(ids)
    require(text == document, "locomo token offsets")
    offsets.append(len(text))
    spans = []
    for a in range(0, len(ids), 224):
        b = min(a + 256, len(ids))
        start = bisect_right(ends, offsets[a])
        end = bisect_left(starts, offsets[b])
        require(start < end, "empty window")
        spans.append((a, b, start, end))
        if b == len(ids):
            break
    return header, lines, spans


def verify_cosine(matrix, query, pool):
    """All windows, including any outside the saved pool. Stable by source index."""
    q = np.asarray(query, dtype=np.float64)
    norms = np.linalg.norm(matrix, axis=1) * np.linalg.norm(q)
    require((norms > 0).all(), "empty embedding")
    scores = np.einsum("ij,j->i", matrix, q) / norms
    indices = np.argsort(-scores, kind="stable")[:128]
    require(indices.tolist() == [x["chunk_index"] for x in pool], "NumPy cosine order")
    saved = [x["similarity_score"] for x in pool]
    require(np.allclose(scores[indices], saved, rtol=0, atol=1e-10), "NumPy cosine values")


def audit_display(layout, pool, context):
    header, turns, spans = layout
    parts, seen = [], set()
    shown = 0
    for i, x in enumerate(pool, 1):
        idx = x["chunk_index"]
        a, b, first, end = spans[idx]
        require(
            (a, b, first, end) == (x["start_token"], x["end_token"], x["start_turn"], x["end_turn"]),
            "independent span mismatch",
        )
        if i <= 15:
            prefix = header if idx == 0 or first == 0 else ""
            parts.append(
                f"Memory {i} (chunk={idx}, similarity={x['similarity_score']:.6f}):\n"
                + prefix + "\n".join(turns[first:end])
            )
            shown += end - first
            seen.update(range(first, end))
    require(len(parts) == 15 and "\n\n".join(parts) == context, "independent rendering")
    return shown, shown - len(seen)


def ties(pool, key):
    return sum(a[key] == b[key] for a, b in zip(pool, pool[1:]))


def audit_dense(suite, rows, data, enc):
    """After sealing, independently rebuild windows, scores, ranks and all reader text."""
    from rawrag560_audit import windows

    dest = safe(OUT / suite)
    audit = safe(OUT / "audit")
    audit.mkdir(exist_ok=True)
    receipt = read(safe(dest / "receipt.json"))
    contexts = read(safe(dest / "context.json"))
    grouped = defaultdict(list)
    for qid in sorted(rows):
        grouped[rows[qid]["user"]].append(qid)
    stats, details, new_queries = Counter(), {}, {}
    lens = []
    for user, qids in grouped.items():
        hid = sha(user)
        hist = receipt["histories"][hid]
        stats["windows"] += hist["count"]
        matrix = None
        if suite == "locomo":
            layout = locomo_windows(user, rows[qids[0]], data[user], enc)
        else:
            info = hist["index"]
            dates = [
                datetime.fromisoformat(rows[q]["meta.query_timestamp"])
                for q in qids if "meta.query_timestamp" in rows[q]
            ]
            layout = windows(suite, data[user], dates, info, enc)
            local = hist["source"] == "mini-lm"
            folder = dest / "cache" if local else r.OUT / suite
            path = safe(folder / hid / "vectors.npy")
            require(digest(path) == info["vectors"], "matrix digest")
            matrix = np.load(path, allow_pickle=False).astype(np.float64)
            stats["new_indices" if local else "cached_indices"] += 1
            if local:
                stats["new_index_seconds"] += info["seconds"]
        require(len(layout[2]) == hist["count"], "independent window count")
        for qid in qids:
            row = receipt["rows"][qid]
            pool = row["ranking"]
            require(row["history"] == hid and row["query_sha"] == sha(rows[qid]["retrieval"]),
                    "wrong retrieval key")
            if matrix is not None:
                rec = read(safe(ROOT / row["row"]))["record"]
                verify_cosine(matrix, rec["embedding"], pool)
            shown, repeated = audit_display(layout, pool, contexts[qid])
            details[qid] = {
                "shown_turns": shown,
                "repeated_turns": repeated,
                "ties": ties(pool, "similarity_score"),
                "candidates": len(pool),
                "possible": hist["count"],
                "full_pool": int(hist["count"] == len(pool)),
                "cl100k": row["cl100k"],
                "o200k": row["o200k"],
            }
            stats.update(details[qid])
            lens.append(row["o200k"])
            if row["source"] == "mini-lm":
                seconds = row["new_dense_seconds"]
                require(math.isfinite(seconds) and seconds >= 0, "dense timing")
                new_queries[row["row"]] = seconds
            else:
                require(row["new_dense_seconds"] is None, "cache reported as new timing")
                stats["cached_queries"] += 1
    summary = {
        **stats,
        "n": len(rows),
        "histories": len(grouped),
        "new_distinct_queries": len(new_queries),
        "new_dense_seconds": math.fsum(new_queries.values()),
        "o200k_mean": mean(lens),
        "o200k_median": median(lens),
        "o200k_max": max(lens),
    }
    report = {
        "suite": suite,
        "ready_sha256": digest(dest / "ready.json"),
        "summary": summary,
        "rows": details,
    }
    publish(audit / (suite + ".dense.json"), report)
    print(suite, "dense audit", summary, flush=True)


def compare_deliveries(row, rec, text, budget):
    """Diagnostic only. Neither ranking can be changed at this point."""
    ranking = rec["ranking"]
    require(
        all(x["rerank_rank"] == i and math.isfinite(x["rerank_score"])
            for i, x in enumerate(ranking, 1))
        and ranking == sorted(ranking, key=lambda x: (-x["rerank_score"], x["embedding_rank"])),
        "legacy rerank tie order",
    )
    raw_ids = [x["chunk_index"] for x in ranking[:15]]
    common = len(set(row["top15"]) & set(raw_ids))
    # Hold legacy windows and order fixed to measure the metadata cost separately.
    stripped = text
    for i, x in enumerate(ranking[:15], 1):
        prefix = f"Memory {i} (chunk={x['chunk_index']}, similarity={x['similarity_score']:.6f}"
        old_header = prefix + f", rerank={x['rerank_score']}):\n"
        require(stripped.count(old_header) == 1, "legacy display mismatch")
        stripped = stripped.replace(old_header, prefix + "):\n", 1)
    return {
        "raw_top15": raw_ids,
        "intersection": common,
        "different_first": int(raw_ids[0] != row["top15"][0]),
        "rerank_ties": ties(ranking, "rerank_score"),
        "raw_o200k": len(budget.encode_ordinary(text)),
        "raw_without_rerank_o200k": len(budget.encode_ordinary(stripped)),
        "dense_o200k": row["o200k"],
        "raw_dense_seconds": rec["dense_seconds"],
        "raw_rerank_seconds": rec["rerank_seconds"],
    }


def audit_raw(suite, base, budget):
    """Check every available legacy pool. Compare top-15 only after both seals."""
    root = safe(OUT / suite)
    dense = read(safe(root / "receipt.json"))
    manifest = safe(base / "receipt.json")
    legacy = read(manifest) if manifest.is_file() else None
    locomo = suite == "locomo"
    if legacy:
        text_path = safe(base / "context.json")
        require(
            legacy["spec"] == dense["spec"] and digest(text_path) == legacy["context"],
            "legacy context digest",
        )
        contexts = read(text_path)
        require(
            contexts.keys() == dense["rows"].keys() == legacy["rows"].keys(),
            "legacy question set",
        )
    indices = {}
    if not locomo:
        for hid, hist in dense["histories"].items():
            path = safe(base / hid / "index.json")
            if not legacy and not path.is_file():
                continue
            info = read(path)
            require(
                all(info[k] == hist["index"][k] for k in ("doc", "spec", "count", "vectors"))
                and info["vectors"] == digest(safe(path.parent / "vectors.npy"))
                and (not legacy or legacy["indices"][hid] == info),
                "legacy index mismatch",
            )
            indices[hid] = info
    pairs = {}
    checked = 0
    for qid, row in dense["rows"].items():
        hid = row["history"]
        folder = base / "rows" if locomo else base / hid
        path = safe(folder / ((sha(qid) if locomo else row["query_sha"]) + ".json"))
        if not legacy and (hid not in indices or not path.is_file()):
            continue
        wrapper = read(path)
        rec = wrapper["record"]
        require(sha(rec) == wrapper["sha256"], "legacy row integrity")
        if locomo:
            require(
                rec["spec"] == dense["spec"] and rec["qid"] == qid
                and sha(rec["user"]) == hid and rec["query_sha"] == row["query_sha"],
                "legacy locomo identity",
            )
        else:
            require(
                rec["spec"] == indices[hid]["spec"] and rec["query"] == row["query_sha"]
                and rec["embedding"] == read(safe(ROOT / row["row"]))["record"]["embedding"],
                "legacy query vector mismatch",
            )
        ordered = sorted(rec["ranking"], key=lambda item: item["embedding_rank"])
        require(
            [{k: x[k] for k in FIELDS} for x in ordered] == row["ranking"],
            "legacy pool or tie mismatch",
        )
        checked += 1
        if not legacy:
            continue
        ref = legacy["rows"][qid]
        require(
            ref["row"] == (path.name if locomo else str(path.relative_to(base)))
            and ref["sha256"] == digest(path) and ref["candidates"] == len(ordered)
            and ref["context_sha"] == sha(contexts[qid]),
            "legacy receipt mismatch",
        )
        pairs[qid] = compare_deliveries(row, rec, contexts[qid], budget)
        if not locomo:
            require(ref["o200k"] == pairs[qid]["raw_o200k"], "legacy token mismatch")
    if not legacy:
        print(suite, "RAW-RAG pending; checked indices", len(indices), "pools", checked, flush=True)
        return
    require(checked == len(pairs) == 140, "comparison coverage")
    totals = Counter()
    for pair in pairs.values():
        totals.update({k: v for k, v in pair.items() if k != "raw_top15"})
    summary = {
        **totals,
        "n": checked,
        "mean_common": totals["intersection"] / checked,
        "overlap_fraction": totals["intersection"] / (15 * checked),
        "raw_index_seconds": None if locomo else sum(i["seconds"] for i in indices.values()),
    }
    report = {
        "suite": suite,
        "ready_sha256": digest(root / "ready.json"),
        "raw_receipt_sha256": digest(manifest),
        "summary": summary,
        "rows": pairs,
    }
    publish(OUT / "audit" / (suite + ".raw.json"), report)
    print(suite, "paired retrieval audit", summary, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suites", nargs="+", choices=SUITES)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="read-only replay")
    mode.add_argument("--audit", action="store_true", help="replay and save independent checks")
    args = parser.parse_args()
    os.umask(0o077)
    offline()
    verify = args.verify or args.audit
    if not verify:
        safe(OUT).mkdir(parents=True, exist_ok=True)
    with safe(OUT / "lane.lock").open("r" if verify else "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pins = {
            **v.PIN,
            HERE / "rawrag140.py": r.BASELINE,
            HERE / "rawrag560.py": "aeab397e16a12a3291db0d3cd433c90d1fa7999c6c9286a37c1e4e0e269f1978",
            PANELS: "e84a41e6d4fb5ef6a4669d35ef5b23043e6066ca1f91e80e49c3da20fb71c17d",
            PLAN: "af9b11243290fa887a4a18db323db4987250be1eabf895935c7c9a907c98c009",
        }
        if args.audit:
            pins[HERE / "rawrag560_audit.py"] = (
                "5fab32afcee0f7e4b3bbc2b2fc830213c9a8706f39b9e97c3e6bf517cc8ab557"
            )
        for p, expected in pins.items():
            require(digest(safe(p)) == expected, "drift " + p.name)
        sys.path.append(str(safe(ROOT / "codex-lab/env/lib/python3.12/site-packages")))
        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        budget = tiktoken.get_encoding("o200k_base")
        api = v.adapter(enc)
        policy = (
            api.chunk_size, api.chunk_overlap, api.embedding_top_k, api.rerank_top_k,
            api.expand_turns_on_display, api.dedup_turns_on_display,
        )
        require(policy == (256, 32, 128, 15, True, False), "policy drift")
        for suite in SUITES:
            if suite in args.suites:
                process(suite, api, enc, budget, verify, args.audit)


if __name__ == "__main__":
    main()
