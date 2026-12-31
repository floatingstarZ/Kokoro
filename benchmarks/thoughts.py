"""Memory's private Thoughts study. Check the current inbox, rate a turn or freeze a snapshot."""

import argparse
import hashlib
import json
import os
import re
import tempfile
from contextlib import closing
from pathlib import Path

from recall_feedback import SPACE, owner, workspace

from kokoro.memory import recall_feedback as rf
from kokoro.memory import thoughts as t

OUT = SPACE / "benchmarks" / t.VERSION


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2).encode()


def freeze(records):
    blob = encode(dict(rows=records, metrics=t.metrics(records)))
    key = hashlib.sha256(blob).hexdigest()
    OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = OUT / (key + ".json")
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=OUT) as temp:
            stage = Path(temp) / "snapshot"
            stage.write_bytes(blob)
            stage.replace(path)
    check(key)
    return key


def check(key):
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("invalid snapshot id")
    raw = (OUT / (key + ".json")).read_bytes()
    data = json.loads(raw)
    if hashlib.sha256(raw).hexdigest() != key or data["metrics"] != t.metrics(data["rows"]):
        raise ValueError("snapshot drift")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("status", "by-model", "pending", "freeze"):
        sub.add_parser(name)
    sub.add_parser("check").add_argument("key")
    sub.add_parser("take").add_argument("event", type=int)
    rate = sub.add_parser("rate")
    rate.add_argument("event", type=int)
    rate.add_argument("ratings")
    rate.add_argument("need", choices=("enough", "missing", "unknown"))
    rate.add_argument("note")
    rate.add_argument("--revision", type=int, default=0)
    args = parser.parse_args()
    if args.action == "check":
        check(args.key)
        return print("verified")
    write = args.action in ("take", "rate")
    with closing(workspace.connect(owner(write), readonly=not write)) as db:
        if args.action == "take":
            print(t.collect(db, args.event) or "没有新提醒")
            row = next(r for r in t.rows(db) if r["event"] == args.event)
            print(row["state"], "本轮累计已提示", row["offered"], "条。", rf.LEGEND)
            print(
                f"python3 -B benchmarks/thoughts.py rate {args.event} 评级串或无提醒时用- enough或missing或unknown '短评'"
            )
            print("评价当时是否还缺历史信息。不要等待后台。")
            return
        if args.action == "rate":
            t.review(db, args.event, args.ratings, args.need, args.note, args.revision)
            return print("已记入本地 Thoughts 研究库")
        db.execute("BEGIN")
        records = list(t.rows(db))
    if args.action == "freeze":
        print(freeze(records))
    elif args.action == "by-model":
        names = sorted({r["model"] for r in records})
        print(encode({m: t.metrics([r for r in records if r["model"] == m]) for m in names}).decode())
    elif args.action == "pending":
        print(
            [
                r["event"]
                for r in records
                if not r["reviews"] or len(r["reviews"][-1]["visible"]) != r["offered"]
            ]
        )
    else:
        print(encode(t.metrics(records)).decode())


if __name__ == "__main__":
    main()
