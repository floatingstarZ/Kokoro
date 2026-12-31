"""Post-score checks only. Join official labels and overlap flags to already sealed item IDs."""

# ruff: noqa: E402
from collections import Counter
import csv
import json
from pathlib import Path
import sys
import os

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hs900_common import (
    B,
    D,
    HERE,
    LOCK,
    owner,
    read,
    digest,
    filehash,
    save,
    load_inputs,
)
from hs900_audit import csv_out
from benchmarks.expansion.mab import data, replay, scoring
from benchmarks.expansion.mab.__main__ import offline
from benchmarks.expansion.mab.protocol import time_key
from benchmarks.expansion.meme import sources as meme

QA = D / "qa"
OUT = D / "result"


def sig(turns):
    return digest([[t["role"], t["content"]] for t in turns])


def sessions():
    core = set()
    visible = {}
    for bank in load_inputs()["banks"]:
        if bank["suite"] not in ("long", "mab"):
            continue
        h = read(D / "inputs" / (bank["bank"] + ".json"))
        if h["suite"] == "long":
            core.update(sig(json.loads(d["content"])) for d in h["docs"])
        elif h["docs"][0]["event_date"]:
            for snap in h["snapshots"]:
                turns = {sig(json.loads(d["content"])) for d in h["docs"][: snap["n"]]}
                for q in snap["queries"]:
                    visible[q["id"]] = (turns, q["meta"]["query_timestamp"])
    assert len(visible) == 4
    return core, visible


def annotations(keys):
    core, visible = sessions()
    fields = [
        "metadata.source",
        "metadata.question_ids",
        "metadata.question_dates",
        "metadata.haystack_sessions",
    ]
    out = {}
    for split, i, row in data.rows(fields):
        meta = row["metadata"]
        if meta["source"] != data.LME:
            continue
        for j, (qid, date, refs) in enumerate(
            zip(
                meta["question_ids"],
                meta["question_dates"],
                meta["haystack_sessions"],
                strict=True,
            )
        ):
            k = replay._id("query", split, i, j)
            if k not in keys:
                continue
            assert keys[k]["question_id"] == qid and keys[k]["location"] == [
                split,
                i,
                j,
            ]
            turns, stamp = visible[k]
            assert stamp == time_key(date)
            tagged = {sig(s) for s in refs if any(t.get("has_answer") for t in s)}
            out[k] = dict(
                tagged=len(tagged),
                visible=len(turns & tagged),
                shared=len(turns & tagged & core),
            )
    assert out.keys() == visible.keys()
    return out


def verify():
    ref = read(OUT / "summary.json")
    for name in ("answers", "scores"):
        assert filehash(QA / (name + ".json")) == ref[name]
    assert ref["panel"] == filehash(LOCK)
    ans = {(r["suite"], r["id"]): r for r in read(QA / "answers.json")["rows"]}
    result = {(r["suite"], r["id"]): r for r in read(QA / "scores.json")["rows"]}
    assert len(ans) == 900 and ans.keys() == result.keys()
    lock = read(LOCK)
    path = data.HOME / "pilots/mini900-v1/private/key.json"
    assert filehash(path) == lock["mab"]["gold"]
    keys = read(path)
    tags = annotations(keys)
    mab = read(QA / "mab.json")
    original_ids = set(read(HERE / "mini700.lock.json")["panels"]["long"]["ids"])
    family = {k.removesuffix("_abs") for k in original_ids}
    checks = {z["qid"]: z["status"] for z in ref["mab"]["cr"]}
    with (D / "audit/native/budgets.csv").open(newline="") as f:
        recall = {(q["suite"], q["qid"]): q for q in csv.DictReader(f)}
    rows = []
    for k, gold in keys.items():
        src = gold["source"]
        a = ans["mab", k]
        score = result["mab", k]
        q = recall["mab", k]
        split, i, j = gold["location"]
        assert replay._id("query", split, i, j) == k
        assert gold["user_id"] == replay._id("store", split, i)
        assert a["bank"] == "h9-" + digest(["mab", gold["user_id"]])[:24] == q["bank"]
        assert int(q["selected"]) == a["facts"]
        assert score["score"] == mab["report"]["items"][k]["value"]
        label = src.startswith("icl_") and scoring.parse_answer(
            a["answer"] or ""
        ).lower().startswith("label:")
        rows.append(
            dict(
                qid=k,
                source=src,
                ability=split,
                bank=q["bank"],
                view=q["view"],
                empty=q["empty_reason"],
                facts=int(q["selected"]),
                metric=scoring.metric(src),
                state=mab["report"]["items"][k]["state"],
                value=score["score"],
                label_prefix=int(label),
                conflict_check=checks.get(k),
                exact_id_overlap=int(gold["question_id"] in original_ids)
                if k in tags
                else None,
                family_overlap=int(gold["question_id"].removesuffix("_abs") in family)
                if k in tags
                else None,
                tagged=tags.get(k, {}).get("tagged"),
                visible=tags.get(k, {}).get("visible"),
                shared_visible=tags.get(k, {}).get("shared"),
                judgments=len(score["keys"]),
            )
        )
    assert len(rows) == 56 and len(checks) == 8
    name = OUT / "mab-items.csv"
    csv_out(name, rows)
    path = B / "expansion/meme/mini900-v1/private/gold.json"
    assert filehash(path) == lock["meme"]["gold"]
    refs = meme.decode(path.read_bytes())
    gate = read(QA / "meme.json")
    decisions = read(QA / "meme-evidence.json")["judgments"]
    links = {v["before_id"]: k for k, v in gate["rows"].items() if v["before_id"]}
    mem = []
    for k, v in refs.items():
        a = ans["meme", k]
        s = result["meme", k]
        item = gate["rows"].get(k, {})
        other = item.get("before_id") or links.get(k)
        if other:
            b = ans["meme", other]
            assert a["bank"] == b["bank"] and a["view"] != b["view"]
        before = v["phase"] == "before"
        assert a["view"] == int(not before) and a["facts"] == int(
            recall["meme", k]["selected"]
        )
        pre = gate["rows"].get(other, {}) if before else item
        mem.append(
            dict(
                qid=k,
                bank=a["bank"],
                view=a["view"],
                phase=v["phase"],
                task=v["task"],
                facts=a["facts"],
                gate_partner=other,
                before_pass=pre.get("before_pass"),
                after_pass=item.get("after_pass"),
                gate_result=item.get("pass_type"),
                official_score=s["score"],
                missing=k in gate["missing"],
                judge_receipt=k in decisions,
            )
        )
    assert len(mem) == 144 and len({v["bank"] for v in mem}) == 12
    f = OUT / "meme-items.csv"
    csv_out(f, mem)
    result = dict(
        scores=ref["scores"],
        mab=filehash(name),
        meme=filehash(f),
        mab_empty=Counter(v["source"] for v in rows if v["empty"]),
        mab_empty_scored=sum(bool(v["empty"]) and v["value"] is not None for v in rows),
        mab_empty_points=sum((v["value"] or 0) for v in rows if v["empty"]),
        icl_label=sum(v["label_prefix"] for v in rows),
        icl_label_correct=sum((v["value"] or 0) for v in rows if v["label_prefix"]),
        tagged=tags,
        visible_shared_items=sum(v["shared"] > 0 for v in tags.values()),
        gate_pairs=len(links),
        before_judged=sum(v["phase"] == "before" and v["judge_receipt"] for v in mem),
        after_correct=sum(bool(v["official_score"]) for v in mem),
        post_ungated=sum(bool(v["after_pass"]) for v in mem),
    )
    save(OUT / "label-audit.json", result)
    print("Post-score checks", result)


if __name__ == "__main__":
    os.umask(0o077)
    sys.addaudithook(offline)
    with owner():
        verify()
