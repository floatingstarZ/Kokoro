"""Chronological Mem0 ingestion and retrieval on all remaining Mini700 histories."""

import argparse, os, json, time, fcntl, functools, datetime, re, tempfile, subprocess
import multiprocessing
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from importlib.metadata import version
from mem0_140 import HERE, BASE, Encoder, offline, read, fixed, sha

ROOT = BASE / "complete/mem0"
PANELS = BASE / "mini700"
SUITES = ("life", "long", "beam", "replay")
ROOT.mkdir(parents=True, exist_ok=True)
os.environ["MEM0_DIR"] = str(ROOT / "sdk")
R1 = "bf52faeeaf6f5c6ac4352681339bb1bb574f716767089ba410a713f4731947ec"
ROUTING = "workspace routing discovery failed"
HARD_STOP = ("usage limit", "quota", "unauthorized", "invalid schema")


def digest(obj):
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode())


def name(uid):
    return sha(uid.encode())[:24]


def batches(suite, rows):
    date = "Unknown"
    batch = []
    size = 0
    for line, role, stamp in rows:
        day = date
        if suite == "life":
            day = line[1:11]
        elif suite == "long":
            day = stamp[:10]
        elif suite == "beam":
            m = re.match(r"^\[(\w+-\d+-\d+) \| Turn ", line)
            if m:
                day = datetime.datetime.strptime(m[1], "%B-%d-%Y").date().isoformat()
        if suite != "replay":
            datetime.date.fromisoformat(day)
        parts = (
            [line]
            if len(line) <= 48000
            else [line[i : i + 12000] for i in range(0, len(line), 12000)]
        )
        for part in parts:
            if batch and (day != date or size + len(part) > 48000):
                yield date, batch
                batch = []
                size = 0
            date = day
            batch.append(dict(role=role, content=part))
            size += len(part)
    if batch:
        yield date, batch


def prepare(suite):
    dest = ROOT / suite
    path = PANELS / suite
    lock = read(HERE / "mini700.lock.json")["panels"][suite]
    blind = read(path / "blind.json")
    assert list(blind) == lock["ids"] and len(blind) == 140
    assert (
        digest(
            {k: {f: v for f, v in r.items() if f != "trace"} for k, r in blind.items()}
        )
        == lock["blind"]
    )
    history = read(path / "history.json")
    assert set(history) == {r["user"] for r in blind.values()}
    entries = {}
    for uid, rows in history.items():
        key = name(uid)
        plan = list(batches(suite, rows))
        assert "".join(x[0] for x in rows) == "".join(
            z["content"] for _, b in plan for z in b
        )
        assert all(
            r["trace"]["history"] == digest(rows)
            for r in blind.values()
            if r["user"] == uid
        )
        assert key not in entries
        fixed(dest / key / "source.json", rows)
        entries[key] = dict(
            turns=len(rows),
            chars=sum(len(x[0]) for x in rows),
            n=len(plan),
            source=digest(rows),
            batches=digest(plan),
        )
    fixed(
        dest / "spec.json",
        dict(
            history=entries,
            panel=lock["blind"],
            sdk=version("mem0ai"),
            plan=sha((HERE / "COMPLETE_PLAN.md").read_bytes()),
            writer=sha((HERE / "mem0_extract.py").read_bytes()),
            transport=sha((HERE / "mini700_transport.py").read_bytes()),
        ),
    )
    print(
        "history",
        suite,
        len(entries),
        sum(x["n"] for x in entries.values()),
        max(x["n"] for x in entries.values()),
        flush=True,
    )
    return entries


@functools.cache
def registration():
    path = ROOT / "recovery-r1.json"
    assert sha(path.read_bytes()) == R1
    spec = read(path)
    for file, want in spec["files"].items():
        if file not in ("mem0_560.py", "mem0_560_audit.py"):
            assert sha((HERE / file).read_bytes()) == want, file
    return spec


def check_prior(d):
    entry = registration()["eligible"][str(d.relative_to(ROOT))]
    for file, want in entry["files"].items():
        assert sha((ROOT / file).read_bytes()) == want, file
    for i in (1, 2):
        raw = d / "raw/add" / str(i)
        assert read(d / f"call-{i}.json")["rc"] != 0
        assert read(raw / "failure.json") == {"code": ROUTING}
        assert not (raw / "response.json").exists()
        params = read(raw / "request.json")["params"]
        params.pop("threadId")
        assert digest(params) == entry["request"]
    return entry


def initialize(stop, consecutive):
    global STOP, CONSECUTIVE
    STOP, CONSECUTIVE = stop, consecutive
    offline()


def record_status(error):
    with CONSECUTIVE.get_lock():
        CONSECUTIVE.value = CONSECUTIVE.value + 1 if error else 0
        hard = any(s in error.lower() for s in HARD_STOP)
        if hard or ROUTING in error.lower() or CONSECUTIVE.value >= 3:
            STOP.set()
        if hard:
            (ROOT / "halt").touch()


def send_batch(d, recovery):
    # The frozen extractor numbers raw directories monotonically. Never replace
    # a partial attempt or retry an output whose receipt still needs inspection.
    prefix, offset = ("recovery", 2) if recovery else ("call", 0)
    if recovery:
        check_prior(d)
    for i in (1, 2):
        n = offset + i
        attempt = d / f"{prefix}-{i}.json"
        if attempt.exists():
            assert read(attempt)["rc"] != 0, attempt
            continue
        assert not (d / "result.json").exists()
        raw = d / "raw/add" / str(n)
        assert {p.name for p in raw.parent.glob("*")} == {str(k) for k in range(1, n)}, d
        assert not list(raw.parent.glob("*/response.json")), d
        if n > 1:
            if i == 1:
                prev, delay = read(d / "call-2.json"), 120
            else:
                prev = read(d / f"{prefix}-1.json")
                delay = 60 if recovery else 30
                if recovery and prev["error"] not in (
                    "TimeoutError: time limit", "ValueError: 502", "ValueError: 503"
                ):
                    break
            STOP.wait(max(0, prev["finish"] + delay - time.time()))
        if STOP.is_set() or (ROOT / "halt").exists():
            raise RuntimeError("shared stop")
        logfile = d / (f"recovery-{i}.log" if recovery else "transport.log")
        start = time.time()
        with logfile.open("xb" if recovery else "ab") as log:
            pos = log.tell()
            rc = subprocess.run(
                [BASE / "alignment/env/bin/python", "-B", HERE / "mem0_extract.py", d],
                stdout=log, stderr=log,
            ).returncode
        finish = time.time()
        # Reserve the attempt even if a transport failure preceded turn/start.
        raw.mkdir(parents=True, exist_ok=True)
        frames = {p.stem: sha(p.read_bytes()) for p in raw.glob("*.json")}
        lines = logfile.read_bytes()[pos:].decode(errors="replace").splitlines()
        error = (lines[-1][:120] if lines else f"exit {rc}") if rc else ""
        if "failure" in frames:
            error = read(raw / "failure.json")["code"]
        record_status(error)
        receipt = dict(start=start, finish=finish, rc=rc, frames=frames, error=error)
        if recovery:
            receipt.update(registration=R1, rawAttempt=n)
        fixed(attempt, receipt)
        if rc == 0:
            assert not error and set(frames) == {"request", "response"}
            result = read(d / "result.json")
            assert result["attempt"] == n and result["raw"] == frames
            return
        print("transport", d.relative_to(ROOT), prefix, i, error, flush=True)
        if "response" in frames or STOP.is_set():
            break
    raise RuntimeError(f"No extraction {d}")


class Writer:
    def __init__(self, mode):
        self.mode = mode

    def generate_response(self, messages, **kwargs):
        d = self.dest
        fixed(d / "messages.json", messages)
        result = d / "result.json"
        if not result.exists():
            if self.mode == "replay":
                raise RuntimeError("missing writer receipt")
            send_batch(d, self.mode == "recover")
        r = read(result)
        assert r["status"] == "ok" and r["meta"]["model"] == "gpt-6-luna"
        return json.dumps(r["output"], ensure_ascii=False)


def process(job):
    suite, key, mode, end = job
    from mem0.memory import main
    from mem0.configs import prompts

    assert version("mem0ai") == "2.2.1"
    folder = ROOT / suite / key
    if mode == "run" and (folder / "search.json").exists():
        return
    rows = read(folder / "source.json")
    spec = read(ROOT / suite / "spec.json")["history"][key]
    plan = list(batches(suite, rows))
    assert digest(rows) == spec["source"] and digest(plan) == spec["batches"]
    writer = Writer(mode)
    encoder = Encoder()
    instruction = {
        "long": "Preserve user facts, events, preferences, dates and updates, distinguishing user statements from the assistant’s responses and recommendations.",
        "life": "These are dated personal activity records. Preserve concrete events, actors, objects, times and changes. Attribute each fact to its actual speaker or source, not automatically to the user.",
        "beam": "Preserve concrete details of this dialogue, user goals, instructions, revisions, and relevant assistant responses. Distinguish the speakers and preserve temporal order.",
        "replay": "Preserve the user profile, personal facts, preferences, experiences and changes in order. Attribution and earlier context matter. Do not invent dates.",
    }[suite]
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        cfg = dict(
            vector_store=dict(
                provider="qdrant",
                config={"path": temp + "/vectors", "embedding_model_dims": 384},
            ),
            history_db_path=temp + "/mem0.db",
        )
        with (
            patch.object(main.EmbedderFactory, "create", return_value=encoder),
            patch.object(main.LlmFactory, "create", return_value=writer),
        ):
            mem = main.Memory.from_config(cfg)
        for i, (day, batch) in enumerate(plan[:end]):
            if STOP.is_set():
                break
            writer.dest = folder / f"{i:04d}"
            cached = (writer.dest / "result.json").is_file()
            stamp = day if day != "Unknown" else "undated"
            template = functools.partial(
                prompts.generate_additive_extraction_prompt,
                timestamp=day,
                current_date=day,
            )
            with patch.object(main, "generate_additive_extraction_prompt", template):
                response = mem.add(
                    batch,
                    user_id=key,
                    infer=True,
                    metadata={"created_at": stamp, "session": i},
                    prompt=instruction,
                )
            texts = [v["memory"] for v in response["results"]]
            assert set(texts) <= {
                x["text"] for x in read(writer.dest / "result.json")["output"]["memory"]
            }
            fixed(
                writer.dest / "stored.json", dict(date=day, n=len(batch), texts=texts)
            )
            if mode != "replay" and not cached:
                print(
                    "saved",
                    suite,
                    key,
                    i + 1,
                    len(plan),
                    len(texts),
                    time.strftime("%T"),
                    flush=True,
                )
        if mode == "recover" or STOP.is_set():
            close_memory(mem)
            return
        searches = {}
        for q, row in read(PANELS / suite / "blind.json").items():
            if name(row["user"]) != key:
                continue
            hits = mem.search(row["retrieval"], top_k=200, filters={"user_id": key})[
                "results"
            ]
            assert all(h["user_id"] == key for h in hits)
            searches[q] = [
                dict(
                    text=h["memory"],
                    date=h["created_at"][:10],
                    session=h["metadata"]["session"],
                    score=round(h["score"], 6),
                )
                for h in hits
            ]
        assert searches
        fixed(folder / "search.json", searches)
        close_memory(mem)
    print("complete", suite, key, len(searches), flush=True)


def close_memory(mem):
    mem.vector_store.client.close()
    if mem._entity_store is not None:
        mem._entity_store.client.close()
    mem.db.connection.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["prepare", "run", "recover", "replay"])
    p.add_argument("--workers", type=int, choices=range(1, 17), default=1)
    p.add_argument("--suites", choices=SUITES, nargs="+", default=SUITES)
    args = p.parse_args()
    if not __debug__:
        raise RuntimeError("checks require assertions")
    assert len(set(args.suites)) == len(args.suites)
    with (ROOT / "process.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        todo = []
        targets = {}
        if args.stage in ("run", "recover"):
            assert not (ROOT / "halt").exists(), "provider halted"
        if args.stage == "recover":
            spec = registration()
            assert args.workers <= spec["workers"]
            for path in spec["eligible"]:
                suite, key, index = path.split("/")
                check_prior(ROOT / path)
                assert (suite, key) not in targets
                if not (ROOT / path / "stored.json").exists():
                    targets[suite, key] = int(index) + 1
        for suite in args.suites:
            for k, x in prepare(suite).items():
                if args.stage == "run" and (ROOT / suite / k / "search.json").exists():
                    continue
                if args.stage == "recover" and (suite, k) not in targets:
                    continue
                todo.append((targets.get((suite, k), x["n"]), x["chars"], suite, k))
        if args.stage == "prepare":
            return
        jobs = [(s, k, args.stage, n) for n, _, s, k in sorted(todo)]
        print("pending histories", len(jobs), "workers", args.workers, flush=True)
        if not jobs:
            return
        ctx = multiprocessing.get_context("spawn")
        stop, consecutive = ctx.Event(), ctx.Value("i", 0)
        errors = []
        with ProcessPoolExecutor(
            args.workers, mp_context=ctx, initializer=initialize, initargs=(stop, consecutive)
        ) as pool:
            active = {}
            while active or (jobs and not stop.is_set()):
                while jobs and len(active) < args.workers and not stop.is_set():
                    job = jobs.pop()
                    active[pool.submit(process, job)] = job
                if not active:
                    break
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for f in done:
                    job = active.pop(f)
                    try:
                        f.result()
                    except Exception as e:
                        stop.set()
                        print("ERROR", job, repr(e)[:360], flush=True)
                        errors.append(job)
        assert not errors and not stop.is_set() and not jobs, errors


if __name__ == "__main__":
    main()
