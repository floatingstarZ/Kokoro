"""Independent DB reconciliation for native Mini900. No memory API or model calls."""

from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path
import argparse
import gzip
import hashlib
import math
import os
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs900_common import (
    D,
    read,
    save,
    filehash,
    encode,
    digest,
    owner,
    load_inputs,
    stamp,
)
from hs900_engine import postgres, doccheck, state
from hs900_audit import csv_out
from hs900_limits import verify_query


@contextmanager
def inspect_live():
    import psycopg2

    assert (D / "data/postmaster.pid").exists()
    db = psycopg2.connect(host=str(D), user="kokoro", dbname="postgres")
    db.set_session(readonly=True, autocommit=True)
    try:
        with db.cursor() as c:
            c.execute("show data_directory")
            assert Path(c.fetchone()[0]).resolve() == (D / "data").resolve()
            yield c
    finally:
        db.close()


def export_bytes(path, data):
    if path.exists():
        assert filehash(path) == hashlib.sha256(data).hexdigest(), path
    else:
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
    return filehash(path)


def operations(c, bank):
    # Only public evaluation payloads, sanitized engine fields. No headers/llm_info.
    c.execute(
        """select id::text as id,operation,scope,trace_id::text,span_id::text,
        provider,model,status,extract(epoch from started_at)::float as started,
        extract(epoch from ended_at)::float as ended,duration_ms,
        input_tokens,cached_tokens,output_tokens,thoughts_tokens,input,output,
        metadata->>'document_id' as document_id,metadata->'memory_ids' as memory_ids
        from llm_requests where bank_id=%s order by started_at,id""",
        (bank,),
    )
    keys = [col.name for col in c.description]
    return [dict(zip(keys, row, strict=True)) for row in c.fetchall()]


def check_single(c, row, dest, partial):
    bank = row["bank"]
    folder = D / "banks" / bank
    h = read(D / "inputs" / (bank + ".json"))
    last_index = len(h["snapshots"]) - 1
    header = read(folder / f"view-{last_index:03}" / "state.json")
    assert header["doc_hash"] == doccheck(c, bank, h["docs"])
    db = state(c, bank)
    assert digest(db) == header["state"], bank
    calls = operations(c, bank)
    usage = Counter()
    traces = defaultdict(dict)
    for r in calls:
        op = r["scope"]
        assert op in (
            "embedding_query",
            "embedding_document",
            "retain_extract_facts",
            "rerank",
        ), op
        if r["status"] != "success":
            usage["failed"] += 1
            continue
        usage[op] += 1
        if op == "retain_extract_facts":
            assert r["provider"] == "openai-codex" and r["model"] == "gpt-6-luna"
            usage["input"] += r["input_tokens"] or 0
            usage["cached"] += r["cached_tokens"] or 0
            usage["output"] += r["output_tokens"] or 0
        else:
            assert r["provider"] == "onnx"
        if r["operation"] == "recall":
            assert op not in traces[r["trace_id"]]
            traces[r["trace_id"]][op] = r
    questions = []
    for i, snap in enumerate(h["snapshots"]):
        for q in snap["queries"]:
            obj = read(folder / f"view-{i:03}" / "recall" / (q["id"] + ".json"))
            start, end = obj["started"], obj["started"] + obj["elapsed"]
            options = [
                v
                for v, ops in traces.items()
                if "embedding_query" in ops
                and start - 0.0001 <= ops["embedding_query"]["started"] <= end + 0.0001
            ]
            assert len(options) == 1, (bank, q["id"], len(options))
            trace_id = options[0]
            pair = traces.pop(trace_id)
            emb = pair["embedding_query"]
            effective = obj["data"]["trace"]["query"]["query_text"]
            verify_query(row["suite"], q, effective)
            assert emb["input"]["texts"] == [effective], (
                bank,
                q["id"],
                "embedding text",
            )
            rer = pair.get("rerank")
            scores = []
            if rer:
                assert rer["input"]["queries"] == [effective]
                scores = rer["output"]["scores"]
                assert len(scores) == len(rer["input"]["documents"]) <= 16
                visible = obj["data"]["trace"]["reranked"]
                assert len(visible) <= len(scores)
                raw = [z["score_components"]["cross_encoder_score"] for z in visible]
                assert all(
                    any(math.isclose(s, t, abs_tol=1e-5) for t in scores) for s in raw
                )
            else:
                assert not obj["data"]["trace"]["reranked"]
            questions.append(
                dict(
                    suite=row["suite"],
                    qid=q["id"],
                    bank=bank,
                    trace_id=trace_id,
                    embedding=emb["id"],
                    embedding_ms=emb["duration_ms"],
                    rerank=rer["id"] if rer else "",
                    rerank_ms=rer["duration_ms"] if rer else 0,
                    rerank_inputs=len(scores),
                )
            )
    result = {
        "bank": bank,
        "suite": row["suite"],
        "state": header["state"],
        "usage": dict(usage),
        "extra_recall_traces": len(traces),
        "n": len(questions),
        "documents": row["n"],
        "units": len(db["units"]),
        "edges": len(db["edges"]),
        "chunks": len(db["chunks"]),
    }
    if not partial:
        base = dest / bank
        base.mkdir(exist_ok=True, parents=True)
        # Keep PostgreSQL's network-order float32 pgvector values losslessly.
        c.execute(
            "select id::text, vector_send(embedding) from memory_units where bank_id=%s order by id",
            (bank,),
        )
        vectors = bytearray()
        for item, payload in c:
            assert len(payload) == 4100
            vectors.extend(uuid.UUID(item).bytes)
            vectors.extend(payload)
        assert len(vectors) == 4116 * len(db["units"])
        result["vectors"] = export_bytes(base / "vectors.bin", vectors)
        result["calls"] = export_bytes(
            base / "operations.json.gz",
            gzip.compress(encode(calls), compresslevel=2, mtime=0),
        )
    return result, questions


def reconcile(c, partial):
    manifest = load_inputs()
    dest = D / ("ops/partial" if partial else "audit/pg")
    dest.mkdir(parents=True, exist_ok=True)
    c.execute("select bank_id,last_consolidated_at from banks")
    banks = dict(c.fetchall())
    assert not any(banks.values()) and set(banks) <= {
        r["bank"] for r in manifest["banks"]
    }
    c.execute("""select count(*) from memory_units where consolidated_at is not null
       or consolidation_failed_at is not null or fact_type not in ('world','experience')""")
    assert c.fetchone()[0] == 0
    c.execute(
        "select count(*) from llm_requests where bank_id is null and scope!='verification'"
    )
    assert c.fetchone()[0] == 0
    history = []
    detail = []
    for row in manifest["banks"]:
        if partial and not (D / "banks" / row["bank"] / "complete.json").exists():
            continue
        item, questions = check_single(c, row, dest, partial)
        history.append(item)
        detail.extend(questions)
    if not partial:
        assert (
            len(banks) == len(history) == len(manifest["banks"]) and len(detail) == 900
        )
    out = dict(
        histories=history,
        completed=len(history),
        questions=len(detail),
        observations=0,
        manifest=manifest["summary"],
        operations=sum((Counter(x["usage"]) for x in history), Counter()),
    )
    if detail:
        csv_out(dest / "local-models.csv", detail, update=partial)
        out["local_models"] = filehash(dest / "local-models.csv")
    save(dest / "pg.json", out, update=partial)
    print(
        stamp(),
        "PG verified",
        len(history),
        "histories",
        len(detail),
        "traces",
        out["operations"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--partial", action="store_true")
    opts = p.parse_args()
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(
        HOME=str(D),
        PATH="/opt/homebrew/bin:/usr/bin:/bin",
        LANG="en_US.UTF-8",
        TZ="UTC",
    )
    if opts.partial:
        with inspect_live() as cursor:
            reconcile(cursor, True)
    else:
        with owner():
            assert (D / "ops/native-complete.json").is_file()
            with postgres() as cursor:
                reconcile(cursor, False)
