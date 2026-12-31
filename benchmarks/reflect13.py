"""Clean Codex diagnostic, two public Hindsight question banks."""

import ast
import concurrent.futures as cf
import json
import sys

import mini700_capture as wire
import mini700_transport as tr
from mini700_data import retrieve
from sde_mini import D, put

src = D / "hs/hindsight-system-evals/hindsight_system_evals"
out = D / "reflect13"
sys.path.insert(0, str(src))
import corpus

wire.install(tr.experiment)
# This adapter alone uses Hindsight's boolean key instead of AMB's "correct".
original_check = tr.check_output


def check(schema, response):
    if "meets_criteria" not in schema["required"]:
        return original_check(schema, response)
    assert (
        set(response) == {"meets_criteria", "reasoning"}
        and type(response["meets_criteria"]) is bool
        and isinstance(response["reasoning"], str)
    )


tr.check_output = check


def banks():
    # Only the data constructors are needed. No client imports, live server, or judge.
    code = (src / "sources.py").read_text().split("STRATEGY =")[0]
    code = code.replace("datetime.date.today()", "datetime.date(2026,12,29)")
    data = {**vars(corpus)}
    tree = ast.parse(code)
    tree.body = [
        x
        for x in tree.body
        if not isinstance(x, ast.ImportFrom) or x.module == "__future__"
    ]
    exec(compile(tree, str(src / "sources.py"), "exec"), data)
    return [corpus.build(), data["build"]()]


def prepare():
    rows = {}
    for bank in banks():
        lines = [
            (
                ("[" + f.metadata["source"] + "] " if f.metadata else "") + f.text,
                "user",
                "",
            )
            for f in bank.facts
        ]
        for q in bank.questions:
            ctx = retrieve((q.id, q.question, lines))[1]
            ctx.pop("elapsed")
            rows[q.id] = dict(
                question=q.question,
                criteria=q.answer_criteria,
                trap=q.must_not_claim,
                category=q.category,
                workspace=ctx["context"],
                full="\n".join(x[0] for x in lines),
                none="",
                trace=ctx,
            )
        print(len(lines), len(bank.questions))
    exp = json.loads((D / "eval-structure.json").read_text())["operations"]["reflect"][
        "categories"
    ]
    assert len(rows) == 13 and set(rows) == {i for c in exp[:5] for i in c["cases"]}
    put(out / "cases.json", rows)


def call(job):
    key, prompt, judge = job
    dest = out / key
    model = "gpt-6.1-sol" if judge else "gpt-6-luna"
    types = (
        {"reasoning": "string", "meets_criteria": "boolean"}
        if judge
        else {"answer": "string"}
    )
    schema = dict(
        type="object",
        properties={k: dict(type=v) for k, v in types.items()},
        required=list(types),
        additionalProperties=False,
    )
    put(dest / "input.json", dict(prompt=prompt, schema=schema, model=model))
    if (dest / "result.json").exists():
        return
    n = 1 + len(list((out / "raw" / key).glob("*")))
    old = out / "raw" / key / "1"
    if judge and (old / "response.json").exists():
        assert (
            json.loads((old / "request.json").read_text())["params"]["input"][0]["text"]
            == prompt
        )
        parsed = json.loads(
            json.loads((old / "response.json").read_text())["params"]["item"]["text"]
        )
        check(schema, parsed)
        put(
            dest / "result.json",
            dict(
                output=parsed,
                raw=wire.hashes(old),
                attempt=1,
                usage=None,
                recovered=True,
            ),
        )
        return
    with wire.capture(out, key, n) as folder:
        result = tr.invoke(prompt, schema, model)
        hashes = wire.hashes(folder)
        assert {"request", "response"} <= hashes.keys()
        put(dest / "result.json", dict(**result, raw=hashes, attempt=n))
        print(key, result["seconds"], flush=True)


def run(stage, workers):
    rows = json.loads((out / "cases.json").read_text())
    system = next(
        ast.literal_eval(n.value)
        for n in ast.parse((src / "judge.py").read_text()).body
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "_SYSTEM"
    )
    jobs = []
    for k, r in rows.items():
        for a in ["none", "workspace", "full"]:
            question = r["question"]
            key = k + "-" + a
            if stage == "infer":
                jobs.append(
                    (
                        "infer/" + key,
                        "Answer the question using the memory below. If the evidence is insufficient, state what cannot be determined. Be concise.\n\nMemory:\n"
                        + r[a]
                        + "\n\nQuestion: "
                        + question,
                        False,
                    )
                )
            else:
                answer = json.loads((out / "infer" / key / "result.json").read_text())[
                    "output"
                ]["answer"]
                for name, criterion in [
                    ("must", r["criteria"]),
                    (
                        "trap",
                        f"The answer asserts, as currently true, that {r['trap']}.",
                    ),
                ]:
                    if name == "trap" and not r["trap"]:
                        continue
                    prompt = (
                        system
                        + f"\n\n## Context\nQuestion asked: {question}\n\n## Criterion\n{criterion}\n\n## Answer to grade\n{answer}"
                    )
                    jobs.append(("judge/" + key + "-" + name, prompt, True))
    with cf.ThreadPoolExecutor(workers) as pool:
        for i in range(0, len(jobs), workers):
            list(pool.map(call, jobs[i : i + workers]))


if __name__ == "__main__":
    stage = sys.argv[1]
    if stage == "prepare":
        prepare()
    elif stage in ("infer", "judge"):
        run(stage, max(1, min(8, int(sys.argv[2]))))
    else:
        raise SystemExit("prepare | infer N | judge N")
