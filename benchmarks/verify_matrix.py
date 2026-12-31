"""Recompute matrix-v1 directly from immutable attempts. Read-only, standard library."""

import argparse
import ast
import hashlib
import json
from fractions import Fraction
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
MATRIX = HERE.parent / ".kokoro/benchmarks/matrix"
LEGACY = MATRIX.parent / "codex-lab/replay"
SUITES = ("long", "locomo", "replay", "beam", "life")
ARMS = ("none", "bm25", "workspace", "dense", "upstream4k", "upstream")


METRICS = ("score", "clean", "supplement")
SUPPLEMENT = hashlib.sha256((HERE / "MATRIX_REPAIR.md").read_bytes()).hexdigest()


def judge_instructions():
    """Read only the frozen prompt literal. No imports from any scoring module."""
    tree = ast.parse((HERE / "matrix_judge.py").read_bytes())
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and getattr(node.targets[0], "id", None) == "INSTRUCTIONS"
        ):
            return ast.literal_eval(node.value)
    raise ValueError("missing judge instructions")


INTRO = judge_instructions()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def fingerprint(data):
    return sha(
        json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    )


def evidence(folder, identifier, **expected):
    check(
        len(identifier) == 64 and all(c in "0123456789abcdef" for c in identifier),
        "bad request ID",
    )
    record = read(folder / f"{identifier}.json")
    spec = record["spec"]
    check(
        fingerprint(spec) == identifier
        and all(spec[k] == v for k, v in expected.items()),
        f"request mismatch {identifier}",
    )
    attempts = record["attempts"]
    check(
        attempts and fingerprint(attempts) == record["sha"],
        f"attempt mismatch {identifier}",
    )
    return spec, attempts[-1]


def text_of(last, reused=False):
    if last["status"] != "ok":
        return ""
    text = last["prediction" if reused else "answer"]
    check(isinstance(text, str) and text.strip(), "empty success")
    return text


def responses(suite, key, panel):
    check(
        panel.keys() == key.keys() and len(key) == (20 if suite == "replay" else 12),
        f"scope {suite}",
    )
    blind = fingerprint(panel)
    out = {q: {} for q in key}
    additions = {q: {} for q in key}
    for arm in ARMS:
        reused = suite == "replay" and arm != "dense"
        folder = LEGACY / "manifests" if reused else MATRIX / suite / "requests"
        manifest = read(folder / f"{arm}.json")
        requests = manifest["requests"]
        check(
            manifest["blind"] == blind and requests.keys() == key.keys(),
            f"manifest {suite} {arm}",
        )
        for qid, rid in requests.items():
            request, last = evidence(
                LEGACY / "runs" if reused else MATRIX / "reader",
                rid,
                suite=suite,
                arm=arm,
                qid=qid,
            )
            out[qid][arm] = text_of(last, reused)
            if (
                suite != "replay"
                and last["status"] == "tool"
                and last["items"] == ["agent_message", "error"]
                and last["exit"] == 0
            ):
                # A supplemental request must have exactly the original prompt and settings.
                repair = {**request, "role": "repair", "supplement": SUPPLEMENT}
                _, retry = evidence(MATRIX / "repair", fingerprint(repair), **repair)
                additions[qid][arm] = text_of(retry)
    return out, additions


def double_judge(suite, qid, row, question, texts, identifiers, *, extra=False):
    """Build both candidate orders from raw text. Validate prompt digests before grading."""
    candidates = sorted(set(texts) - {""}, key=sha)
    width = len(row["rubrics"]) if suite == "beam" else 1
    allowed = (0, 0.5, 1) if suite == "beam" else (0, 1)
    check(candidates and width and len(identifiers) == 2, f"missing judgments {qid}")
    points = dict.fromkeys(candidates, Fraction(0))
    for order, rid in enumerate(identifiers):
        spec, last = evidence(
            MATRIX / "judge", rid, role="judge", suite=suite, qid=qid, order=order
        )
        payload = {
            "question": question,
            "reference": row["gold"],
            "criteria": row.get("rubrics", []),
            "candidates": candidates,
        }
        signature = sha(INTRO + json.dumps(payload, ensure_ascii=False))
        if extra:
            repair = {
                **spec,
                "role": "repair-judge",
                "supplement": SUPPLEMENT,
                "input": signature,
            }
            rid = fingerprint(repair)
            _, last = evidence(MATRIX / "repair-judge", rid, **repair)
        else:
            check(signature == spec["input"], f"judge prompt mismatch {rid}")
        check(last["status"] == "ok", f"incomplete judge {rid}")
        grades = json.loads(last["answer"])
        check(
            type(grades) is list and len(grades) == len(candidates),
            f"candidate count {rid}",
        )
        for text, scores in zip(candidates, grades, strict=True):
            check(
                type(scores) is list
                and len(scores) == width
                and all(type(x) in (int, float) and x in allowed for x in scores),
                f"bad marks {rid}",
            )
            points[text] += sum(map(Fraction, scores)) / (2 * width)
        candidates.reverse()
    return points


def suite_scores(suite):
    folder = LEGACY if suite == "replay" else MATRIX / suite
    key = read(folder / "key.json")
    panel = read(folder / "blind.json")
    first, extras = responses(suite, key, panel)
    marked = {} if suite == "replay" else read(folder / "judgments.json")
    choices = (
        key
        if suite == "replay"
        else {q: r["letter"] for q, r in key.items() if "letter" in r}
    )
    check(marked.keys() == key.keys() - choices.keys(), f"judge scope {suite}")
    rows = {metric: [] for metric in METRICS}
    for qid, row in key.items():
        initial = first[qid]
        revised = initial | extras[qid]
        if qid in choices:
            correct = choices[qid]
            check(
                correct in list("ABCD")
                and (suite == "replay" or row["gold"] == correct),
                f"choice {qid}",
            )
            lookup = {letter: Fraction(letter == correct) for letter in "ABCD"}
            complete = all(text in lookup for text in initial.values())
        else:
            complete = all(initial.values())
            args = (suite, qid, row, panel[qid]["question"])
            lookup = double_judge(*args, initial.values(), marked[qid])
            batch = set(extras[qid].values()) - {""}
            if batch - lookup.keys():
                # If any candidate is new, the supplemental judge saw all distinct
                # nonempty answers from that batch. Preserve first-pass marks on overlap.
                lookup = double_judge(*args, batch, marked[qid], extra=True) | lookup
        original = {a: lookup.get(text, Fraction(0)) for a, text in initial.items()}
        rows["score"].append(original)
        if complete:
            rows["clean"].append(original)
        rows["supplement"].append(
            {a: lookup.get(text, Fraction(0)) for a, text in revised.items()}
        )
    check(rows["clean"], f"empty complete subset {suite}")
    return {
        metric: {arm: 100 * mean(r[arm] for r in records) for arm in ARMS}
        for metric, records in rows.items()
    }, len(rows["clean"])


def compare(ref, scores, counts):
    data = ref.read_text(encoding="utf-8")
    matrix = json.loads(data[data.index("{") :].strip().removesuffix(";"))["matrix"]
    check(matrix["repair"] == SUPPLEMENT, "repair plan mismatch")
    table = matrix["rows"]
    errors = []
    check(set(table) == set(ARMS), "published method set")
    for suite in SUITES:
        check(
            matrix["panels"][suite]["complete"] == counts[suite],
            f"clean denominator {suite}",
        )
    for arm, row in table.items():
        check(set(row["cells"]) == set(SUITES), f"published benchmarks {arm}")
        for metric in METRICS:
            fresh = {suite: scores[suite][metric][arm] for suite in SUITES}
            fresh["overall"] = mean(fresh.values())
            for label, expected in fresh.items():
                value = (row if label == "overall" else row["cells"][label])[metric]
                if type(value) not in (int, float) or abs(
                    expected - Fraction(str(value))
                ) > Fraction(1, 200):
                    errors.append(
                        f"{metric}/{arm}/{label}: {value} vs {float(expected):.8f}"
                    )
    check(not errors, "\n".join(errors))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "reference", nargs="?", type=Path, default=HERE / "leaderboard/references.js"
    )
    args = p.parse_args()
    scores, counts = {}, {}
    for suite in SUITES:
        scores[suite], counts[suite] = suite_scores(suite)
    print("Complete first-pass counts", counts)
    print("metric", "arm", *SUITES, "overall")
    for metric in METRICS:
        for arm in ARMS:
            values = [scores[s][metric][arm] for s in SUITES]
            print(metric, arm, *(f"{float(v):.6f}" for v in [*values, mean(values)]))
    compare(args.reference, scores, counts)
    print(
        "Verified score, clean, supplement (each 30 cells and 6 equal-weight totals, tolerance 0.005 percentage points)."
    )


if __name__ == "__main__":
    main()
