"""Archive hash-checked request bodies and decoded outputs, separately from original frames."""

import argparse
from collections import Counter
import logging
import os
from mini700_data import OUT, digest, fixed, read, require, sha
from mini700_run import reader_jobs, judge_jobs
from mini700_capture import hashes


def verify_frames(root, attempt, spec):
    original = attempt.get("frames", {})
    require(hashes(root) == original, "raw frame hash drift")
    if "request" in original:
        req = read(root / "request.json")
        p = req["params"]
        require(
            req["method"] == "turn/start"
            and len(p["input"]) == 1
            and sha(p["input"][0]["text"].encode()) == spec["input"],
            "original request",
        )
        require(
            p["model"] == spec["model"]
            and p["effort"] == spec["effort"]
            and p["outputSchema"] == spec["schema"],
            "original settings",
        )
        if "response" in original and attempt["status"] == "ok":
            import json

            event = read(root / "response.json")
            x = event["params"]
            require(
                event["method"] == "item/completed"
                and x["threadId"] == p["threadId"]
                and x["item"]["type"] == "agentMessage",
                "original answer",
            )
            require(
                json.loads(x["item"]["text"]) == attempt["output"], "decoded output"
            )
    if "frames" in attempt and attempt["status"] == "ok":
        require(set(original) == {"request", "response"}, "incomplete raw pair")
    return original


def archive(stage, revision="v1", partial=False):
    folder = OUT / ("inference" if stage == "infer" else "judge-" + revision)
    manifest = read(folder / "manifest.json")
    requests = {}
    for identity, extra, jobs in reader_jobs() if stage == "infer" else judge_jobs():
        for prompt, schema in jobs:
            requests[sha(prompt.encode()), digest(schema)] = prompt
    counts = Counter()
    records = {}
    expected = {k for r in manifest["records"] for k in r["keys"]}
    for key in sorted(expected):
        path = folder / "calls" / (key + ".json")
        if not path.exists() and partial:
            continue
        call = read(path)
        spec = call["spec"]
        require(
            digest(spec) == key and digest(call["attempts"]) == call["digest"],
            "receipt",
        )
        prompt = requests[spec["input"], digest(spec["schema"])]
        body = dict(
            model=spec["model"],
            effort=spec["effort"],
            input=[dict(type="text", text=prompt)],
            outputSchema=spec["schema"],
        )
        for i, attempt in enumerate(call["attempts"], 1):
            root = folder / "raw" / key / str(i)
            frames = verify_frames(root, attempt, spec)
            kind = "original" if "request" in frames else "reconstructed"
            status = (
                "original"
                if "response" in frames
                else "decoded"
                if attempt["status"] == "ok"
                else "unavailable"
            )
            counts["request_" + kind] += 1
            counts["response_" + status] += 1
            entry = dict(
                requestOrigin=kind,
                responseOrigin=status,
                request=body,
                response=attempt.get("output"),
                status=attempt["status"],
                inputSHA256=spec["input"],
                originalFrames=frames,
                attemptSHA256=digest(attempt),
            )
            fixed(folder / "exchange" / key / (str(i) + ".json"), entry)
            records[key + "/" + str(i)] = digest(entry)
    totals = dict(
        counts,
        unique=len({k.split("/")[0] for k in records}),
        entries=len(records),
        evidence=digest(records),
    )
    if not partial:
        require(totals["unique"] == len(expected), "incomplete archive")
        fixed(folder / "exchange.json", dict(totals=totals, files=records))
    print(stage, totals, flush=True)
    return totals


if __name__ == "__main__":
    logging.getLogger("memory_bench.dataset.beam").setLevel(logging.WARNING)
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["infer", "judge", "all"])
    p.add_argument("--revision", default="v1")
    p.add_argument("--partial", action="store_true")
    args = p.parse_args()
    require(args.revision.isalnum(), "revision")
    for stage in ["infer", "judge"]:
        if args.stage in (stage, "all"):
            archive(stage, args.revision, args.partial)
