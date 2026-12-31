"""Validate the public single-case evidence chain and embed a portable, allow-listed view."""

from collections import Counter, defaultdict
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / ".kokoro/benchmarks/hs-case"
ASSET = ROOT / "benchmarks/leaderboard/references.js"
QID = "4dfccbf8"


def read(file):
    return json.loads((LAB / file).read_bytes())


def digest(file):
    return hashlib.sha256((LAB / file).read_bytes()).hexdigest()


def graph_view(t, idx, unit):
    # Hindsight 1.4.1 pg/recall.py and pg/link_expansion.py. The bank is
    # smaller than both the per-entity cap (200) and retrieval budget (300).
    assert len(unit) < 200
    groups = defaultdict(set)
    for a, b in t["members"]:
        groups[idx[a]].add(b)
    names = dict(t["entities"])
    assert len(set(names.values())) == len(names)
    seeds = {}
    expansions = {}
    for kind in ("world", "experience", "observation"):
        dense = sorted(
            (f["arms"]["semantic"]["local"], i)
            for i, f in unit.items()
            if f["kind"] == kind and "semantic" in f["arms"] and f["arms"]["semantic"]["score"] >= 0.3
        )
        source = seeds[kind] = [i for _, i in dense[:20]]
        for i, f in unit.items():
            if f["kind"] != kind or i in source:
                continue
            shared = [
                [names[k], [j for j in source if k in groups[j]]]
                for k in sorted(groups[i])
                if any(k in groups[j] for j in source)
            ]
            neighbors = sorted(
                {
                    (j, weight)
                    for a, b, key, weight in t["edges"]
                    if key == "semantic"
                    for j, z in [(idx[a], idx[b]), (idx[b], idx[a])]
                    if z == i and j in source
                }
            )
            term = math.tanh(0.5 * len(shared))
            weight = max((w for _, w in neighbors), default=0)
            if term + weight:
                assert math.isclose(term + weight, f["arms"]["graph"]["score"], abs_tol=1e-8), (
                    i,
                    term,
                    weight,
                    f["arms"]["graph"],
                )
                expansions[i] = dict(shared=shared, neighbors=neighbors, entityScore=term, weight=weight)
    assert set(expansions) == {i for i, f in unit.items() if "graph" in f["arms"]}
    assert 112 in seeds["world"] and 10 in seeds["world"]
    return dict(seeds=seeds, expanded=expansions)


def build():
    s = read("source.json")
    t = read("tables.json")
    rec = read("recall.json")
    r = rec["data"]
    tr = r["trace"]
    assert s["ref"]["oid"] == "afef2a9c4b448b9b67342bf1102232332c1b10e0"
    assert s["query"] == tr["query"]["query_text"]
    assert s["date"][:10] == tr["query"]["timestamp"][:10] == "2023-04-01"
    assert s["ref"]["sha256"] == "429c949738911ad887e89756d68b40da66c81c82367ca6c59f66ef746b5c1a13"
    assert read("reader-request.json")["model"] == "gpt-6-luna"
    assert read("judge-request.json")["model"] == "gpt-6.1-sol"
    config = read("config.json")
    assert config["LLM_MODEL"] == "gpt-6-luna" and config["LLM_REASONING_EFFORT"] == "low"
    assert config["EMBEDDINGS_ONNX_MODEL_ID"] == "BAAI/bge-m3"
    assert config["RERANKER_MAX_CANDIDATES"] == 16 and config["RERANKER_ONNX_MAX_TOKENS"] == 192
    assert config["RETAIN_CHUNK_SIZE"] == 24000 and config["RETAIN_EXTRACTION_MODE"] == "concise"
    assert config["ENABLE_AUTO_CONSOLIDATION"] == "false"
    assert tr["query"]["max_tokens"] == 4096
    assert len(t["units"]) == 121 and len(t["edges"]) == 2081
    idx = {v[0]: i for i, v in enumerate(t["units"], 1)}
    assert len(idx) == len(t["units"])
    members = defaultdict(list)
    entities = dict(t["entities"])
    for a, b in t["members"]:
        members[a].append(entities[b])
    sessions = []
    writes = sorted(LAB.glob("write-*.json"))
    ids = [batch for file in writes for batch in read(file.name)["ids"]]
    assert len(ids) == len(s["docs"]) == 43 and set(idx) == {x for batch in ids for x in batch}
    excerpts = []
    for i, (doc, keys) in enumerate(zip(s["docs"], ids, strict=True), 1):
        turns = json.loads(doc["content"])
        assert all(t["units"][idx[k] - 1][1] == f"S{i:02}" for k in keys)
        sessions.append(
            [
                doc["timestamp"][:10],
                len(turns),
                sum(1 for d, _, _ in t["chunks"] if d == f"S{i:02}"),
                len(keys),
            ]
        )
        for j, turn in enumerate(turns, 1):
            if turn["role"] == "user" and "Rachel" in turn["content"]:
                excerpts.append([i, j, turn["content"]])
    assert sum(a[1] for a in sessions) == 455
    unit = {}
    for key, sid, chunk, text, kind, at, start, end, dim, vector in t["units"]:
        assert dim == 1024 and chunk.startswith("longmem-one_" + sid)
        unit[idx[key]] = dict(
            id=key,
            s=int(sid[1:]),
            kind=kind,
            text=text,
            at=at,
            start=start,
            end=end,
            entities=sorted(members[key]),
            chunk=chunk,
            vec=vector.rsplit(",", 1)[0],
            arms={},
        )
    edges = [[idx[a], idx[b], k[0], round(w, 6)] for a, b, k, w in t["edges"]]
    assert set(k for _, _, k, _ in t["edges"]) == {"semantic", "temporal"}
    lanes = ["semantic", "bm25", "graph", "temporal"]
    constraints = set()
    for item in tr["retrieval_results"]:
        lane = item["method_name"]
        if lane == "temporal":
            constraints.add(tuple(item["metadata"]["constraint"][k] for k in ("start", "end")))
        for x in item["results"]:
            f = unit[idx[x["node_id"]]]
            assert lane not in f["arms"] and f["kind"] == item["fact_type"]
            f["arms"][lane] = dict(local=x["rank"], score=x["score"])
    assert len(constraints) == 1
    for x in tr["rrf_merged"]:
        f = unit[idx[x["node_id"]]]
        ranks = {k.removesuffix("_rank"): v for k, v in x["source_ranks"].items()}
        assert f["arms"].keys() == ranks.keys() and math.isclose(
            x["rrf_score"], sum(1 / (60 + v) for v in ranks.values())
        )
        for k, v in ranks.items():
            f["arms"][k]["rank"] = v
        f.update(rrf=x["final_rrf_rank"], fusion=x["rrf_score"])
    assert sorted(f["rrf"] for f in unit.values()) == list(range(1, 122))
    for lane in lanes:
        ranks = sorted(f["arms"][lane]["rank"] for f in unit.values() if lane in f["arms"])
        assert ranks == list(range(1, len(ranks) + 1))
    for z in tr["reranked"]:
        f = unit[idx[z["node_id"]]]
        assert f["rrf"] == z["rrf_rank"] <= 16
        f.update(rerank=z["rerank_rank"], scores=z["score_components"])
    ctx = read("context.json")
    assert ctx["ids"] == [u["id"] for u in r["results"]] == [z["node_id"] for z in tr["reranked"]]
    for n, k in enumerate(ctx["ids"], 1):
        assert unit[idx[k]]["text"] in ctx["text"]
        unit[idx[k]]["final"] = n
    assert ctx["text"] in read("reader-request.json")["prompt"]
    reflect = read("reflect.json")
    ref = reflect["data"]
    tools = []
    for tool in ref["tool_trace"]:
        out = tool["output"]
        tools.append(
            dict(
                name=tool["tool"],
                query=out["query"],
                ms=tool["duration_ms"],
                hits=[idx[y["id"]] for y in out.get("memories", [])],
                chunks=len(out.get("chunks", {})),
                obs=out.get("count"),
            )
        )
    judge = read("judge-response.json")
    reader = read("reader-response.json")
    gold = read("../mini700/long/gold.json")[QID]["answers"][0]
    assert (
        gold in read("judge-request.json")["prompt"]
        and reader["output"]["answer"] in read("judge-request.json")["prompt"]
    )
    for name, obj in [("judge", judge), ("reader", reader)]:
        for k, v in obj["frames"].items():
            assert digest(f"raw/{name}/{obj['n']}/{k}.json") == v
    ret = [z for z in t["calls"] if z[1] == "retain_extract_facts"]
    assert len(ret) == 43 and all(x[3:5] == ["gpt-6-luna", "success"] for x in ret)
    initial = read("merged.json")
    merged = read("merged-final.json")
    assert len(initial["observations"]) == 146 and merged["coverage"] == [121, 121, 0]
    obs = [[text, [idx[i] for i in sources]] for key, text, sources in merged["observations"]]
    phases = tr["summary"]["phase_metrics"]
    assert (
        idx[r["results"][0]["id"]] == 112
        and idx[r["results"][1]["id"]] == 10
        and idx[r["results"][8]["id"]] == 113
    )
    graph = graph_view(t, idx, unit)
    assert tr["query"]["budget"] == 300 and len(tr["query"]["query_embedding"]) == 1024
    assert len(entities) == 303 and len(t["members"]) == 525 and len(t["chunks"]) == 36
    assert len(writes) == 6 and sum(1 for x in sessions if not x[3]) == 7
    assert Counter(x["kind"] for x in unit.values()) == dict(world=108, experience=13)
    assert Counter(k for _, _, k, _ in edges) == dict(t=1831, s=250)
    assert sum(a == b and k == "s" for a, b, k, w in edges) == 121
    assert [112, 50, "s", 0.760238] in edges and [112, 113, "t", 1.0] in edges
    assert all("Rachel" in unit[i]["entities"] for i in [10, 112])
    assert unit[112]["s"] == unit[113]["s"] == 39 and sessions[38][0] == "2023-02-01"
    assert Counter(k for f in unit.values() for k in f["arms"]) == dict(
        semantic=118, bm25=12, graph=84, temporal=71
    )
    assert [unit[112]["arms"][k]["rank"] for k in ["semantic", "bm25", "temporal"]] == [2, 1, 1]
    assert unit[10]["arms"]["semantic"]["rank"] == unit[113]["arms"]["graph"]["rank"] == 1
    assert unit[112]["rrf"] == 1 and unit[10]["rrf"] == 14 and len(ctx["ids"]) == 16
    assert next(iter(constraints)) == ("2023-02-01T00:00:00", "2023-02-28T23:59:59.999999")
    assert judge["output"]["correct"] and len(obs) == 178 and merged["stats"]["created"] == 0
    assert len({i for _, src in obs for i in src}) == 121
    assert 112 in obs[160][1] and 10 in obs[26][1]
    return dict(
        id=QID,
        graph=graph,
        readerPrompt=read("reader-request.json")["prompt"],
        judgePrompt=read("judge-request.json")["prompt"],
        query=s["query"],
        date=s["date"][:10],
        gold=gold,
        sessions=sessions,
        excerpts=excerpts,
        facts=unit,
        edges=edges,
        entities=len(entities),
        members=len(t["members"]),
        chunks=len(t["chunks"]),
        retainSec=sum(read(file.name)["elapsed"] for file in writes),
        input=sum(z[6] for z in ret),
        output=sum(z[7] for z in ret),
        range=next(iter(constraints)),
        seconds=rec["elapsed"],
        timings=[[z["phase_name"], z["duration_seconds"]] for z in phases],
        filter=next(z["details"] for z in phases if z["phase_name"] == "token_filtering"),
        context=ctx["text"],
        tokens=ctx["tokens"],
        answer=reader["output"]["answer"],
        judge=judge["output"],
        readerTime=reader["seconds"],
        judgeTime=judge["seconds"],
        reflect=ref["text"],
        tools=tools,
        refTime=reflect["elapsed"],
        merge=merged["stats"],
        coverage=merged["coverage"],
        observations=obs,
        proof={
            p.name: digest(p.name)
            for p in sorted(
                [
                    LAB / x
                    for x in (
                        "source.json",
                        "config.json",
                        "tables.json",
                        "recall.json",
                        "reflect.json",
                        "merged.json",
                        "merged-final.json",
                        "context.json",
                        "reader-request.json",
                        "reader-response.json",
                        "judge-request.json",
                        "judge-response.json",
                    )
                ]
                + writes
            )
        },
    )


def main():
    case = build()
    payload = json.dumps(case, ensure_ascii=False)
    assert not any(p in payload for p in ("/Users/", "Bearer ", "api_key", "CODEX_HOME"))
    txt = ASSET.read_text()
    assert txt.startswith("const CITATIONS = ") and txt.endswith(";\n")
    obj = json.loads(txt[18:-2])
    if "--write" in sys.argv:
        obj.pop("hindsightCase", None)
        body = json.dumps(obj, ensure_ascii=False, indent=2)
        casejson = json.dumps(case, ensure_ascii=False, separators=(",", ":"))
        temp = ASSET.with_suffix(".case.tmp")
        temp.write_text("const CITATIONS = " + body[:-2] + ',\n  "hindsightCase": ' + casejson + "\n};\n")
        if ASSET.read_text() != txt:
            temp.unlink()
            raise RuntimeError("References changed during export")
        temp.replace(ASSET)
    assert json.loads(ASSET.read_text()[18:-2])["hindsightCase"] == json.loads(json.dumps(case))
    print(
        "Verified Retain, entities, links, four ranks, fusion, rerank, prompt, reader/judge receipts and observations."
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run verification without -O")
    main()
