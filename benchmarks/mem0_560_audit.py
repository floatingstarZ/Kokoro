"""Offline-only checks and chronological memory rendering. Never launches a model."""

import argparse, ast, datetime, json, statistics
from collections import Counter
from mem0_560 import (
    BASE,
    HERE,
    PANELS,
    ROOT,
    SUITES,
    R1,
    ROUTING,
    batches,
    check_prior,
    digest,
    fixed,
    name,
    prepare,
    read,
    registration,
    sha,
)

SCHEMA = "09fcd4a0d7e7ab84d24e187cfe9d3cc805aa5513b5dc5ae6770ea0f7c0f7c44c"


def human_date():
    source = BASE / "lab/memory-benchmarks/benchmarks/longmemeval/prompts.py"
    definition = next(
        x
        for x in ast.parse(source.read_bytes()).body
        if isinstance(x, ast.FunctionDef) and x.name == "_to_human_date"
    )
    scope = {"_datetime": datetime.datetime}
    exec(compile(ast.Module([definition], type_ignores=[]), str(source), "exec"), scope)
    return scope["_to_human_date"]


date_label = human_date()


def render(suite, hits):
    if not hits:
        return ""
    ordered = sorted(hits, key=lambda v: v["session"])
    if suite == "long":
        lines = []
        last = None
        for x in ordered:
            if x["date"] != last:
                last = x["date"]
                lines.append("\n--- " + date_label(last) + " ---")
            lines.append("- " + x["text"])
        return "\n".join(lines).strip()
    if suite == "beam":
        return "\n".join(
            f"{i}. [{x['date']}] {x['text']}" for i, x in enumerate(ordered, 1)
        )
    return "\n".join(
        [
            "The following memories are presented in chronological order (oldest to newest).",
            "",
        ]
        + [
            x["text"] if suite == "replay" else f"({date_label(x['date'])}) {x['text']}"
            for x in ordered
        ]
    )


def check_attempts(dest, n, messages):
    assert 1 <= n <= 4
    recovery = check_prior(dest) if n > 2 else None
    calls = []
    expected = []
    failed = []
    req_digest = None
    prompt = "\n\n".join(m["content"] for m in messages)
    assert {p.name for p in (dest / "raw/add").iterdir()} == {
        str(i) for i in range(1, n + 1)
    }
    for i in range(1, n + 1):
        filename = f"call-{i}.json" if i <= 2 else f"recovery-{i - 2}.json"
        expected.append(filename)
        call = read(dest / filename)
        assert (call["rc"] == 0) == (i == n) and call["finish"] >= call["start"]
        if calls:
            assert call["start"] >= calls[-1]["call"]["finish"]
        raw = dest / "raw/add" / str(i)
        frames = {p.stem: sha(p.read_bytes()) for p in raw.glob("*.json")}
        assert call.get("frames", frames) == frames
        assert ("response" in frames) == (i == n)
        if "request" in frames:
            req = read(raw / "request.json")
            assert req["method"] == "turn/start"
            params = req["params"]
            assert params["input"] == [{"type": "text", "text": prompt}]
            assert params["model"] == "gpt-6-luna" and params["effort"] == "high"
            assert digest(params["outputSchema"]) == SCHEMA
            params.pop("threadId")
            req_digest = req_digest or digest(params)
            assert digest(params) == req_digest
        if i < n:
            if "failure" in frames:
                assert read(raw / "failure.json") == {"code": ROUTING}
                failed.append(ROUTING)
            elif "error" in call:
                failed.append(call["error"])
            else:
                assert "TimeoutError: time limit" in (dest / "transport.log").read_text()
                failed.append("TimeoutError: time limit")
        if i > 2:
            assert call["registration"] == R1 and call["rawAttempt"] == i
            assert call["start"] >= registration()["at"]
            assert call["start"] >= calls[-1]["call"]["finish"] + (120 if i == 3 else 60)
            if i == 4:
                assert calls[-1]["call"]["error"] in (
                    "TimeoutError: time limit", "ValueError: 502", "ValueError: 503"
                )
            assert recovery["request"] == req_digest
        calls.append(dict(call=call, frames=frames))
    assert {f.name for pat in ("call-*.json", "recovery-*.json") for f in dest.glob(pat)} == set(expected)
    return calls, failed


def check_batch(dest, date, turns):
    data = read(dest / "result.json")
    messages = read(dest / "messages.json")
    assert [m["role"] for m in messages] == ["system", "user"]
    assert data["status"] == "ok"
    meta = data["meta"]
    assert (
        meta["model"] == "gpt-6-luna"
        and meta["effort"] == "high"
        and meta["codex"] == "0.180.0"
    )
    assert (
        meta["isolated"]
        and meta["ephemeral"]
        and meta["base"] == meta["developer"] == ""
    )
    assert not (meta["mcp"] or meta["memory"] or meta["skills"])
    rendered = "".join(v["role"] + ": " + v["content"] + "\n" for v in turns)
    assert (
        "## New Messages\n"
        + rendered
        + "\n\n## Observation Date\n"
        + date
        + "\n\n## Current Date\n"
        + date
        in messages[-1]["content"]
    ), dest
    n = data["attempt"]
    attempts, failed = check_attempts(dest, n, messages)
    assert meta["sandbox"] == {"type": "readOnly", "networkAccess": False}
    assert set(data["items"]) <= {"userMessage", "agentMessage", "reasoning"}
    assert data["usage"]["inputTokens"] > 0
    assert data["usage"]["totalTokens"] == data["usage"]["inputTokens"] + data["usage"]["outputTokens"]
    raw = dest / "raw/add" / str(n)
    assert data["raw"] == {p.stem: sha(p.read_bytes()) for p in raw.glob("*.json")}
    assert set(data["raw"]) == {"request", "response"}
    req = read(raw / "request.json")["params"]
    response = read(raw / "response.json")
    assert response["method"] == "item/completed"
    ans = response["params"]
    assert ans["item"]["type"] == "agentMessage"
    assert req["model"] == meta["model"] and req["effort"] == meta["effort"]
    assert req["threadId"] == ans["threadId"] and req["input"][0][
        "text"
    ] == "\n\n".join(m["content"] for m in messages)
    assert json.loads(ans["item"]["text"]) == data["output"]
    stored = read(dest / "stored.json")
    assert stored["date"] == date and stored["n"] == len(turns)
    texts = stored["texts"]
    assert set(texts) <= {x["text"] for x in data["output"]["memory"]}
    assert len(set(texts)) == len(texts)
    return dict(
        digest=digest([data, messages, stored, attempts]),
        tokens=data["usage"]["totalTokens"],
        attempts=n,
        failed=failed,
    ), set(texts)


def audit_recovery():
    spec = registration()
    assert len(spec["prior"]) == 911 and len(spec["completed"]) == 11
    assert len(spec["eligible"]) == 28 and not spec["prior"].keys() & spec["eligible"].keys()
    assert sha((ROOT.parent / "writer.log").read_bytes()) == spec["log"]
    for file, want in spec["completed"].items():
        assert sha((ROOT / file).read_bytes()) == want
    for key, want in spec["prior"].items():
        files = {str(p.relative_to(ROOT)): sha(p.read_bytes())
                 for p in (ROOT / key).rglob("*") if p.is_file()}
        assert digest(files) == want, key
    seen = {str(f.parent.relative_to(ROOT)) for f in ROOT.glob("*/*/*/recovery-*.json")}
    assert seen == spec["eligible"].keys()
    recovered = {}
    for key in spec["eligible"]:
        dest = ROOT / key
        day, turns = list(batches(key.split("/")[0], read(dest.parent / "source.json")))[int(dest.name)]
        record, _ = check_batch(dest, day, turns)
        assert record["attempts"] >= 3 and record["failed"][:2] == [ROUTING, ROUTING]
        recovered[key] = record
    print("verified R1", len(recovered), "histories", sum(x["attempts"] - 2 for x in recovered.values()),
          "recovery attempts", digest(recovered), flush=True)


def audit(suite, write):
    spec = prepare(suite)
    rows = read(PANELS / suite / "blind.json")
    contexts = {}
    nmem = 0
    hits = []
    receipts = {}
    calls = []
    for key, entry in spec.items():
        folder = ROOT / suite / key
        saved = {}
        source = read(folder / "source.json")
        assert digest(source) == entry["source"]
        traces = []
        for i, (day, batch) in enumerate(batches(suite, source)):
            record, items = check_batch(folder / f"{i:04d}", day, batch)
            saved[i] = (day if day != "Unknown" else "undated", items)
            nmem += len(items)
            calls.append(record)
            traces.append(record["digest"])
        assert len(traces) == entry["n"]
        found = read(folder / "search.json")
        assert found.keys() == {k for k, r in rows.items() if name(r["user"]) == key}
        for q, records in found.items():
            assert len(records) <= 200 and q not in contexts
            for r in records:
                stamp, available = saved[r["session"]]
                assert r["text"] in available and r["date"] == stamp
            hits.append(len(records))
            contexts[q] = render(suite, records)
        receipts[key] = dict(batches=digest(traces), search=digest(found))
    assert len(hits) == 140 and contexts.keys() == rows.keys()
    summary = dict(
        histories=len(spec),
        turns=sum(x["turns"] for x in spec.values()),
        batches=len(calls),
        facts=nmem,
        writeTokens=sum(x["tokens"] for x in calls),
        retries=sum(x["attempts"] - 1 for x in calls),
        normalRetries=sum(x["attempts"] >= 2 for x in calls),
        recoveryAttempts=sum(max(0, x["attempts"] - 2) for x in calls),
        failures=dict(Counter(e for x in calls for e in x["failed"])),
        empty=hits.count(0),
        meanHits=round(statistics.mean(hits), 2),
        evidence=receipts,
        context=digest(contexts),
        spec=digest(read(ROOT / suite / "spec.json")),
    )
    for file, obj in [("context.json", contexts), ("receipt.json", summary)]:
        path = ROOT / suite / file
        if write:
            fixed(path, obj)
        else:
            assert read(path) == obj
    print(suite, {k: v for k, v in summary.items() if k != "evidence"})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write", action="store_true")
    p.add_argument("--recovery-only", action="store_true")
    p.add_argument("--suites", choices=SUITES, nargs="+", default=SUITES)
    args = p.parse_args()
    if not __debug__:
        raise RuntimeError("checks require assertions")
    if args.recovery_only or (ROOT / "recovery-r1.json").exists():
        audit_recovery()
    if args.recovery_only:
        raise SystemExit()
    for suite in args.suites:
        audit(suite, args.write)
