"""Bindings to the frozen expansion protocols. Gold is opened only in post-inference functions."""

import json
import os
from statistics import fmean
import subprocess
import sys
from hs900_common import B, D, HERE, ROOT, LOCK, read, save, filehash, digest, encode

from benchmarks.expansion.meme import scoring as ms
from benchmarks.expansion.meme import adapter as ma
from benchmarks.expansion.mab import scoring as bs
from benchmarks.expansion.mab.data import PAPER, SOURCES, LME, SUM, REC
from benchmarks.expansion.mab.protocol import judge_prompts

MEME = B / "expansion/meme/mini900-v1"
MAB = B / "expansion/mab/pilots/mini900-v1"
POLICY = "Codex gpt-6.1-sol high | native900 v1 | strict frozen source metrics"
BOOL = dict(type="boolean")
TEXT = dict(type="string")
INT = dict(type="integer")


def schema(**fields):
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


def extension_readers(cases):
    data = cases["meme"]
    if data:
        jobs = ms.reader_requests(data, {k: r["native"] for k, r in data.items()})
        for k, j in jobs.items():
            yield "meme", k, j["input"], schema(answer=TEXT), j["request_sha256"]
    for k, r in cases["mab"].items():
        text = r["native"] + "\n\n" + r["query"]
        yield "mab", k, text, schema(answer=TEXT), digest([k, r["user"], text])


def sources():
    sealed = read(D / "qa/answers.json")
    assert digest(sealed["rows"]) == sealed["digest"]
    lock = read(LOCK)
    m = MEME / "private/gold.json"
    b = MAB / "private/key.json"
    assert filehash(m) == lock["meme"]["gold"] and filehash(b) == lock["mab"]["gold"]
    return ma.decode(m.read_bytes()), read(b)


def meme_io(cases, outputs):
    mk, _ = sources()
    blind = cases["meme"]
    readers = ms.reader_requests(blind, {k: r["native"] for k, r in blind.items()})
    ans = {
        k: dict(answer=a, request_sha256=readers[k]["request_sha256"])
        for k, a in outputs["meme"].items()
        if a and a.strip()
    }
    keys = {k: v for k, v in mk.items() if k in ans}
    blind = {k: v for k, v in blind.items() if k in ans}
    readers = {k: v for k, v in readers.items() if k in ans}
    jobs = ms.judge_requests(blind, keys, readers, ans)
    return keys, blind, readers, ans, jobs


def judge_jobs(cases, outputs):
    mk, blind, readers, ans, jobs = meme_io(cases, outputs)
    _, bk = sources()
    for k, job in jobs.items():
        if mk[k]["task"] == "Agg":
            spec = schema(
                results=dict(type="array", items=schema(value=TEXT, present=BOOL)),
                reason=TEXT,
            )
        else:
            spec = schema(correct=BOOL, reason=TEXT)
        yield "meme", k, [("judgment", job["input"], spec)], job["request_sha256"]
    for k, row in bk.items():
        answer = outputs["mab"].get(k)
        if row["source"] not in (LME, SUM) or not answer or not answer.strip():
            continue
        prompts = judge_prompts(row, answer)
        schemas = {
            "correct": schema(correct=BOOL),
            "fluency": schema(fluency=dict(type="integer", enum=[0, 1])),
            "recall": schema(
                supported_key_points=dict(type="array", items=INT), recall=INT
            ),
            "precision": schema(precision=INT, sentence_count=INT),
        }
        yield (
            "mab",
            k,
            [(kind, text, schemas[kind]) for kind, text in prompts.items()],
            digest([k, prompts]),
        )


def validate(key, kind, out):
    if kind == "judgment":
        ms.decision(key, out)
    elif kind == "correct":
        bs.judge_value(key, out)
    elif kind == "fluency":
        if type(out["fluency"]) is not int or out["fluency"] not in (0, 1):
            raise ValueError("invalid fluency")
    elif kind == "recall":
        v = out["supported_key_points"]
        if not (
            type(out["recall"]) is int
            and isinstance(v, list)
            and all(type(i) is int and 1 <= i <= len(key["keypoints"]) for i in v)
            and len(v) == len(set(v)) == out["recall"]
        ):
            raise ValueError("invalid recall counts")
    elif kind == "precision":
        if not (
            type(out["precision"]) is int
            and type(out["sentence_count"]) is int
            and 0 <= out["precision"] <= out["sentence_count"]
        ):
            raise ValueError("invalid precision counts")
    else:
        raise ValueError("unknown judgment")


def mab_grade(sample, outputs, decisions):
    # Use the pinned Python 3.13 rapidfuzz build from MAB, with no changes to its pilot directory.
    payload = dict(sample=sample, outputs=outputs, decisions=decisions)
    env = dict(
        PATH="/opt/homebrew/bin:/usr/bin:/bin",
        HOME=str(D),
        LANG="en_US.UTF-8",
        PYTHONPATH=os.pathsep.join([str(B / "expansion/mab/deps"), str(ROOT)]),
    )
    import shutil

    command = [
        shutil.which("python3.13"),
        "-B",
        str(HERE / "hs900_extensions.py"),
        "--score",
    ]
    return json.loads(
        subprocess.check_output(command, env=env, input=encode(payload), cwd=ROOT)
    )


def grade_mab_offline():
    from importlib.metadata import version
    from benchmarks.expansion.mab.__main__ import offline

    sys.addaudithook(offline)
    data = json.load(sys.stdin)
    _, keys = sources()
    sample = read(LOCK)["mab"]["driver"]
    assert data["sample"] == sample and version("rapidfuzz") == "3.14.3"
    submission = dict(sample=sample, outputs=data["outputs"])
    request, _ = bs.grade(sample, keys, submission)
    receipt = dict(request=digest(request), policy=POLICY, decisions=data["decisions"])
    again, report = bs.grade(sample, keys, submission, receipt)
    assert again == request
    src = report["by_source"]
    assert (
        set(src) == set(PAPER)
        and len(src) == 14
        and all(r["denominator"] == 4 for r in src.values())
    )
    means = {s: v["mean_if_complete"] for s, v in src.items()}
    groups = {}
    for g in {SOURCES[s][0] for s in src}:
        part = {s: r for s, r in means.items() if SOURCES[s][0] == g}
        if None in part.values():
            groups[g] = None
        elif g == "Test_Time_Learning":
            assert len(part) == 6
            groups[g] = (
                part[REC] + fmean(v for s, v in part.items() if s.startswith("icl_"))
            ) / 2
        else:
            groups[g] = fmean(part.values())
    assert len(groups) == 4
    value = fmean(groups.values()) if None not in groups.values() else None
    result = dict(
        submission=submission,
        request=request,
        receipt=receipt,
        report=report,
        rapidfuzz=version("rapidfuzz"),
        ability=groups,
        macro=value,
    )
    sys.stdout.buffer.write(encode(result))


def grade(cases, outputs, judgments):
    all_m, all_b = sources()
    mk, blind, readers, ans, jobs = meme_io(cases, outputs)
    replies = {
        k: dict(output=out["judgment"], request_sha256=jobs[k]["request_sha256"])
        for k, out in judgments["meme"].items()
        if "judgment" in out
    }
    # Preserve before/after links in the presence of a genuinely missing technical receipt.
    valid = {k for k in mk if k not in jobs or k in replies}
    for k, v in all_m.items():
        if (
            v["phase"] == "after"
            and v["before_id"]
            and (k not in valid or v["before_id"] not in valid)
        ):
            valid.discard(v["before_id"])
            valid.discard(k)

    def subset(table):
        return {k: v for k, v in table.items() if k in valid}

    result = ms.score(*[subset(t) for t in (blind, mk, readers, ans, replies)])
    complete = len(result["rows"]) == 84 and len(valid) == 144
    result.update(
        macro=ms.task_macro(result["tasks"]) if complete else None,
        missing=sorted(set(all_m) - valid),
        answers=len(ans),
        judge_calls=len(replies),
    )
    save(
        D / "qa/meme-evidence.json", dict(answers=ans, judgments=replies, requests=jobs)
    )
    save(D / "qa/meme.json", result)
    decisions = {}
    for k, out in judgments["mab"].items():
        key = all_b[k]
        required = (
            {"correct"} if key["source"] == LME else {"fluency", "precision", "recall"}
        )
        if out.keys() != required:
            continue
        entry = {}
        for kind, v in out.items():
            validate(key, kind, v)
            entry.update(
                {field: n for field, n in v.items() if field != "supported_key_points"}
            )
        bs.judge_value(key, entry)
        decisions[k] = entry
    sample = read(LOCK)["mab"]["driver"]
    mab = mab_grade(
        sample, {k: v for k, v in outputs["mab"].items() if v is not None}, decisions
    )
    save(D / "qa/mab.json", mab)
    return result, mab


if __name__ == "__main__":
    assert sys.argv[1:] == ["--score"]
    grade_mab_offline()
