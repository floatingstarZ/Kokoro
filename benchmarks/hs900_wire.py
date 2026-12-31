"""Verify every native HTTP receipt and source fragment. No model or network access."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs900_common import D, TOTAL, read, filehash, digest, load_inputs, save, sha, stamp
from hs900_audit import csv_out, check_assets


def splitting():
    # Import only the native splitter. No model, database or authentication.
    os.environ.clear()
    os.environ.update(
        HOME=str(D),
        LANG="en_US.UTF-8",
        PATH="/opt/homebrew/bin:/usr/bin:/bin",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        HF_HUB_DISABLE_TELEMETRY="1",
    )
    reference = read(D / "ops/reference-config.json")
    os.environ.update(
        {
            "HINDSIGHT_API_" + k: str(v)
            for k, v in reference.items()
            if k.startswith(("RERANKER_", "EMBEDDINGS_", "RETAIN_"))
        }
    )
    from hindsight_api.engine.retain.fact_extraction import chunk_text

    return lambda text: chunk_text(
        text, 24000, structured_chunk_size=None, max_attachments_per_chunk=8
    )


def source_map(docs, split):
    out = defaultdict(list)
    for d in docs:
        for index, chunk in enumerate(split(d["content"])):
            date = d["event_date"]
            if date:
                ts = datetime.fromisoformat(date)
                date = (
                    ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
                ).isoformat()
            out[sha(chunk.encode())].append((d["document_id"], index, date))
    return out


def piece(req):
    assert req["input"][-1]["role"] == "user"
    prompt = req["input"][-1]["content"]
    start, sep, tail = prompt.partition("\nContent:\n")
    body, sep2, end = tail.rpartition(
        "\n\nWrite each fact in the language the Content above is written in."
    )
    if not (sep and sep2 and body and not end):
        return None, None
    return sha(body.encode()), start


def raw_receipt(f, stream):
    rec = read(f)
    folder = f.parent
    start = read(folder / "start.json")
    assert all(rec[k] == v for k, v in start.items())
    request = read(folder / "request.json")
    assert (
        filehash(folder / "request.json") == rec["request"]
        and digest(request) == rec["body"]
    )
    assert request["model"] == "gpt-6-luna" and request["reasoning"] == {
        "effort": "low"
    }
    assert not request["store"] and request["stream"]
    assert set(request) <= {
        "model",
        "instructions",
        "input",
        "reasoning",
        "store",
        "stream",
        "text",
        "prompt_cache_key",
    }
    assert rec["scope"] == str(folder.parent.relative_to(D / "raw"))
    assert 1 <= rec["concurrent"] <= rec["peak"] <= 11 and rec["end"] > rec["start"]
    usage = rec.get("usage") or {}
    if "error" not in rec:
        assert rec["http"] == 200
        text = (folder / "response.txt").read_bytes()
        assert sha(text) == rec["response"]
        if stream:
            deltas = []
            done = []
            for line in (folder / "visible.sse").read_bytes().splitlines():
                assert line.startswith(b"data:")
                ev = json.loads(line[5:])
                kind = ev["type"]
                if kind == "response.output_text.done":
                    done.append(ev["text"])
                elif kind in ("response.output_text.delta", "response.text.delta"):
                    deltas.append(ev["delta"])
                else:
                    assert kind == "response.refusal.done"
            assert "".join(deltas).encode() == text
            if done:
                assert "".join(done).encode() == text
    return request, dict(
        scope=rec["scope"],
        attempt=folder.name,
        start=rec["start"],
        end=rec["end"],
        seconds=rec["elapsed"],
        active=rec["concurrent"],
        status=rec.get("error", "ok"),
        http=rec.get("http"),
        completion=rec.get("completion"),
        model=rec.get("model"),
        input=usage.get("input_tokens"),
        cached=(usage.get("input_tokens_details") or {}).get("cached_tokens"),
        output=usage.get("output_tokens"),
        reasoning=(usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
        request=rec["request"],
        response=rec.get("response"),
        receipt=filehash(f),
        sse=filehash(folder / "visible.sse")
        if (folder / "visible.sse").exists()
        else None,
    )


def audit(partial=False, stream=True):
    manifest = load_inputs()
    protocol = check_assets()
    split = splitting()
    counts = Counter()
    planned = Counter()
    names = {row["bank"]: row for row in manifest["banks"]}
    detail = []
    anomalies = []
    coverage = Counter()
    seen = set()
    for bank, row in names.items():
        h = read(D / "inputs" / (bank + ".json"))
        s = row["suite"]
        maps = [source_map([d], split) for d in h["docs"]]
        planned[s] += sum(len(values) for m in maps for values in m.values())
        root = D / "banks" / bank
        for file in sorted((root / "retain").glob("*.json")):
            batch = read(file)
            scope = batch["scope"]
            assert scope not in seen
            seen.add(scope)
            expected = defaultdict(list)
            for m in maps[batch["start"] : batch["end"]]:
                for k, v in m.items():
                    expected[k].extend(v)
            found = Counter()
            usage = Counter()
            for f in sorted((D / "raw" / scope).glob("*/receipt.json")):
                req, r = raw_receipt(f, stream)
                k, header = piece(req)
                sources = expected.get(k, [])
                ok = r["status"] == "ok"
                if ok:
                    found[k] += 1
                    usage.update(
                        {
                            k: r[k] or 0
                            for k in ("input", "cached", "output", "reasoning")
                        }
                    )
                if not sources:
                    anomalies.append(
                        dict(
                            kind="origin", scope=scope, fragment=k, attempt=r["attempt"]
                        )
                    )
                elif not any(
                    (t and t in header) or (not t and "Event Date: Unknown" in header)
                    for _, _, t in sources
                ):
                    anomalies.append(
                        dict(kind="date", scope=scope, attempt=r["attempt"])
                    )
                detail.append(
                    dict(
                        suite=s,
                        bank=bank,
                        docs="|".join(f"{a}#{b}" for a, b, _ in sources),
                        piece=k,
                        **r,
                    )
                )
                counts[s] += int(ok)
            missing = sum(max(0, len(v) - found[k]) for k, v in expected.items())
            coverage["expected"] += sum(map(len, expected.values()))
            coverage["missing"] += missing
            if missing:
                anomalies.append(dict(kind="missing", scope=scope, n=missing))
            u = batch["usage"]
            cmp = (
                u["input_tokens"],
                u.get("cached_tokens", 0),
                u["output_tokens"] + u.get("thoughts_tokens", 0),
            )
            if cmp != (usage["input"], usage["cached"], usage["output"]):
                anomalies.append(
                    dict(kind="token_delta", scope=scope, native=cmp, wire=usage)
                )
    for f in sorted((D / "raw").glob("initialize/*/receipt.json")):
        req, r = raw_receipt(f, stream)
        assert req["input"][-1]["content"] == "Say 'ok'"
        detail.append(dict(suite="initialize", bank="", docs="", piece=None, **r))
    if not partial:
        for r in sorted((D / "raw").glob("h9-*/*/*")):
            scope = str(r.relative_to(D / "raw"))
            if scope in seen:
                continue
            bank = scope.split("/")[0]
            for f in sorted(r.glob("*/receipt.json")):
                _, rec = raw_receipt(f, stream)
                detail.append(
                    dict(
                        suite=names[bank]["suite"],
                        bank=bank,
                        docs="uncommitted",
                        piece=None,
                        **rec,
                    )
                )
                anomalies.append(
                    dict(kind="uncommitted", scope=scope, attempt=rec["attempt"])
                )
        assert len(detail) == len(list((D / "raw").rglob("receipt.json")))
        completed = {r["attempt"] for r in detail}
        for f in (D / "raw").rglob("request.json"):
            if f.parent.name not in completed:
                anomalies.append(
                    dict(
                        kind="interrupted",
                        scope=str(f.parent.relative_to(D / "raw")),
                        request=filehash(f),
                    )
                )
    detail.sort(key=lambda r: (r["start"], r["attempt"]))
    peak = active = 0
    for _, diff in sorted(
        [(r[k], d) for r in detail for k, d in (("start", 1), ("end", -1))]
    ):
        active += diff
        peak = max(active, peak)
    assert active == 0 and peak <= 11
    by_suite = {}
    for s in list(TOTAL) + ["initialize"]:
        subset = [r for r in detail if r["suite"] == s]
        by_suite[s] = dict(
            n=len(subset),
            failed=sum(r["status"] != "ok" for r in subset),
            no_usage=sum(r["input"] is None for r in subset),
            **{
                k: sum(r[k] or 0 for r in subset)
                for k in ("input", "output", "cached", "reasoning", "seconds")
            },
        )
    dest = D / ("ops/partial" if partial else "audit/native")
    dest.mkdir(exist_ok=True, parents=True)
    result = dict(
        manifest=manifest["summary"],
        protocol=protocol,
        planned=planned,
        planned_total=sum(planned.values()),
        successful=counts,
        peak=peak,
        coverage=coverage,
        anomalies=anomalies,
        sse=stream,
        by_suite=by_suite,
    )
    if detail:
        csv_out(dest / "http.csv", detail, update=partial)
        result["ledger"] = filehash(dest / "http.csv")
    save(dest / "http.json", result, update=partial)
    print(
        stamp(),
        "planned",
        sum(planned.values()),
        dict(planned),
        "verified",
        len(detail),
        "peak",
        peak,
        "coverage",
        coverage,
        "issues",
        Counter(a["kind"] for a in anomalies),
    )


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("--partial", action="store_true")
    options.add_argument("--fast", action="store_true")
    args = options.parse_args()
    assert args.partial or not args.fast
    audit(args.partial, not args.fast)
