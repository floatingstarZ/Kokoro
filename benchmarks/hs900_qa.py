"""Run one isolated Reader pass and a strictly later scoring pass, or verify either offline."""
# ruff: noqa: E402  # Bind imports to the isolated project and locked reader paths.

import argparse
import ast
import copy
import logging
import os
from collections import Counter
from pathlib import Path
from statistics import fmean
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PIN = ROOT / ".kokoro/benchmarks/hs-native900/ops/pin"
sys.path[:0] = [str(PIN / "benchmarks"), str(HERE), str(ROOT)]

import mini700_run as m
import mini700_transport as transport
import mini700_io
import reader03
from memory_bench.memory.hindsight import _format_results, _as_recall_response
from hs900_common import (
    D,
    LOCK,
    PLAN,
    CORE,
    TOTAL,
    digest,
    sha,
    load_inputs,
    read,
    save,
    stamp,
    log,
    filehash,
    owner,
)
from hs900_audit import verify_native, csv_out
import hs900_extensions as ex
import hs900_meter as meter

QA = D / "qa"
NATIVE = "native"
BASE_CHECK = transport.check_output
BASE_INVOKE = m.invoke


def binding():
    assert (
        __debug__
        and Path(reader03.__file__).resolve() == PIN / "benchmarks/reader03.py"
    )
    protocol = read(D / "ops/protocol.json")
    assert (
        digest(m.profile("C"))
        == protocol["profile"]
        == "b91a4514bbb0670a7db93305ed19a6cedb060b01464355e41ba81c20fde4cf48"
    )
    assert (m.READER, m.JUDGE) == ("gpt-6-luna", "gpt-6.1-sol")
    m.a.check_source()
    start = read(sorted((D / "ops").glob("engine-*/start.json"))[0])
    for name, expected in start["hashes"].items():
        if name.startswith("benchmarks/hs900_"):
            continue
        current = ROOT / name
        if name == "scripts/hindsight/runtime.py" and filehash(current) != expected:
            # Engine bootstrap used the registered source, which is not a Reader
            # dependency. Verify both the archived bytes and the helpers actually
            # imported by hindsight_case, even when the app's memory_llm changes.
            saved = D / "ops/engine-reference" / name
            assert filehash(saved) == expected, name

            def bootstrap(path):
                nodes = ast.parse(path.read_bytes()).body
                return [
                    ast.dump(n)
                    for n in nodes
                    if (
                        isinstance(n, ast.FunctionDef)
                        and n.name == "quality_config"
                        or isinstance(n, ast.Assign)
                        and any(
                            isinstance(t, ast.Name) and t.id in ("HOME", "ROOT")
                            for t in n.targets
                        )
                    )
                ]

            assert bootstrap(saved) == bootstrap(current) and len(bootstrap(saved)) == 3
        else:
            assert filehash(current) == expected, name
    for line in (D / "ops/pre-reader.sha256").read_text().splitlines():
        expected, name = line.split("  ", 1)
        current = ROOT / name
        if name == "scripts/hindsight/runtime.py" and filehash(current) != expected:
            # Engine bootstrap used the registered source, which is not a Reader
            # dependency. Verify both the archived bytes and the helpers actually
            # imported by hindsight_case, even when the app's memory_llm changes.
            saved = D / "ops/engine-reference" / name
            assert filehash(saved) == expected, name

            def bootstrap(path):
                nodes = ast.parse(path.read_bytes()).body
                return [
                    ast.dump(n)
                    for n in nodes
                    if (
                        isinstance(n, ast.FunctionDef)
                        and n.name == "quality_config"
                        or isinstance(n, ast.Assign)
                        and any(
                            isinstance(t, ast.Name) and t.id in ("HOME", "ROOT")
                            for t in n.targets
                        )
                    )
                ]

            assert bootstrap(saved) == bootstrap(current) and len(bootstrap(saved)) == 3
        else:
            assert filehash(current) == expected, name
    return protocol["profile"]


def render(result):
    data = _as_recall_response(
        dict(
            results=[
                dict(r, type=r.get("fact_type") or r.get("type"), chunk_id=None)
                for r in result["results"]
            ]
        )
    )
    parts = _format_results(data.results)
    text = "\n\n".join(f"## Memory {i}\n{v}" for i, v in enumerate(parts, 1))
    assert all(r.text in text for r in data.results)
    assert not result.get("chunks") and not result.get("documents")
    return dict(
        text=text, ids=[r.id for r in data.results], tokens=m.a.count_tokens(text)
    )


def cases(partial=False):
    info = load_inputs()
    ordered = {s: {} for s in TOTAL}
    links = {}
    for bank in info["banks"]:
        s = bank["suite"]
        h = read(D / "inputs" / (bank["bank"] + ".json"))
        for i, snap in enumerate(h["snapshots"]):
            base = D / "banks" / bank["bank"] / f"view-{i:03}"
            if partial and not (base / "complete.json").exists():
                continue
            done = read(base / "complete.json")
            assert done["prefix"] == snap["prefix"]
            for q in snap["queries"]:
                k = q["id"]
                file = base / "recall" / (k + ".json")
                assert filehash(file) == done["recall"][k]
                obj = read(file)
                assert (
                    obj["request"]["query"] == q["retrieval"]
                    and obj["request"]["prefix"] == snap["prefix"]
                )
                ctx = render(obj["data"])
                link = dict(
                    bank=bank["bank"],
                    view=i,
                    prefix=snap["prefix"],
                    recall=done["recall"][k],
                    context=sha(ctx["text"].encode()),
                    memory=ctx["tokens"],
                    facts=len(ctx["ids"]),
                )
                if not partial:
                    save(
                        QA / "contexts" / s / (k + ".json"),
                        dict(
                            ctx,
                            **{
                                a: b
                                for a, b in link.items()
                                if a not in ("memory", "facts")
                            },
                        ),
                    )
                assert k not in ordered[s]
                ordered[s][k] = dict(q, native=ctx["text"])
                links[s, k] = link
    panels = read(HERE / "mini700.lock.json")["panels"]
    for s in CORE:
        ordered[s] = {k: ordered[s][k] for k in panels[s]["ids"] if k in ordered[s]}
    if not partial:
        assert {s: len(v) for s, v in ordered.items()} == TOTAL

    def each():
        for s in CORE:
            yield s, panels[s], ordered[s]

    m.cases = each
    m.ARMS = [NATIVE]
    return ordered, links


def readers(data, links):
    for (s, k, arm), extra, requests in m.reader_jobs():
        assert (
            extra["context"] == links[s, k]["context"]
            and extra["memory"] == links[s, k]["memory"]
        )
        (job,) = requests
        q = data[s][k]
        assert q[NATIVE] in job[0] and q["query"] in job[0], (s, k)
        if s == "locomo":
            assert q["meta"]["query_timestamp"] in job[0]
        yield s, k, {}, [("answer", *job)]
    for s, k, text, schema, ref in ex.extension_readers(data):
        assert data[s][k][NATIVE] in text and data[s][k]["query"] in text
        yield s, k, dict(adapter=ref), [("answer", text, schema)]


def outputs_of(answers):
    out = {s: {} for s in TOTAL}
    for r in answers["rows"]:
        out[r["suite"]][r["id"]] = r["answer"]
    return out


def judges(data, answers):
    m.answers = lambda: answers
    for (s, k, arm), extra, jobs in m.judge_jobs():
        yield s, k, extra, [(str(i), *v) for i, v in enumerate(jobs)]
    outputs = outputs_of(answers)
    index = {(s, k): (jobs, ref) for s, k, jobs, ref in ex.judge_jobs(data, outputs)}
    for r in answers["rows"]:
        s, k = r["suite"], r["id"]
        if s in CORE:
            continue
        jobs, ref = index.get((s, k), ([], None))
        yield (
            s,
            k,
            dict(reader=r["keys"][0], adapter=ref, invalid=r.get("invalid", False)),
            jobs,
        )


def build(stage, profile, data, links, answers=None):
    records = []
    calls = {}
    model = m.READER if stage == "infer" else m.JUDGE
    gen = readers(data, links) if stage == "infer" else judges(data, answers)
    for s, k, extra, req in gen:
        keys = []
        roles = []
        for part, prompt, schema in req:
            spec = dict(
                model=model,
                schema=schema,
                input=sha(prompt.encode()),
                profile=profile,
                cli=m.a.m.CLI,
                amb=m.a.upstream.SHA,
                effort="high",
                stage=stage,
                suite=s,
                qid=k,
                part=part,
                prefix=links[s, k]["prefix"],
            )
            key = digest(spec)
            assert key not in calls
            calls[key] = (spec, prompt)
            keys.append(key)
            roles.append(part)
        records.append(
            dict(
                suite=s,
                id=k,
                arm=NATIVE,
                keys=keys,
                roles=roles,
                **links[s, k],
                **extra,
            )
        )
    assert Counter(r["suite"] for r in records) == Counter(
        {s: len(v) for s, v in data.items()}
    )
    obj = dict(
        stage=stage,
        panel=filehash(LOCK),
        plan=filehash(PLAN),
        policy=filehash(D / "ops/qa-policy.md"),
        model=model,
        records=records,
        source=answers["digest"] if answers else None,
        protocol=filehash(D / "ops/protocol.json"),
        transport=filehash(HERE / "mini700_transport.py"),
    )
    return obj, calls


def validate_structure(schema, out):
    fields = set(schema["required"])
    if fields.intersection(
        {"results", "reason", "recall", "precision", "fluency", "sentence_count"}
    ):
        if not isinstance(out, dict) or fields != out.keys():
            raise ValueError("invalid expansion fields")
        if "correct" in out and type(out["correct"]) is not bool:
            raise ValueError("invalid bool")
        if "reason" in out and type(out["reason"]) is not str:
            raise ValueError("invalid reason")
        return
    BASE_CHECK(schema, out)


def install_validation(stage, jobs):
    m.check_output = transport.check_output = validate_structure
    m.invoke = BASE_INVOKE
    check = {}
    if stage == "judge":
        mk, bk = ex.sources()
        for spec, prompt in jobs.values():
            if spec["suite"] not in CORE:
                record = (mk if spec["suite"] == "meme" else bk)[spec["qid"]]
                check[spec["input"]] = (record, spec["part"])

        def invoke(prompt, schema, model):
            r = BASE_INVOKE(prompt, schema, model)
            ref = check.get(sha(prompt.encode()))
            if ref:
                ex.validate(*ref, r["output"])
            return r

        m.invoke = invoke
    return check


def obtain(stage, manifest, jobs, workers, live):
    folder = QA / stage
    dest = QA / ("answers.json" if stage == "infer" else "scores.json")
    live = live and not dest.exists()
    if live:
        save(folder / "manifest.json", manifest)
        if not (folder / "start.json").exists():
            save(
                folder / "start.json",
                dict(at=stamp(), manifest=digest(manifest), pid=os.getpid()),
            )
        code = {p.name: filehash(p) for p in HERE.glob("hs900_*.py")}
        save(
            folder / f"session-{time.time_ns()}.json",
            dict(code=code, workers=workers, pid=os.getpid(), at=stamp()),
        )
        log(
            f"阶段 {stage}，题单 {len(manifest['records'])}，请求 {len(jobs)}，上限 {workers} 路，清单 {digest(manifest)}。"
        )
        assert (
            subprocess.check_output(["codex", "--version"], text=True).strip()
            == m.a.m.CLI
        )
    assert read(folder / "manifest.json") == manifest and read(folder / "start.json")[
        "manifest"
    ] == digest(manifest)
    extra = install_validation(stage, jobs)
    m.wire.install(m.experiment)
    meter.install(m.wire)
    finished = {}
    calls = []
    items = list(jobs.items())
    for i in range(0, len(items), 160):
        segment = dict(items[i : i + 160])
        results = m.batch(folder, segment, workers, live)
        for key, (spec, prompt) in segment.items():
            records = m.cached(folder / "calls" / (key + ".json"), spec)
            assert results[key] == records[-1]
            for index, r in enumerate(records, 1):
                raw = folder / "raw" / key / str(index)
                mini700_io.verify_frames(raw, r, spec)
                if r["status"] == "ok":
                    assert set(r["frames"]) == {"request", "response"}
                    assert (
                        r["meta"]["model"] == spec["model"]
                        and r["meta"]["effort"] == "high"
                    )
                    assert not any(r["meta"][k] for k in ("memory", "skills", "mcp"))
                    assert r["meta"]["ephemeral"] and r["meta"]["isolated"]
                    if spec["input"] in extra:
                        ex.validate(*extra[spec["input"]], r["output"])
                u, timing = meter.receipt(raw, r)
                calls.append(
                    dict(
                        suite=spec["suite"],
                        qid=spec["qid"],
                        key=key,
                        part=spec["part"],
                        attempt=index,
                        status=r["status"],
                        error=r.get("code"),
                        wall=r["wall"],
                        **timing,
                        seconds=r.get("seconds"),
                        input=u.get("inputTokens"),
                        cached=u.get("cachedInputTokens"),
                        output=u.get("outputTokens"),
                        reasoning=u.get("reasoningOutputTokens"),
                        request=r["frames"].get("request"),
                        response=r["frames"].get("response"),
                    )
                )
            finished[key] = results[key]
        if live:
            log(
                f"{stage} 已核对 {len(finished)}/{len(jobs)} 请求。累计尝试 {len(calls)}，失败尝试 {sum(r['status'] != 'ok' for r in calls)}。"
            )
    assert set(finished) == set(jobs)
    assert set(p.stem for p in (folder / "calls").glob("*.json")) == set(jobs)
    assert all(p.name in jobs for p in (folder / "raw").iterdir())
    csv_out(folder / "ledger.csv", calls)
    return finished


def run_stage(stage, profile, data, links, workers, live, answers=None):
    manifest, jobs = build(stage, profile, data, links, answers)
    result = obtain(stage, manifest, jobs, workers, live)
    rows = copy.deepcopy(manifest["records"])
    judged = {"meme": {}, "mab": {}}
    for r in rows:
        s, k = r["suite"], r["id"]
        rec = [result[x] for x in r["keys"]]
        valid = all(c["status"] == "ok" for c in rec)
        if not valid:
            r["invalid"] = True
        if stage == "infer":
            assert len(rec) == 1
            ans = rec[0].get("output", {})
            r["answer"] = (
                ans["choice"].strip().lower().strip("(). ")
                if valid and "choice" in ans
                else ans.get("answer")
            )
        elif s in CORE and rec:
            scores = [
                z["output"].get("score", z["output"].get("correct"))
                for z in rec
                if z["status"] == "ok"
            ]
            r["score"] = fmean(scores) if valid else 0
        elif s not in CORE and rec and valid:
            judged[s][k] = {
                role: z["output"] for role, z in zip(r["roles"], rec, strict=True)
            }
    if stage == "judge":
        meme, mab = ex.grade(data, outputs_of(answers), judged)
        mkeys, _ = ex.sources()
        for r in rows:
            s, k = r["suite"], r["id"]
            if s == "meme":
                r["phase"] = mkeys[k]["phase"]
                r["task"] = mkeys[k]["task"]
                r["score"] = meme["rows"].get(k, {}).get("correct")
            elif s == "mab":
                r["score"] = mab["report"]["items"][k]["value"]
            else:
                assert 0 <= r["score"] <= 1
    obj = dict(
        panel=manifest["panel"],
        manifest=digest(manifest),
        digest=digest(rows),
        rows=rows,
    )
    target = QA / ("answers.json" if stage == "infer" else "scores.json")
    save(target, obj)
    if live:
        log(
            f"已封存 {target.name}，共 {len(rows)} 题，技术失败 {sum(bool(r.get('invalid')) for r in rows)}，摘要 {obj['digest']}。"
        )
    return obj


def main():
    opt = argparse.ArgumentParser()
    opt.add_argument("stage", choices=("render", "infer", "judge", "verify"))
    opt.add_argument("--workers", type=int, choices=range(1, 17), default=16)
    opt.add_argument("--run", action="store_true")
    args = opt.parse_args()
    os.umask(0o077)
    logging.getLogger("memory_bench.dataset.beam").setLevel(logging.WARNING)
    profile = binding()
    if args.stage == "render":
        assert not args.run
        data, links = cases(partial=True)
        manifest, jobs = build("infer", profile, data, links)
        counts = Counter(r["suite"] for r in manifest["records"])
        result = dict(n=len(jobs), counts=counts, manifest=digest(manifest))
        save(D / "ops/partial/reader-preflight.json", result, update=True)
        print("Offline Reader prompt coverage", result)
        return
    with owner():
        assert not (D / "data/postmaster.pid").exists()
        audit = verify_native()
        http = read(D / "audit/native/http.json")
        assert (
            audit["manifest"] == http["manifest"] and http["peak"] <= 11 and http["sse"]
        )
        data, links = cases()
        answers = run_stage(
            "infer",
            profile,
            data,
            links,
            args.workers,
            args.stage == "infer" and args.run,
        )
        if args.stage != "infer":
            run_stage(
                "judge",
                profile,
                data,
                links,
                args.workers,
                args.stage == "judge" and args.run,
                answers,
            )


if __name__ == "__main__":
    main()
