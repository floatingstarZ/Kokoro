"""Private Hindsight recall study. No network, model invocation or public leaderboard export."""
import argparse
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kokoro.memory import hindsight, recall_feedback as rf, thoughts, workspace

SPACE = ROOT / ".kokoro"
OUT = SPACE / "benchmarks/recall-feedback"


def owner(write):
    manifest = json.loads((SPACE / "shared/agents/Memory/manifest.json").read_text())
    sid = manifest["sid"]
    if manifest["name"] != "Memory" or not re.fullmatch("[0-9a-f]{32}", sid):
        raise ValueError("invalid Memory owner")
    folder = SPACE / "state/memory" / sid
    if folder.resolve() != folder:
        raise ValueError("invalid path")
    if write:
        if hindsight.binding(folder) is None:
            raise ValueError("Hindsight disabled")
        with closing(sqlite3.connect((SPACE / "state/space.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
            if not db.execute("SELECT 1 FROM agents WHERE sid=? AND thread=? AND closed_at IS NULL "
                              "AND owner_sid IS NULL AND memory IS NOT NULL AND profile IS NULL",
                              (sid, os.environ.get("CODEX_THREAD_ID"))).fetchone():
                raise ValueError("only the Memory thread can write")
    return folder


def enable(db):
    with db:
        db.execute("BEGIN IMMEDIATE")
        start = db.execute("SELECT coalesce(max(id),0)+1 FROM node").fetchone()[0]
        db.execute("INSERT OR IGNORE INTO meta VALUES(?,?)", (rf.START, str(start)))
    return int(workspace.meta(db, rf.START))


def collect(db):
    start = int(workspace.meta(db, rf.START, "0"))
    if not start:
        raise ValueError("not enabled")
    rows = db.execute("""
        SELECT n.id,n.body,n.at,m.value,r.value,(SELECT min(a.id) FROM node a WHERE a.ref=n.id AND a.source='本体终答')
        FROM node n
        LEFT JOIN meta m ON m.key='recall:'||n.id LEFT JOIN meta r ON r.key='reads:'||n.id
        WHERE n.kind='E' AND n.source='当前输入' ORDER BY n.id
    """)
    for event, question, at, raw, reads, final in rows:
        info = json.loads(raw) if raw else {}
        if info.get("status") == thoughts.STATUS:
            continue
        hs = info.get("hindsight") or {}
        review = hs.get("evaluation")
        if event < start and not review:
            continue
        cohort = "pilot" if event < start else "live"
        if info and info.get("event") != event:
            raise ValueError("event drift")
        items = hs.get("items", [])
        if review and (review["protocol"] != rf.VERSION or review["sha256"] != rf.digest(info)
                       or review["sample"] != rf.sample_id(info) or review["cohort"] != cohort):
            raise ValueError("snapshot mismatch")
        # Subsequent conclusions and private notes are not inputs to retrieval.
        sample = dict(event=event, cohort=cohort, at_utc=at, question=question, before_node=event,
                      status=info.get("status", "missing"), ms=info.get("ms"), items=items,
                      refs=len(info.get("library", [])), offered=bool(review),
                      sha256=rf.digest(info) if items else None)
        # A final may be linked to the last of several inputs. Use the explicit ref.
        judgment = dict(event=event, sha256=sample["sha256"], reads=json.loads(reads or "{}"),
                        final_id=final, reviews=review["reviews"] if review else [])
        yield sample, judgment


def summarize(pairs):
    groups = {}
    for cohort in ("pilot", "live"):
        rows = [(s, j) for s, j in pairs if s["cohort"] == cohort]
        states, labels = Counter(), Counter()
        total = rated = helpful = revisions = 0
        prefixes = {k: Counter() for k in (1, 3, 5)}
        elapsed = []
        for s, j in rows:
            if s["event"] != j["event"] or s["sha256"] != j["sha256"]:
                raise ValueError("sample/feedback mismatch")
            size = len(s["items"])
            if size and rf.digest(dict(event=s["event"], status=s["status"], ms=s["ms"],
                                       hindsight={"items": s["items"]})) != s["sha256"]:
                raise ValueError("changed packet")
            states[s["status"] if s["status"] != "hindsight" else ("hits" if size else "empty")] += 1
            if s["status"] == "hindsight" and s["ms"] is not None:
                elapsed.append(s["ms"])
            total += size
            for i, review in enumerate(j["reviews"], 1):
                if (not size or not s["offered"] or review["revision"] != i or len(review["ratings"]) != size
                        or set(review["ratings"]) - rf.LABELS.keys() or not review["note"].strip()):
                    raise ValueError("invalid rating history")
            if j["reviews"]:
                grades = j["reviews"][-1]["ratings"]
                labels.update(grades)
                for k, counts in prefixes.items():
                    counts.update(grades[:k])
                rated += 1
                revisions += len(j["reviews"]) - 1
                helpful += int("H" in grades)
        elapsed.sort()
        groups[cohort] = dict(events=len(rows), states=dict(states), reviewed=rated,
                              unreviewed=states["hits"] - rated, helpful_events=helpful,
                              coverage=rated / states["hits"] if states["hits"] else None,
                              items=total, rated_items=sum(labels.values()), ratings=dict(labels),
                              revisions=revisions, prefix_ratings={k: dict(v) for k, v in prefixes.items()}, latency_n=len(elapsed),
                              p95_ms=elapsed[math.ceil(.95 * len(elapsed)) - 1] if elapsed else None)
    return groups


def artifacts(pairs):
    def lines(index):
        return "".join(json.dumps(p[index], ensure_ascii=False, sort_keys=True) + "\n" for p in pairs)
    metrics = dict(protocol=rf.VERSION, labels=rf.LABELS, groups=summarize(pairs))
    return {"deliveries.jsonl": lines(0), "reviews.jsonl": lines(1),
            "metrics.json": json.dumps(metrics, ensure_ascii=False, sort_keys=True, indent=2) + "\n"}


def freeze(pairs):
    files = artifacts(pairs)
    checks = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in files.items()}
    fingerprint = hashlib.sha256(json.dumps(checks, sort_keys=True).encode()).hexdigest()
    path = OUT / fingerprint[:20]
    if path.resolve() != path:
        raise ValueError("unexpected path")
    if not path.exists():
        path.mkdir(parents=True, mode=0o700)
        for name, text in files.items():
            (path / name).write_text(text)
        (path / "manifest.json").write_text(json.dumps(dict(
            protocol=rf.VERSION, at=datetime.now(timezone.utc).isoformat(), hashes=checks, digest=fingerprint
        ), indent=2))
    verify(path)
    return path


def verify(path):
    manifest = json.loads((path / "manifest.json").read_text())
    digest = hashlib.sha256(json.dumps(manifest["hashes"], sort_keys=True).encode()).hexdigest()
    if digest != manifest["digest"] or path.name != digest[:20] or manifest["protocol"] != rf.VERSION:
        raise ValueError("manifest mismatch")

    def read(name):
        return [json.loads(row) for row in (path / name).read_text().splitlines()]
    pairs = list(zip(read("deliveries.jsonl"), read("reviews.jsonl"), strict=True))
    for name, text in artifacts(pairs).items():
        if ((path / name).read_bytes() != text.encode()
                or hashlib.sha256(text.encode()).hexdigest() != manifest["hashes"][name]):
            raise ValueError("artifact drift: " + name)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for command in ("enable", "status", "freeze", "pending"):
        sub.add_parser(command)
    sub.add_parser("check").add_argument("snapshot")
    rate = sub.add_parser("rate")
    rate.add_argument("sample")
    rate.add_argument("ratings")
    rate.add_argument("note")
    rate.add_argument("--revision", type=int, default=0)
    rate.add_argument("--pilot", action="store_true", help="explicitly review a pre-enrollment delivery")
    args = p.parse_args()
    if args.action == "check":
        if not re.fullmatch("[0-9a-f]{20}", args.snapshot):
            p.error("invalid snapshot ID")
        verify(OUT / args.snapshot)
        return print("verified", args.snapshot)
    write = args.action in ("enable", "rate")
    with closing(workspace.connect(owner(write), readonly=not write)) as db:
        if args.action == "enable":
            return print("start", enable(db))
        if args.action == "rate":
            return print(rf.save(db, dict(sample=args.sample, ratings=args.ratings, note=args.note,
                                          revision=args.revision), pilot=args.pilot))
        db.execute("BEGIN")
        pairs = list(collect(db))
    if args.action == "freeze":
        print(freeze(pairs))
    elif args.action == "pending":
        for s, j in pairs:
            if s["offered"] and not j["reviews"]:
                print(f'{s["event"]}-{s["sha256"][:16]}', len(s["items"]))
    else:
        print(json.dumps(summarize(pairs), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
