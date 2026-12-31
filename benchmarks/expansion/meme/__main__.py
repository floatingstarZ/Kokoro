"""Local MEME CLI. No networking, inference, services, credentials or runtime plugins."""

import argparse
import os
import re

from .adapter import PILOT, load_driver, pilot
from .audit import audit
from .scoring import judge_requests, reader_requests, score
from .sources import CACHE, assets, decode, encode, require, save, sha


def stage(name, batch):
    require(
        re.fullmatch(r"[a-zA-Z0-9_-]+", batch or ""), "supply a simple --batch name"
    )
    root = CACHE / "replay" / batch
    require(root.resolve().is_relative_to(CACHE.resolve()), "outside local cache")
    inputs = {}

    def read(filename):
        path = root / filename
        require(
            path.resolve().is_relative_to(root.resolve()), "outside batch directory"
        )
        data = path.read_bytes()
        inputs[filename] = sha(data)
        return decode(data)

    def emit(filename, jobs, stage_name):
        data = encode(jobs)
        save(root / filename, data, verify=name != stage_name)
        inputs[filename] = sha(data)

    receipt = decode((PILOT / "private/selection.json").read_bytes())
    driver = load_driver(PILOT / "driver", expected=receipt["driver_sha256"])
    readers = reader_requests(driver.blind, read("contexts.json"))
    emit("reader.json", readers, "reader")
    if name == "reader":
        return len(readers)
    pilot(verify=True)
    key = decode((PILOT / "private/gold.json").read_bytes())
    answers = read("answers.json")
    args = (driver.blind, key, readers, answers)
    judges = judge_requests(*args)
    # Bind ER answers too. They have no judge request, so prompt hashes alone cannot seal them.
    emit("answer_receipt.json", dict(inputs), "judge")
    emit("judge.json", judges, "judge")
    if name == "judge":
        return len(judges)
    result = score(*args, read("judgments.json"))
    result.update(
        status="pilot-only",
        batch=batch,
        inputs=inputs,
        driver_sha256=receipt["driver_sha256"],
        gold_sha256=receipt["gold_sha256"],
    )
    save(root / "scores.json", encode(result))
    return len(result["rows"])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("sources", "audit", "prepare", "verify", "reader", "judge", "score"),
    )
    parser.add_argument("--batch", help="offline exchange under replay/<batch>/")
    args = parser.parse_args()
    if args.action == "sources":
        for name, path, digest, url in assets():
            print(f"{name}/{path}", digest, url, sep="\t")
    elif args.action in ("reader", "judge", "score"):
        print(args.action, stage(args.action, args.batch), "pilot records")
    else:
        verify = args.action == "verify"
        if args.action in ("audit", "verify"):
            data = encode(audit())
            save(CACHE / "audit.json", data, verify=verify)
            print("audit", sha(data))
        if args.action in ("prepare", "verify"):
            receipt = pilot(verify=verify)
            driver = load_driver(PILOT / "driver", expected=receipt["driver_sha256"])
            print(
                "pilot",
                len(driver.history),
                "snapshots,",
                len(driver.blind),
                "queries,",
                receipt["driver_sha256"],
            )


if __name__ == "__main__":
    main()
