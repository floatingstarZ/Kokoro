"""SDE61. Run stages serially. Uses the frozen Mini12 CLI and AMB base prompt."""

import sys, os, json, gzip, shutil, subprocess, time, argparse, traceback, fcntl
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import sde_mini as s

ROOT = s.D / "sde61"
MINI = s.D / "mini12"


def load(p):
    return json.loads(p.read_bytes())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def jobs(n):
    items = list(s.inputs(True).items())
    return [
        (k, t, s.arms[(i + j + n - 1) % 3])
        for i, (k, t) in enumerate(items)
        for j in range(3)
    ]


def prepare():
    tasks = s.inputs(True)
    s.OUT = ROOT / "r1"
    s.prepare(tasks)
    for n in [1, 2, 3]:
        dest = ROOT / f"r{n}"
        with gzip.open(
            s.D / f"amb/outputs/sdebench/hindsight-codex-{n}/coding/boltons.json.gz"
        ) as fh:
            data = {x["query_id"]: x for x in json.load(fh)["results"]}
        assert data.keys() == tasks.keys()
        for k, t in tasks.items():
            r = data[k]
            assert r["query"] == t["bug_report"]
            assert (
                r["context"].startswith("## Memory (reflect)")
                or r["context"] == "memory=hindsight-coding arm=hscoding"
            )
            obj = load(s.OUT / k / "context.json")
            obj["context"]["hindsight"] = (
                r["context"] if r["context"].startswith("## Memory") else ""
            )
            s.put(dest / k / "context.json", obj)
            if n == 1 and k in s.inputs():
                assert obj == load(MINI / k / "context.json")
                for a in s.arms:
                    src = MINI / k / a
                    assert load(src / "request.json")["prompt"] == s.prompt(
                        t, obj["context"][a]
                    )
                    if not (dest / k / a).exists():
                        shutil.copytree(src, dest / k / a)
                    for p in src.rglob("*"):
                        if p.is_file():
                            assert digest(p) == digest(
                                dest / k / a / p.relative_to(src)
                            )
        s.put(dest / "selection.json", list(tasks))
    s.put(
        ROOT / "frozen.json",
        dict(
            plan=digest(s.HERE / "SDE61_PLAN.md"),
            runner=digest(s.HERE / "sde_mini.py"),
            harness=digest(s.S / "harness/run.py"),
            contexts={
                str(p.relative_to(ROOT)): digest(p)
                for p in sorted(ROOT.glob("r*/*/context.json"))
            },
            cli="0.180.0",
            model=s.model,
            effort="high",
            codexInstructions="CLI default",
            task="AMB base",
            images=["7bfcf8e0eb4d", "1181926c1e90"],
        ),
    )


def check():
    m = load(ROOT / "frozen.json")
    assert m["plan"] == digest(s.HERE / "SDE61_PLAN.md") and m["runner"] == digest(
        s.HERE / "sde_mini.py"
    )
    assert m["harness"] == digest(s.S / "harness/run.py")
    assert len(m["contexts"]) == 183 and all(
        digest(ROOT / p) == d for p, d in m["contexts"].items()
    )
    images = subprocess.check_output(
        [
            "docker",
            "image",
            "inspect",
            "sdebench-agent-codex",
            "sdebench-base",
            "--format",
            "{{.Id}}",
        ],
        text=True,
    )
    assert [i.split(":")[1][:12] for i in images.splitlines()] == m["images"]


def run(n, stage, workers):
    s.OUT = ROOT / f"r{n}"

    def work(job):
        k, t, a = job
        d = s.OUT / k / a
        if stage == "grade":
            s.grade(job)
            return
        s.infer(job)

    if stage == "grade":
        assert len(list(s.OUT.glob("*/*/answer.json"))) == 183
    left = jobs(n)
    for attempt in range(3):
        failed = []
        with ThreadPoolExecutor(workers) as pool:
            fs = {pool.submit(work, job): job for job in left}
            for f in as_completed(fs):
                if f.exception():
                    job = fs[f]
                    failed.append(job)
                    print(
                        "technical error",
                        job[0],
                        job[2],
                        str(f.exception())[:180],
                        flush=True,
                    )
        if not failed:
            return
        left = failed
        workers = max(1, workers // 2)
        if attempt < 2:
            time.sleep(10 * (attempt + 1))
    raise RuntimeError("Unresolved infrastructure errors")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["run", "prepare", "infer", "grade", "status"])
    ap.add_argument("--workers", type=int, choices=range(1, 17), default=14)
    ap.add_argument("--round", type=int, choices=[1, 2, 3])
    o = ap.parse_args()
    ROOT.mkdir(exist_ok=True)
    if o.stage == "status":
        for n in range(1, 4):
            print(
                n,
                [
                    (key, len(list(ROOT.glob(f"r{n}/*/*/{key}.json"))))
                    for key in ["request", "answer", "grade"]
                ],
            )
        return
    with (ROOT / "process.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if o.stage in ("prepare", "run"):
            prepare()
        if o.stage == "prepare":
            return
        check()
        for n in [o.round] if o.round else [1, 2, 3]:
            for stage in ["infer", "grade"] if o.stage == "run" else [o.stage]:
                print("stage", n, stage, time.ctime(), flush=True)
                run(n, stage, min(5, o.workers) if stage == "grade" else o.workers)


if __name__ == "__main__":
    main()
