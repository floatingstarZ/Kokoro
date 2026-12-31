"""Additional methods on Mini700's unchanged LoCoMo split; reuse AMB/Reader03 code."""

import argparse, os, fcntl, logging, shutil
from pathlib import Path
import mini700_run as m
from mini700_io import verify_frames
from mini700_data import OUT, LOCK, HERE, digest, read, fixed, sha

ROOT = OUT.parent / "hsops"
LAB = ROOT / "qa140"
METHODS = {"mem0": "mem0-140", "rawrag": "rawrag140"}
PLAN = sha((HERE / "LOCOMO140_PLAN.md").read_bytes())
os.umask(0o077)


def panel():
    c = read(LOCK)["panels"]["locomo"]
    rows = read(OUT / "locomo/blind.json")
    assert list(rows) == c["ids"] and len(rows) == 140
    assert (
        digest(
            {k: {f: v for f, v in r.items() if f != "trace"} for k, r in rows.items()}
        )
        == c["blind"]
    )
    assert len(set(x["user"] for x in rows.values())) == 10
    return c, rows


def contexts(method):
    data = read(ROOT / METHODS[method] / "context.json")
    conf, rows = panel()
    assert set(data) == set(rows) and all(isinstance(x, str) for x in data.values())
    return data


def prompts(stage, rows, ctx, answers, control=False):
    ds = m.a.get_dataset(m.a.NAMES["locomo"])
    conf = read(LOCK)["panels"]["locomo"]
    if stage == "judge":
        gold = read(OUT / "locomo/gold.json")
        assert digest(gold) == conf["gold"]
    for k, r in rows.items():
        cap = m.Capture()
        query = r["query"]
        if stage == "infer":

            def render(q, context, meta=None):
                return ds.build_rag_prompt(
                    q, context, ds.task_type, conf["split"], None, meta
                )

            m.a.RAGMode(cap).answer_from_context(
                query, ctx[k], ds.task_type, dict(r["meta"], _prompt_fn=render)
            )
        else:
            ans = answers[k]["answer"]
            if not ans or (not ctx[k] and not control):
                yield k, None
                continue
            m.a.GeminiJudge(llm=cap).score(
                query, ans, gold[k]["answers"], ds.build_judge_prompt
            )
        (job,) = cap.tasks
        yield k, job


def prepare(stage, rows, ctx, answers, control=False):
    jobs = {}
    links = {}
    p = digest(m.profile("C"))
    for k, task in prompts(stage, rows, ctx, answers, control):
        if task is None:
            links[k] = None
            continue
        prompt, schema = task
        spec = dict(
            model=m.READER if stage == "infer" else m.JUDGE,
            schema=schema,
            input=sha(prompt.encode()),
            profile=p,
            cli=m.a.m.CLI,
            amb=m.a.upstream.SHA,
            effort="high",
            stage=stage,
        )
        key = digest(spec)
        jobs[key] = (spec, prompt)
        links[k] = key
    return jobs, links


def parity():
    _, rows = panel()
    paths = {"infer": OUT / "inference", "judge": OUT / "judge-v1"}
    for a in m.ARMS:
        ctx = {k: v[a] for k, v in rows.items()}
        answers = {
            r["id"]: r
            for r in m.answers()["rows"]
            if r["suite"] == "locomo" and r["arm"] == a
        }
        for stage, folder in paths.items():
            jobs, links = prepare(stage, rows, ctx, answers, a == "none")
            records = {
                r["id"]: r
                for r in read(folder / "manifest.json")["records"]
                if r["suite"] == "locomo" and r["arm"] == a
            }
            assert len(links) == len(records) == 140 and all(
                records[k]["keys"] == [links[k]] for k in rows
            )
            print("exact prompts and schemas", a, stage, len(links))


def reuse(folder, jobs, stage):
    # Only borrow first-try valid receipts with complete raw frames.
    sources = [OUT / ("inference" if stage == "infer" else "judge-v1")] + [
        LAB / mm / stage for mm in METHODS
    ]
    for key, (spec, _) in jobs.items():
        name = "calls/" + key + ".json"
        if (folder / name).exists():
            continue
        for d in sources:
            if d == folder or not (d / name).is_file():
                continue
            attempts = m.cached(d / name, spec)
            if (
                len(attempts) != 1
                or attempts[0]["status"] != "ok"
                or set(attempts[0].get("frames", {})) != {"request", "response"}
            ):
                continue
            raw = Path("raw") / key / "1"
            verify_frames(d / raw, attempts[0], spec)
            (folder / "calls").mkdir(exist_ok=True, parents=True)
            shutil.copytree(d / raw, folder / raw, dirs_exist_ok=True)
            shutil.copyfile(d / name, folder / name)
            fixed(
                folder / "reuse" / (key + ".json"),
                dict(
                    source=str(d.relative_to(OUT.parent)),
                    sha=sha((d / name).read_bytes()),
                ),
            )
            break


def sealed(path):
    data = read(path)
    assert digest(data["rows"]) == data["digest"]
    return data["rows"]


def run(method, stage, workers, live):
    conf, rows = panel()
    ctx = contexts(method)
    dest = LAB / method
    answers = sealed(dest / "answers.json") if stage == "judge" else {}
    jobs, links = prepare(stage, rows, ctx, answers)
    folder = dest / stage
    target = dest / ("answers.json" if stage == "infer" else "scores.json")
    if target.exists():
        live = False
    manifest = dict(
        panel=digest(read(LOCK)),
        method=method,
        stage=stage,
        contexts=digest(ctx),
        links=links,
        plan=PLAN,
        answers=digest(answers),
        transport=sha((HERE / "mini700_transport.py").read_bytes()),
    )
    if live:
        fixed(folder / "manifest.json", manifest)
        reuse(folder, jobs, stage)
    assert read(folder / "manifest.json") == manifest
    calls = m.batch(folder, jobs, workers, live)
    results = {}
    for k, key in links.items():
        rec = calls.get(key, {})
        if key:
            attempts = m.cached(folder / "calls" / (key + ".json"), jobs[key][0])
            for i, x in enumerate(attempts, 1):
                verify_frames(folder / "raw" / key / str(i), x, jobs[key][0])
        invalid = bool(key and rec["status"] != "ok")
        if stage == "infer":
            results[k] = dict(
                key=key,
                memory=m.a.count_tokens(ctx[k]),
                answer=rec.get("output", {}).get("answer"),
                invalid=invalid,
            )
        else:
            results[k] = dict(
                key=key,
                reader=answers[k]["key"],
                score=int(rec.get("output", {}).get("correct", False)),
                invalid=invalid or answers[k]["invalid"],
                empty=not ctx[k],
            )
    data = dict(manifest=digest(manifest), digest=digest(results), rows=results)
    if not live:
        assert read(target) == data
    else:
        fixed(target, data)
    print(
        method,
        stage,
        len(results),
        "invalid",
        sum(x["invalid"] for x in results.values()),
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["parity", "infer", "judge", "run", "check"])
    p.add_argument("method", choices=METHODS, nargs="?")
    p.add_argument("--workers", type=int, choices=range(1, 17), default=8)
    args = p.parse_args()
    logging.getLogger("memory_bench.dataset.beam").setLevel(logging.WARNING)
    m.wire.install(m.experiment)
    LAB.mkdir(exist_ok=True, parents=True)
    with (LAB / "process.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.stage == "parity":
            parity()
        else:
            if not args.method:
                p.error("select mem0 or rawrag")
            for stage in ["infer", "judge"]:
                if args.stage in (stage, "run", "check"):
                    run(args.method, stage, args.workers, args.stage != "check")
