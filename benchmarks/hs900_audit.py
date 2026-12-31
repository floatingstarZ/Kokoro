"""Rebuild the native provenance ledger offline, without using retrieval scores or answers as inputs."""

import argparse
import csv
import gzip
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from hs900_limits import verify_query
from hs900_common import (
    B,
    D,
    HERE,
    TOTAL,
    digest,
    filehash,
    read,
    save,
    load_inputs,
    stamp,
)

LANES = ("semantic", "bm25", "graph", "temporal")


def utc(value):
    z = datetime.fromisoformat(value)
    return z if z.tzinfo else z.replace(tzinfo=timezone.utc)


def csv_out(path, rows, update=False):
    import io

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    data = buf.getvalue().encode()
    if path.exists() and not update:
        assert path.read_bytes() == data, path
    else:
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)


def check_assets():
    proto = read(D / "ops/protocol.json")
    assets = proto["assets"]
    rerank = read(HERE / "extensions.lock.json")["rerank"]
    assert rerank["repo"] == "onnx-community/bge-reranker-v2-m3-ONNX"
    for src, dst in (
        ("onnx/model_quantized.onnx", "model.onnx"),
        ("tokenizer.json", "tokenizer.json"),
    ):
        assert assets["reranker/" + dst] == rerank["files"][src]
    assert (
        assets["bge-m3/model_quantized.onnx"]
        == "0826f8c1ab9edf1801db86c61919d4d108e8bfc0b809ec823ad366882ff0b77d"
    )
    assert proto["hindsight"] == "1.4.1" and proto["config"] == read(
        B / "hs-case/config.json"
    )
    assert proto["config"]["RETAIN_EXTRACTION_MODE"] == "concise"
    assert proto["config"]["ENABLE_AUTO_CONSOLIDATION"] == "false"
    for path in sorted((D / "ops").glob("engine-*/start.json")):
        launch = read(path)
        conf = launch["effective"].copy()
        assert 1 <= conf["LLM_MAX_CONCURRENT"] <= 11
        conf["LLM_MAX_CONCURRENT"] = 4
        assert conf == proto["config"] and launch["protocol"] == digest(proto)
        for name, expected in launch["hashes"].items():
            if name.startswith("benchmarks/hs900_"):
                assert filehash(path.parent / Path(name).name) == expected
    return digest(proto)


def check_question(s, bank, view, snap, q, units, path):
    obj = read(path)
    expected = dict(
        bank=bank,
        query=q["retrieval"],
        question_date=q["meta"].get("query_timestamp"),
        prefix=snap["prefix"],
        enable_trace=True,
        max_tokens=4096,
        budget="MID",
        prefer_observations=None,
        include_chunks=False,
    )
    assert obj["request"] == expected and obj["elapsed"] > 0
    data = obj["data"]
    assert not any(
        data.get(k) for k in ("chunks", "documents", "source_facts", "entities")
    )
    trace = data["trace"]
    meta = trace["query"]
    assert meta["max_tokens"] == 4096
    query_limit = verify_query(s, q, meta["query_text"])
    assert meta["budget"] == 300 and len(meta["query_embedding"]) == 1024
    if expected["question_date"]:
        assert utc(expected["question_date"]) == utc(meta["timestamp"])
    channels = defaultdict(dict)
    present = set()
    for arm in trace["retrieval_results"]:
        lane = arm["method_name"]
        assert lane in LANES
        present.add(lane)
        for hit in arm["results"]:
            node = hit["node_id"]
            assert node in units and units[node][4] == arm["fact_type"]
            assert (
                lane not in channels[node]
                and hit["rank"] >= 1
                and math.isfinite(hit["score"])
            )
            channels[node][lane] = hit["rank"]
    merged = {}
    ranks = defaultdict(list)
    for row in trace["rrf_merged"]:
        node = row["node_id"]
        assert node not in merged and node in units
        source = {k.removesuffix("_rank"): v for k, v in row["source_ranks"].items()}
        assert source.keys() == channels[node].keys(), (
            q["id"],
            node,
            source,
            channels[node],
        )
        assert math.isclose(
            row["rrf_score"], sum(1 / (60 + v) for v in source.values()), abs_tol=1e-9
        )
        for name, r in source.items():
            ranks[name].append(r)
        merged[node] = row["final_rrf_rank"]
    assert set(merged) == set(channels)
    assert sorted(merged.values()) == list(range(1, len(merged) + 1))
    for name, rr in ranks.items():
        assert sorted(rr) == list(range(1, len(rr) + 1)), (q["id"], name)
    rerank = trace["reranked"]
    assert len(rerank) <= 16
    assert not rerank or trace["reranker_provider"] == "onnx"
    for z in rerank:
        assert z["rrf_rank"] == merged[z["node_id"]] <= 16
        assert math.isfinite(z["rerank_score"])
    ids = [r["id"] for r in data["results"]]
    assert len(ids) == len(set(ids))
    assert [r["id"] for r in trace["final_results"]] == ids
    delivery = [z["node_id"] for z in rerank]
    assert all(i in delivery for i in ids)
    for r in data["results"]:
        u = units[r["id"]]
        assert u[1] == r["document_id"] and u[3] == r["text"] and u[4] == r["fact_type"]
    return dict(
        suite=s,
        qid=q["id"],
        bank=bank,
        view=view,
        through=snap["through"],
        docs=snap["n"],
        prefix=snap["prefix"],
        date=expected["question_date"],
        trace_date=meta["timestamp"],
        **{lane: len(ranks[lane]) if lane in present else None for lane in LANES},
        fused=len(merged),
        reranked=len(rerank),
        final=len(ids),
        observations=0,
        original_query_tokens=query_limit["original_tokens"],
        effective_query_chars=query_limit["effective_chars"],
        query_truncated=query_limit["truncated"],
        elapsed=obj["elapsed"],
        recall_sha=filehash(path),
        selected=digest(ids),
    )


def check_bank(row, partial):
    bank = row["bank"]
    h = read(D / "inputs" / (bank + ".json"))
    assert h["bank"] == bank and h["suite"] == row["suite"]
    docs = h["docs"]
    assert all(set(d) == {"document_id", "event_date", "content"} for d in docs)
    root = D / "banks" / bank
    start = 0
    known = set()
    views = []
    questions = []
    batches = []
    prior_stop = 0
    for i, snap in enumerate(h["snapshots"]):
        base = root / f"view-{i:03}"
        if partial and not (base / "complete.json").exists():
            break
        stop = snap["n"]
        assert start < stop and digest(docs[:stop]) == snap["prefix"]
        assert read(base / "queries.json") == dict(
            n=stop,
            through=snap["through"],
            prefix=snap["prefix"],
            ids=[q["id"] for q in snap["queries"]],
        )
        for f in sorted((root / "retain").glob("*.json")):
            a, b = map(int, f.stem.split("-"))
            if a < start or b > stop:
                continue
            assert a == start and a < b <= min(a + 8, stop)
            w = read(f)
            assert (
                w["bank"] == bank
                and w["start"] == a
                and w["end"] == b
                and w["documents"] == digest(docs[a:b])
            )
            assert w["started"] >= prior_stop
            assert w["scope"].split("/")[:2] == [bank, f.stem]
            path = root / "attempts" / w["scope"].split("/")[-1]
            assert read(path / "response.json") == w
            assert all(w[k] == v for k, v in read(path / "request.json").items())
            assert len(w["ids"]) == b - a
            known.update(v for part in w["ids"] for v in part)
            batches.append(
                dict(
                    suite=row["suite"],
                    bank=bank,
                    view=i,
                    start=a,
                    end=b,
                    scope=w["scope"],
                    seconds=w["elapsed"],
                    input=w["usage"]["input_tokens"],
                    output=w["usage"]["output_tokens"],
                    cached=w["usage"].get("cached_tokens", 0),
                    units=sum(map(len, w["ids"])),
                    sha=filehash(f),
                )
            )
            start = b
        assert start == stop
        header = read(base / "state.json")
        done = read(base / "complete.json")
        tables = base / "tables.json.gz"
        assert filehash(tables) == header["file"]
        obj = json.loads(gzip.decompress(tables.read_bytes()))
        assert header["doc_hash"] == digest(
            {d["document_id"]: d["content"] for d in docs[:stop]}
        )
        assert header["observations"] == 0 and header["documents"] == stop
        assert (
            done["state"] == header["state"] == digest(obj)
            and done["prefix"] == snap["prefix"]
        )
        assert header["objects"] == {k: len(v) for k, v in obj.items()}
        doc_ids = {d["document_id"] for d in docs[:stop]}
        chunks = {c[1]: c[0] for c in obj["chunks"]}
        units = {v[0]: v for v in obj["units"]}
        assert set(units) == known, (
            bank,
            i,
            "unit id mismatch",
            len(set(units) ^ known),
        )
        assert all(
            v[1] in doc_ids
            and v[4] in ("world", "experience")
            and v[-1] == 1024
            and chunks.get(v[2]) == v[1]
            for v in units.values()
        )
        entities = {v[0] for v in obj["entities"]}
        assert all(m in units and e in entities for m, e in obj["members"])
        assert all(src in units and dst in units for src, dst, *_ in obj["edges"])
        calls = read(base / "llm.json")
        assert all(x[1] not in ("reflect", "consolidate", "observation") for x in calls)
        extracts = [x for x in calls if x[1] == "retain_extract_facts"]
        assert all(x[2:4] == ["openai-codex", "gpt-6-luna"] for x in extracts)
        views.append(
            dict(
                suite=row["suite"],
                bank=bank,
                index=i,
                through=snap["through"],
                docs=stop,
                prefix=snap["prefix"],
                questions=len(snap["queries"]),
                **header["objects"],
                facts_world=header["facts"].get("world", 0),
                facts_experience=header["facts"].get("experience", 0),
                observations=0,
                extracts_cumulative=len(extracts),
                snapshot=header["state"],
            )
        )
        assert set(done["recall"]) == {q["id"] for q in snap["queries"]}
        for q in snap["queries"]:
            target = base / "recall" / (q["id"] + ".json")
            result = check_question(row["suite"], bank, i, snap, q, units, target)
            assert result["recall_sha"] == done["recall"][q["id"]]
            questions.append(result)
            t = read(target)
            prior_stop = max(prior_stop, t["started"] + t["elapsed"] - 0.001)
    if not partial:
        assert start == len(docs) and read(root / "complete.json") == dict(
            input=row["sha"], views=len(views), ids=row["ids"]
        )
    return views, questions, batches


def verify_native(partial=False):
    manifest = load_inputs()
    protocol = check_assets()
    views, questions, batches = [], [], []
    for row in manifest["banks"]:
        part = check_bank(row, partial)
        for target, extra in zip((views, questions, batches), part):
            target.extend(extra)
    assert len({r["scope"] for r in batches}) == len(batches)
    count = Counter(q["suite"] for q in questions)
    assert len({(q["suite"], q["qid"]) for q in questions}) == len(questions)
    n = sum(r["end"] - r["start"] for r in batches)
    if not partial:
        assert count == TOTAL and n == sum(r["n"] for r in manifest["banks"])
        assert read(D / "ops/native-complete.json")["manifest"] == manifest["summary"]
    dest = D / ("ops/partial" if partial else "audit/native")
    dest.mkdir(parents=True, exist_ok=True)
    ledgers = {}
    for name, records in (
        ("queries", questions),
        ("views", views),
        ("batches", batches),
    ):
        if records:
            out = dest / (name + ".csv")
            csv_out(out, records, update=partial)
            ledgers[name] = filehash(out)
    result = dict(
        manifest=manifest["summary"],
        protocol=protocol,
        ledgers=ledgers,
        documents=n,
        counts=count,
        views=len(views),
        empty=sum(not q["final"] for q in questions),
        query_limit_sha=filehash(D / "audit/query-limits.json"),
        truncated_queries=[r["qid"] for r in questions if r["query_truncated"]],
        lanes={
            k: dict(
                active=sum(q[k] is not None for q in questions),
                hits=sum(q[k] or 0 for q in questions),
                nonempty=sum(bool(q[k]) for q in questions),
            )
            for k in LANES
        },
    )
    save(dest / "native.json", result, update=partial)
    print(
        stamp(),
        "verified native views",
        len(views),
        "questions",
        dict(count),
        "documents",
        n,
        "empty",
        result["empty"],
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--partial", action="store_true")
    verify_native(p.parse_args().partial)
