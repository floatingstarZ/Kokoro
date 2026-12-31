"""Post-score diagnostic against the archived Mini700 Hindsight arm. No model access."""

from collections import defaultdict
import json
from statistics import fmean, median
import os
import re

import hs900_qa as q
from hs900_common import B, CORE, D, digest, filehash, owner, read, save, sha
from hs900_audit import csv_out

OLD = B / "mini700"
OUT = D / "result"


def index(path, arm):
    obj = read(path)
    assert digest(obj["rows"]) == obj["digest"]
    rows = {
        (r["suite"], r["id"]): r
        for r in obj["rows"]
        if r["suite"] in CORE and r["arm"] == arm
    }
    assert len(rows) == 700
    return rows


def transitions(subset):
    return dict(
        n=len(subset),
        native=fmean(r["native"] for r in subset),
        archived=fmean(r["archived"] for r in subset),
        higher=sum(r["native"] > r["archived"] for r in subset),
        lower=sum(r["native"] < r["archived"] for r in subset),
    )


def main():
    result = read(OUT / "summary.json")
    assert result["scores"] == filehash(D / "qa/scores.json")
    assert result["core"]["replay_sha"] == filehash(OLD / "judge-v1/scores.json")
    assert q.binding()
    past = index(OLD / "answers.json", "upstream")
    scores = index(OLD / "judge-v1/scores.json", "upstream")
    now = index(D / "qa/answers.json", "native")
    values = index(D / "qa/scores.json", "native")
    assert past.keys() == scores.keys() == now.keys() == values.keys()
    edges = read(D / "inputs/boundaries.json")["locomo"]
    q.m.ARMS = ["upstream"]
    blind = {s: read(OLD / s / "blind.json") for s in CORE}
    groups = defaultdict(list)
    locomo = defaultdict(list)
    turns = {}
    rows = []
    for (s, k, arm), extra, requests in q.m.reader_jobs():
        assert arm == "upstream"
        ((body, schema),) = requests
        a = past[s, k]
        b = now[s, k]
        first = read(OLD / "inference/calls" / (a["keys"][0] + ".json"))
        final = read(D / "qa/infer/calls" / (b["keys"][0] + ".json"))
        for r, meta in ((first, a), (final, b)):
            assert (
                digest(r["attempts"]) == r["digest"]
                and digest(r["spec"]) == meta["keys"][0]
            )
        oldspec = first["spec"]
        assert oldspec["input"] == sha(body.encode()) and oldspec["schema"] == schema
        assert all(
            final["spec"][key] == v for key, v in oldspec.items() if key != "input"
        )
        frame = (
            D
            / "qa/infer/raw"
            / b["keys"][0]
            / str(len(final["attempts"]))
            / "request.json"
        )
        prompt = read(frame)["params"]["input"][0]["text"]
        assert sha(prompt.encode()) == final["spec"]["input"]
        raw = blind[s][k]
        old = raw[arm]
        ctx = read(D / "qa/contexts" / s / (k + ".json"))["text"]
        assert old and ctx and body.count(old) == prompt.count(ctx) == 1
        assert sha(old.encode()) == a["context"] == extra["context"]
        assert sha(ctx.encode()) == b["context"]
        assert a["memory"] == extra["memory"] and b["memory"] == q.m.a.count_tokens(ctx)
        old_fmt, new_fmt = (
            body.replace(old, "<MEMORY>", 1),
            prompt.replace(ctx, "<MEMORY>", 1),
        )
        diag = {}
        if s == "locomo":
            user, before, after, n = edges[k]
            assert (
                user == raw["user"]
                and old_fmt.count(before) == new_fmt.count(after) == 1
            )
            assert old_fmt.replace(before, "<DATE>", 1) == new_fmt.replace(
                after, "<DATE>", 1
            )
            if user not in turns:
                h = read(D / "inputs" / (b["bank"] + ".json"))
                assert h["user"] == user and len(h["docs"]) == n
                turns[user] = {
                    r["dia_id"]: r for d in h["docs"] for r in json.loads(d["content"])
                }
            verified = set()
            partial = 0
            for line in old.splitlines():
                if line.startswith("> "):
                    try:
                        seg = json.loads(line[2:])
                    except ValueError:
                        partial += 1
                        continue
                    for t in seg:
                        original = turns[user][t["dia_id"]]
                        assert all(
                            t[x] == original[x] for x in ("speaker", "dia_id", "text")
                        )
                        verified.add(t["dia_id"])
            diag = dict(
                archived_date=before,
                native_date=after,
                confirmed_turns=len(verified),
                total_turns=len(turns[user]),
                unparsed_quotes=partial,
            )
        else:
            assert old_fmt == new_fmt
        record = dict(
            suite=s,
            qid=k,
            group=raw["group"],
            bank=b["bank"],
            archived=scores[s, k]["score"],
            native=values[s, k]["score"],
            archived_tokens=a["memory"],
            native_tokens=b["memory"],
            archived_headers=len(re.findall(r"^## Memory [0-9]+$", old, flags=re.M)),
            native_headers=len(re.findall(r"^## Memory [0-9]+$", ctx, flags=re.M)),
            archived_quotes=old.count("\n> "),
            native_quotes=ctx.count("\n> "),
            old_prompt=oldspec["input"],
            new_prompt=final["spec"]["input"],
            **{
                name: diag.get(name)
                for name in (
                    "archived_date",
                    "native_date",
                    "confirmed_turns",
                    "total_turns",
                    "unparsed_quotes",
                )
            },
        )
        assert record["native_headers"] == b["facts"]
        groups[s].append(record)
        if s == "locomo":
            locomo[raw["group"]].append(record)
        rows.append(record)
    assert len(rows) == 700 and all(len(groups[s]) == 140 for s in CORE)
    sizes = {}
    for s, subset in groups.items():
        u = transitions(subset)
        old = result["core"]["suites"][s]
        assert u["native"] == old["rate"] and u["archived"] == old["replay"]
        size = {
            k: fmean(r[k] for r in subset)
            for k in (
                "archived_tokens",
                "native_tokens",
                "archived_headers",
                "native_headers",
            )
        }
        sizes[s] = dict(
            **u,
            **size,
            has_old_quotes=sum(bool(r["archived_quotes"]) for r in subset),
            has_new_quotes=sum(bool(r["native_quotes"]) for r in subset),
        )
    loc = groups["locomo"]
    out = OUT / "comparison.csv"
    csv_out(out, rows)
    detail = dict(
        suites=sizes,
        locomo_groups={k: transitions(z) for k, z in locomo.items()},
        locomo=dict(
            quoted=sum(r["archived_quotes"] for r in loc),
            unparsed=sum(r["unparsed_quotes"] for r in loc),
            median_distinct_turns=median(r["confirmed_turns"] for r in loc),
            mean_per_query_verified_coverage=fmean(
                r["confirmed_turns"] / r["total_turns"] for r in loc
            ),
        ),
        old_answers=filehash(OLD / "answers.json"),
        old_scores=result["core"]["replay_sha"],
        scores=result["scores"],
        ledger=filehash(out),
    )
    save(OUT / "comparison.json", detail)
    print("Compared 700 prior archived prompt digests and actual requests", detail)


if __name__ == "__main__":
    os.umask(0o077)
    with owner():
        main()
