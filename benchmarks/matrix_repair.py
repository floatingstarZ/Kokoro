"""Supplementary sensitivity only. Preserve all first-pass records."""

import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor
from statistics import mean

import matrix_judge as j
import matrix_reader as m

PLAN = m.sha((m.HERE / "MATRIX_REPAIR.md").read_bytes())


def jobs(suite, arms):
    panel = m.load_panel(suite)
    for arm in arms:
        if not (m.ROOT / suite / "requests" / (arm + ".json")).exists():
            continue
        for cfg, prompt in m.jobs(suite, arm, panel):
            f = m.ROOT / "reader" / (m.digest(cfg) + ".json")
            if not f.exists():
                continue
            last = m.cached(cfg, prompt)["attempts"][-1]
            if (
                last["status"] == "tool"
                and last["items"] == ["agent_message", "error"]
                and last["exit"] == 0
            ):
                yield {**cfg, "role": "repair", "supplement": PLAN}, prompt


def process(suite, run=False, workers=3):
    panel, key, runs = j.load(suite)
    additions = {q: {} for q in key}
    proof = {}
    for cfg, prompt in jobs(suite, m.ARMS):
        r = m.cached(cfg, prompt)
        q = cfg["qid"]
        additions[q][cfg["arm"]] = r
        proof[m.digest(cfg)] = m.digest(r)
    grades = {}
    subkeys = {}
    for q, extra in additions.items():
        if not extra:
            continue
        if "letter" in key[q]:
            grades[q] = {
                a: int(j.answer(r) == key[q]["letter"]) for a, r in extra.items()
            }
            continue
        seen = {j.answer(r) for r in runs[q].values()}
        if {j.answer(r) for r in extra.values()} - seen - {""}:
            subkeys[q] = key[q]

    def grade(job):
        cfg, p, obj = job
        cfg = {**cfg, "role": "repair-judge", "supplement": PLAN}
        return cfg["qid"], j.grade((cfg, p, obj), run)

    tasks = list(j.jobs(suite, panel, subkeys, additions))
    mapping = {q: {} for q in key}
    for job in j.jobs(suite, panel, key, runs):
        q = job[0]["qid"]
        g, _ = j.grade(job)
        for t, v in g.items():
            mapping[q].setdefault(t, []).append(mean(v))
    first = {q: set(g) for q, g in mapping.items()}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for q, (g, r) in pool.map(grade, tasks):
            proof[m.digest(r["spec"])] = m.digest(r)
            for t, v in g.items():
                if t not in first[q]:
                    mapping[q].setdefault(t, []).append(mean(v))
    for q, extra in additions.items():
        if not extra or q in grades:
            continue
        grades[q] = {}
        for a, r in extra.items():
            text = j.answer(r)
            vals = mapping[q][text] if text else [0, 0]
            m.require(len(vals) == 2, "incomplete supplemental grade")
            grades[q][a] = mean(vals)
    return (
        grades,
        proof,
        sum(not j.answer(r) for extra in additions.values() for r in extra.values()),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["read", "judge"])
    ap.add_argument("suites", nargs="+", choices=["long", "locomo", "beam", "life"])
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    m.require(
        PLAN in (m.ROOT / "repair.sha").read_text()
        and subprocess.check_output(["codex", "--version"], text=True).strip() == m.CLI,
        "protocol",
    )
    if args.mode == "read":
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(
                pool.map(
                    m.answer,
                    (
                        job
                        for s in args.suites
                        for job in jobs(s, m.ARMS)
                        if (m.ROOT / s / "search/dense.json").exists() or s == "life"
                    ),
                )
            )
    else:
        for s in args.suites:
            grades, _, failed = process(s, True, args.workers)
            print(s, sum(map(len, grades.values())), failed)
