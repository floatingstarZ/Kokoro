"""Replay two stages through the unmodified AMB EvalRunner. Offline by default."""

import argparse
import hashlib
import json
import logging
import subprocess
import sys
import tempfile
import threading
import types
from datetime import datetime
from pathlib import Path

import codex_amb as upstream
import matrix_reader as m
from matrix_reader import digest, read, require, save, sha

ROOT = upstream.LAB / "alignment"
SRC = ROOT / "src"
PLAN = sha((m.HERE / "ALIGNMENT_PLAN.md").read_bytes())
NAMES = dict(
    zip(m.SUITES, ["longmemeval", "locomo", "personamem", "beam", "lifebench"])
)
LOCK = threading.Lock()


def git(*args):
    return subprocess.check_output(["git", "-C", upstream.REVIEW / "amb.git", *args])


def check_source():
    paths = set()
    for row in (
        git(
            "ls-tree",
            "-r",
            upstream.SHA,
            "src/memory_bench",
            "uv.lock",
            "pyproject.toml",
        )
        .decode()
        .splitlines()
    ):
        _, _, oid, name = row.split()
        data = (ROOT / name).read_bytes()
        require(
            hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() == oid, name
        )
        paths.add(ROOT / name)
    require(set(SRC.rglob("*.py")) <= paths, "untracked module")


check_source()
sys.path.insert(0, str(SRC))
# Avoid importing all optional live providers (mem0, etc.) for an offline replay.
pkg = types.ModuleType("memory_bench.memory")
pkg.__path__ = [str(SRC / "memory_bench/memory")]
sys.modules[pkg.__name__] = pkg
from memory_bench.dataset import get_dataset
from memory_bench.judge import GeminiJudge
from memory_bench.llm.base import LLM
from memory_bench.memory.none import NoMemoryProvider
from memory_bench.models import Query
from memory_bench.modes.rag import RAGMode
from memory_bench.runner import EvalRunner
from memory_bench.utils import count_tokens


def frozen(path, obj):
    if path.exists():
        require(read(path) == obj, f"drift in {path.name}")
    else:
        save(path, obj)


def inputs():
    panels = json.loads((m.HERE / "leaderboard/references.js").read_text()[18:-2])[
        "matrix"
    ]["panels"]
    for suite in NAMES:
        ids = sorted(m.load_panel(suite))
        archive, ref = upstream.blob(panels[suite]["upstream"]["path"])
        index = upstream.index(archive["results"], "query_id")
        rows = [index[q] for q in ids]
        require(
            all(
                r["answer"]
                and r["context"]
                and count_tokens(r["context"]) == r["context_tokens"]
                for r in rows
            ),
            suite,
        )
        yield suite, archive["split"], rows, ref


class Adapter(LLM):
    def __init__(self, role, run):
        self.role = role
        self.model = "gpt-6.1-sol" if role == "judge" else "gpt-6-luna"
        self.run = run
        self.errors = []
        self.keys = []

    @property
    def model_id(self):
        return "codex:" + self.model

    def generate(self, prompt, schema):
        try:
            props = {k: v for k, v in schema.properties.items() if k != "reasoning"}
            spec = dict(
                type="object",
                properties=props,
                required=list(props),
                additionalProperties=False,
            )
            path = ROOT / "schemas" / (digest(spec) + ".json")
            with LOCK:
                frozen(path, spec)
            cfg = m.spec(str(ROOT / self.role), self.model, prompt)
            cfg.update(plan=PLAN, schema=spec, amb=upstream.SHA)
            cfg["flags"] += ["--output-schema", str(path)]
            key = digest(cfg)

            def parse(s):
                try:
                    d = json.loads(s)
                    if set(d) != set(props):
                        return
                    for k, v in d.items():
                        if k == "score":
                            if type(v) not in (int, float) or v not in (0, 0.5, 1):
                                return
                        elif k == "correct":
                            if type(v) is not bool:
                                return
                        elif not isinstance(v, str) or not v.strip():
                            return
                    return d
                except (ValueError, TypeError, AttributeError):
                    return

            result = m.cached(cfg, prompt, run=self.run, validate=parse)
            attempts = result["attempts"]
            require(
                1 <= len(attempts) <= 3
                and all(
                    a["status"] != "ok" or not parse(a["answer"]) for a in attempts[:-1]
                ),
                "attempts",
            )
            last = attempts[-1]
            out = parse(last.get("answer", ""))
            require(last["status"] == "ok" and out, f"invalid response {key}")
            self.keys.append(key)
            if self.role == "reader":
                out["reasoning"] = ""
            return out
        except Exception as exc:
            self.errors.append(
                str(exc)
            )  # BEAM catches Exception and otherwise silently returns 0.
            raise


class Replay(EvalRunner):
    def __init__(self, path, rows, judge):
        super().__init__(path)
        self.cached_rows = [
            {"query_id": r["query_id"], "context": r["context"], "answer": r["answer"]}
            for r in rows
        ]
        self._judge = GeminiJudge(llm=judge)

    def _get_judge(self, dataset):
        return self._judge

    def _load_previous(self, *args):
        return {"results": self.cached_rows}

    def _merge(self, new_results, *args):
        return new_results  # No prior output in temporary directory.


def evaluate(stage, suite, split, rows, run):
    dataset = get_dataset(NAMES[suite])
    qs = [
        Query(r["query_id"], r["query"], [], r["gold_answers"], meta=dict(r["meta"]))
        for r in rows
    ]
    dataset.load_queries = lambda *args, **kwargs: qs
    dataset.load_documents = lambda *args, **kwargs: []
    dataset.isolation_unit = (
        None  # No documents or live retrieval. One cached context per qid.
    )
    reader, judge = Adapter("reader", run), Adapter("judge", run)
    provider = NoMemoryProvider()
    provider.name = "hindsight-archive"
    provider.concurrency = 4
    with tempfile.TemporaryDirectory(dir=ROOT) as path:
        runner = Replay(Path(path), rows, judge)
        result = runner.run(
            dataset,
            split,
            provider,
            RAGMode(reader),
            skip_ingestion=True,
            skip_answer=stage == "J",
            skip_retrieval=stage == "R",
        )
    require(not judge.errors and not reader.errors, str(judge.errors + reader.errors))
    expected = (
        sum(len(r["meta"]["rubric"]) for r in rows)
        if suite == "beam"
        else (0 if suite == "replay" else len(rows))
    )
    require(
        len(judge.keys) == expected
        and len(reader.keys) == (0 if stage == "J" else len(rows)),
        "missing calls",
    )
    records = {}
    for r, q in zip(result.results, rows, strict=True):
        require(
            r.query_id == q["query_id"]
            and r.context == q["context"]
            and r.query == q["query"]
            and r.context_tokens == q["context_tokens"],
            "input mismatch",
        )
        require(stage == "R" or r.answer == q["answer"], "answer changed")
        records[r.query_id] = dict(
            answer=r.answer,
            score=r.score if r.score is not None else int(r.correct),
            reason=r.judge_reason,
            context_sha=sha(r.context.encode()),
            tokens=r.context_tokens,
        )
    out = dict(
        stage=stage,
        suite=suite,
        split=split,
        reader=reader.model_id if stage == "R" else "archived",
        judge=judge.model_id if judge.keys else "letter",
        accuracy=result.accuracy,
        requests=sorted(reader.keys + judge.keys),
        records=records,
    )
    frozen(ROOT / stage / (suite + ".json"), out)
    print(
        stage, suite, round(result.accuracy * 100, 3), len(out["requests"]), flush=True
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    logging.getLogger().setLevel(logging.WARNING)
    groups = list(inputs())
    manifest = dict(
        plan=PLAN,
        amb=upstream.SHA,
        cli=m.CLI,
        source={
            p.name: sha(p.read_bytes())
            for p in [
                Path(__file__),
                m.HERE / "matrix_reader.py",
                m.HERE / "codex_reader.py",
                m.HERE / "codex_amb.py",
            ]
        },
        panels={
            s: dict(split=split, ids=[r["query_id"] for r in rows], ref=ref)
            for s, split, rows, ref in groups
        },
    )
    if args.run:
        require(
            subprocess.check_output(["codex", "--version"], text=True).strip() == m.CLI,
            "CLI drift",
        )
        if not (ROOT / "manifest.json").exists():
            save(
                ROOT / "manifest.json",
                dict(manifest, frozen_at=datetime.now().astimezone().isoformat()),
            )
    stored = read(ROOT / "manifest.json")
    print(stored.pop("frozen_at"), flush=True)
    require(stored == manifest, "experiment changed")
    for stage in ("J", "R"):
        for s, split, rows, _ in groups:
            evaluate(stage, s, split, rows, args.run)


if __name__ == "__main__":
    main()
