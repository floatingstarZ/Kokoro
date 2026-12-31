"""Reuse the pinned Mini700 reader and judge without writing a leaderboard cell."""

import os
import argparse
import mini700_run as m
from memory_bench.memory.hindsight import _format_results, _as_recall_response

LAB = m.OUT.parent / "hs-case"
QID = "4dfccbf8"


def call(stage, model, cap, live):
    ((prompt, schema),) = cap.tasks
    spec = dict(prompt=prompt, schema=schema, model=model)
    m.fixed(LAB / (stage + "-request.json"), spec)
    output = LAB / (stage + "-response.json")
    if not output.exists():
        if not live:
            raise RuntimeError("Missing result. Use --run to make live calls.")
        n = 1
        while (LAB / "raw" / stage / str(n)).exists():
            n += 1
        m.wire.install(m.experiment)
        with m.wire.capture(LAB, stage, n) as raw:
            answer = m.invoke(prompt, schema, model)
            frames = m.wire.hashes(raw)
            assert set(frames) == {"request", "response"}
        m.fixed(output, dict(answer, frames=frames, n=n))
    result = m.read(output)
    assert m.wire.hashes(LAB / "raw" / stage / str(result["n"])) == result["frames"]
    assert result["meta"]["model"] == model and result["status"] == "ok"
    m.check_output(schema, result["output"])
    return result["output"]


def main(live):
    os.umask(0o077)
    ds = m.a.get_dataset(m.a.NAMES["long"])
    q = m.read(LAB / "source.json")
    c = m.read(m.OUT / "long/blind.json")[QID]
    assert q["query"] == c["query"] == c["retrieval"] and q["date"] == c["meta"]["query_timestamp"]
    result = m.read(LAB / "recall.json")["data"]
    # Use fact text and dates only, omitting document/chunk identifiers and source bodies.
    docs = _as_recall_response(
        dict(
            results=[
                dict(x, type=x.get("fact_type") or x.get("type"), chunk_id=None) for x in result["results"]
            ]
        )
    )
    blocks = _format_results(docs.results)
    context = "\n\n".join(f"## Memory {i}\n{v}" for i, v in enumerate(blocks, 1))
    assert context and not any(x in context for x in ["_answer_", QID, "gold_answers"])
    m.fixed(
        LAB / "context.json",
        dict(text=context, tokens=m.a.count_tokens(context), ids=[x.id for x in docs.results]),
    )

    def render(query, context, meta=None):
        return ds.build_rag_prompt(query, context, ds.task_type, "s", None, meta)

    cap = m.Capture()
    m.a.RAGMode(cap).answer_from_context(
        q["query"], context, ds.task_type, dict(c["meta"], _prompt_fn=render)
    )
    response = call("reader", m.READER, cap, live)
    g = m.read(m.OUT / "long/gold.json")[QID]
    cap = m.Capture()
    fn = ds.get_judge_prompt_fn(g["meta"]["question_type"], meta=g["meta"])
    m.a.GeminiJudge(llm=cap).score(q["query"], response["answer"], g["answers"], fn)
    judged = call("judge", m.JUDGE, cap, live)
    print("Reader:", response["answer"], "Judge:", judged["correct"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--run", action="store_true")
    main(p.parse_args().run)
