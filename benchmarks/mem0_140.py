"""Mem0 OSS on the locked ten LoCoMo histories. Run using lab/bench/bin/python."""

import os, sys, subprocess, json, tempfile, itertools, time, ast, datetime, functools, hashlib
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ProcessPoolExecutor

os.umask(0o077)
os.environ.update(
    MEM0_TELEMETRY="false",
    HF_HUB_OFFLINE="1",
    TOKENIZERS_PARALLELISM="false",
    OPENBLAS_NUM_THREADS="1",
    OMP_NUM_THREADS="1",
)
HERE = Path(__file__).resolve().parent
BASE = HERE.parent / ".kokoro/benchmarks"
PANEL = BASE / "mini700/locomo"
OUT = BASE / "hsops/mem0-140"
OUT.mkdir(exist_ok=True, parents=True)
os.environ["MEM0_DIR"] = str(OUT / "sdk")
from lab_methods import Encoder
from lab_sources import offline


def read(p):
    return json.loads(p.read_bytes())


def fixed(p, data):
    if p.is_file():
        assert read(p) == data, str(p)
        return
    p.parent.mkdir(exist_ok=True, parents=True)
    with p.open("x") as fp:
        json.dump(data, fp, ensure_ascii=False)


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Writer:
    def generate_response(self, messages, **kwargs):
        d = self.dest
        fixed(d / "messages.json", messages)
        path = d / "result.json"
        if not path.exists():
            if "--run" not in sys.argv:
                raise RuntimeError("missing writer receipt")
            for n in range(2):
                with (d / "transport.log").open("ab") as log:
                    rc = subprocess.run(
                        [
                            BASE / "alignment/env/bin/python",
                            "-B",
                            HERE / "mem0_extract.py",
                            d,
                        ],
                        stdout=log,
                        stderr=log,
                    ).returncode
                if rc == 0:
                    break
                if n == 0:
                    time.sleep(6)
            if rc:
                raise RuntimeError("writer failed " + str(d))
        result = read(path)
        return json.dumps(result["output"], ensure_ascii=False)


def process(uid):
    from mem0.memory import main
    from mem0.configs import prompts
    from importlib.metadata import version

    assert version("mem0ai") == "2.2.1"
    folder = OUT / uid
    if (folder / "search.json").exists():
        return uid
    rows = read(PANEL / "history.json")[uid]
    # Only speaker identity metadata is read before ingestion.
    identities = next(
        c["meta"] for c in read(PANEL / "blind.json").values() if c["user"] == uid
    )
    a, b = [identities[k] for k in ["speaker_a", "speaker_b"]]
    writer = Writer()
    encoder = Encoder()
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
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
        dates = []
        for i, (stamp, turns) in enumerate(itertools.groupby(rows, key=lambda x: x[2])):
            dates.append(stamp)
            batch = [
                dict(
                    role="user" if line.startswith(a + ":") else "assistant",
                    content=line,
                )
                for line, _, _ in turns
            ]
            assert all(t["content"].startswith((a + ":", b + ":")) for t in batch)
            writer.dest = folder / f"{i:02d}"
            prompt = functools.partial(
                prompts.generate_additive_extraction_prompt,
                timestamp=stamp[:10],
                current_date=stamp[:10],
            )
            with patch.object(main, "generate_additive_extraction_prompt", prompt):
                response = mem.add(
                    batch,
                    user_id=uid,
                    infer=True,
                    metadata={"created_at": stamp, "session": i},
                    prompt=f"This is a conversation between {a} (user) and {b} (assistant). Use their actual names to distinguish the two speakers. Preserve facts about both.",
                )
            texts = [v["memory"] for v in response["results"]]
            fixed(
                writer.dest / "stored.json", dict(date=stamp, n=len(batch), texts=texts)
            )
            print(uid, i, len(texts), flush=True)
        assert dates == sorted(set(dates))
        results = {}
        for k, c in read(PANEL / "blind.json").items():
            if c["user"] != uid:
                continue
            start = time.monotonic()
            hits = mem.search(c["retrieval"], top_k=200, filters={"user_id": uid})[
                "results"
            ]
            assert all(
                h.get("user_id") == uid
                and h["created_at"][:10] in {s[:10] for s in dates}
                for h in hits
            )
            results[k] = dict(
                hits=[
                    {x: r[x] for x in ["memory", "created_at", "score"]} for r in hits
                ],
                seconds=round(time.monotonic() - start, 4),
            )
        fixed(folder / "search.json", results)
        mem.vector_store.client.close()
        if mem._entity_store is not None:
            mem._entity_store.client.close()
        mem.db.connection.close()
    return uid


def render():
    path = BASE / "lab/memory-benchmarks/benchmarks/locomo/prompts.py"
    tree = ast.parse(path.read_text())
    func = next(
        t
        for t in tree.body
        if isinstance(t, ast.FunctionDef) and t.name == "_to_human_date"
    )
    env = {"_datetime": datetime.datetime}
    exec(compile(ast.Module([func], type_ignores=[]), str(path), "exec"), env)
    data = {}
    for p in sorted(OUT.glob("conv-*/search.json")):
        for k, x in read(p).items():
            assert k not in data
            hits = sorted(x["hits"], key=lambda h: h["created_at"])
            data[k] = (
                "\n".join(
                    [
                        "The following memories are presented in chronological order (oldest to newest).",
                        "",
                    ]
                    + [
                        f"({env['_to_human_date'](h['created_at'])}) {h['memory']}"
                        for h in hits
                    ]
                )
                if hits
                else ""
            )
    assert data.keys() == read(PANEL / "blind.json").keys()
    fixed(OUT / "context.json", data)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, choices=range(1, 11), default=1)
    p.add_argument("--run", action="store_true")
    p.add_argument("--ids", nargs="+")
    args = p.parse_args()
    users = read(PANEL / "history.json")
    with ProcessPoolExecutor(args.workers, initializer=offline) as pool:
        list(pool.map(process, args.ids or users.keys()))
    if not args.ids:
        render()
