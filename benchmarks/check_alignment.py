"""Offline regressions for the replay gates, including AMB's empty context behavior."""

import tempfile
from pathlib import Path
from types import SimpleNamespace

from alignment_amb import (
    ROOT,
    Replay,
    NoMemoryProvider,
    RAGMode,
    Query,
    get_dataset,
    require,
)


class Unused:
    model_id = "offline-check"

    def generate(self, *args):
        raise AssertionError("model call in offline regression")


def check_empty():
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        ds = get_dataset("personamem")
        q = Query("test", "Pick one.", [], ["a"])
        ds.load_queries = lambda *args, **kwargs: [q]
        ds.load_documents = lambda *args, **kwargs: []
        ds.isolation_unit = None
        for ctx, expected in [("", False), ("record", True)]:
            rows = [dict(query_id=q.id, context=ctx, answer="(A)")]
            r = Replay(Path(folder), rows, Unused()).run(
                ds,
                "32k",
                NoMemoryProvider(),
                RAGMode(Unused()),
                skip_ingestion=True,
                skip_answer=True,
            )
            require(r.results[0].correct is expected, "empty context behavior changed")
            print(repr(ctx), r.results[0].judge_reason)


def check_rubric():
    ds = get_dataset("beam")
    votes = iter([0, 0.5, 1])
    calls = []

    class Scores:
        def generate(self, prompt, schema):
            calls.append(prompt)
            return {"score": next(votes), "reason": "fixture"}

    example = SimpleNamespace(
        query_id="fixture",
        meta=dict(question_category="event_ordering", rubric=["red", "green", "blue"]),
        query="Order?",
        answer="blue, red, green",
        gold_answers=[],
    )
    score = ds.score_result(example, Scores())
    require(score == 0.5 and len(calls) == 3, "missing point")
    for x, p in zip(example.meta["rubric"], calls, strict=True):
        require("should mention: " + x in p, "order criterion")
    print("BEAM independent rubric calls", len(calls), score)


if __name__ == "__main__":
    check_empty()
    check_rubric()
