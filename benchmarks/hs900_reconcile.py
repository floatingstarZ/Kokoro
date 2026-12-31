"""Join sanitized provider attempts to Hindsight's independent PostgreSQL accounting."""

# ruff: noqa: E402
import argparse
from collections import Counter, defaultdict
from contextlib import nullcontext
import csv
import gzip
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs900_common import D, read, digest, save, filehash, load_inputs, stamp
from hs900_audit import csv_out
from hs900_pg import inspect_live, operations


def reconcile(partial):
    from hs900_wire import splitting

    splitting()  # Same offline import and dependency setup as the fragment verifier.
    from hindsight_api.engine.providers.openai_compatible_llm import parse_json_reply

    manifest = load_inputs()
    path = D / ("ops/partial" if partial else "audit/native")
    ledger = path / "http.csv"
    assert filehash(ledger) == read(path / "http.json")["ledger"]
    by_bank = defaultdict(list)
    with ledger.open() as source:
        for x in csv.DictReader(source):
            if x["bank"]:
                by_bank[x["bank"]].append(x)
    counters = Counter()
    details = []
    retries = []
    results = []
    aux = read(D / "audit/pg/pg.json") if not partial else None
    full = {v["bank"]: v for v in aux["histories"]} if aux else {}
    with inspect_live() if partial else nullcontext() as db:
        for row in manifest["banks"]:
            bank = row["bank"]
            folder = D / "banks" / bank
            if partial and (
                not (folder / "complete.json").is_file() or bank not in by_bank
            ):
                continue
            if partial:
                ops = operations(db, bank)
            else:
                data = D / "audit/pg" / bank / "operations.json.gz"
                assert filehash(data) == full[bank]["calls"]
                ops = json.loads(gzip.decompress(data.read_bytes()))
            network = defaultdict(list)
            good = defaultdict(list)
            for a in by_bank[bank]:
                raw = D / "raw" / a["scope"] / a["attempt"]
                req = read(raw / "request.json")
                key = digest(req["input"][-1]["content"])
                network[key].append((a, raw))
                if a["status"] == "ok":
                    good[a["request"]].append(a)
            if partial and len(by_bank[bank]) < sum(
                o["scope"] == "retain_extract_facts" for o in ops
            ):
                continue
            for a in by_bank[bank]:
                if a["status"] != "ok":
                    candidates = [
                        b
                        for b in good[a["request"]]
                        if float(b["start"]) >= float(a["end"])
                    ]
                    retries.append(
                        dict(
                            suite=row["suite"],
                            bank=bank,
                            attempt=a["attempt"],
                            kind=a["status"],
                            request=a["request"],
                            recovered=candidates[0]["attempt"] if candidates else None,
                            usage_reported=bool(a["input"]),
                        )
                    )
            for op in ops:
                if op["scope"] != "retain_extract_facts":
                    continue
                counters["native_attempts"] += 1
                request = op["input"]
                if isinstance(request, list):
                    candidates = network.get(digest(request[-1]["content"]), [])
                else:
                    # Native PostgreSQL previews cap long escaped JSON at 50k.
                    # The independently captured network body remains complete.
                    assert request["_truncated"]
                    counters["database_input_previews"] += 1
                    head, tag, _ = request["preview"].partition(
                        '{"role": "user", "content": '
                    )
                    assert tag and len(request["preview"]) == 50000
                    candidates = []
                    for pool in network.values():
                        if not pool:
                            continue
                        msg = read(pool[0][1] / "request.json")["input"][-1]["content"]
                        text = head + tag + json.dumps(msg) + "}]"
                        if len(text) == request["_original_chars"] and text.startswith(
                            request["preview"]
                        ):
                            candidates = pool
                            break
                if not candidates:
                    details.append(
                        dict(bank=bank, operation=op["id"], kind="no_provider_match")
                    )
                    continue

                def rank(candidate):
                    attempt, _ = candidate
                    return (
                        (op["status"] == "success") != (attempt["status"] == "ok"),
                        abs(float(attempt["end"]) - op["ended"]),
                    )

                a, raw = min(candidates, key=rank)
                candidates.remove((a, raw))
                counters["matched_input"] += 1
                flags = []
                if (op["status"] == "success") != (a["status"] == "ok"):
                    flags.append("status")
                if op["status"] == "success":
                    counters["success"] += 1
                    try:
                        text = (raw / "response.txt").read_text()
                        try:
                            obj = json.loads(text)
                        except json.JSONDecodeError:
                            obj = parse_json_reply(
                                text,
                                None,
                                skip_validation=True,
                                complete=not read(raw / "receipt.json")["incomplete"],
                            )
                            counters["native_json_repair"] += 1
                        assert json.loads(op["output"]) == obj
                        counters["matched_json"] += 1
                    except (ValueError, TypeError, AssertionError, FileNotFoundError):
                        flags.append("parsed_output")
                    u = (
                        op["input_tokens"],
                        op["cached_tokens"] or 0,
                        (op["output_tokens"] or 0) + (op["thoughts_tokens"] or 0),
                    )
                    if u == tuple(
                        int(a[k] or 0) for k in ("input", "cached", "output")
                    ):
                        counters["matched_usage"] += 1
                    else:
                        flags.append("usage")
                if flags:
                    details.append(
                        dict(
                            bank=bank,
                            operation=op["id"],
                            attempt=a["attempt"],
                            kind=",".join(flags),
                        )
                    )
                results.append(
                    dict(
                        suite=row["suite"],
                        bank=bank,
                        operation=op["id"],
                        document=op["document_id"],
                        attempt=a["attempt"],
                        scope=a["scope"],
                        status=op["status"],
                        input=a["input"],
                        cached=a["cached"],
                        output=a["output"],
                        issues=",".join(flags),
                    )
                )
            for pairs in network.values():
                for a, raw in pairs:
                    details.append(
                        dict(kind="no_db_match", bank=bank, attempt=a["attempt"])
                    )
    results.sort(key=lambda r: (r["bank"], r["operation"]))
    if results:
        csv_out(path / "matched.csv", results, update=partial)
    out = dict(
        counts=counters,
        exceptions=details,
        issues=Counter(d["kind"] for d in details),
        retries=retries,
        matched_sha=filehash(path / "matched.csv") if results else None,
        recovered=sum(bool(z["recovered"]) for z in retries),
    )
    save(path / "reconciliation.json", out, update=partial)
    print(
        stamp(),
        counters,
        "flags",
        out["issues"],
        "recovered",
        out["recovered"],
        "/",
        len(retries),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--partial", action="store_true")
    os.umask(0o077)
    reconcile(p.parse_args().partial)
