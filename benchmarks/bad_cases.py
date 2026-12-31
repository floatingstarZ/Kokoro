"""Offline error analysis. Never submit requests or change existing score records."""

import argparse
import ast
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import mean
from method_failures import diagnose

HERE = Path(__file__).resolve().parent
B = HERE.parent / ".kokoro/benchmarks"
T = B / "bad-cases"
A = HERE / "leaderboard/references.js"
SUITES = ("long", "locomo", "replay", "beam", "life")
METHODS = ("none", "workspace", "upstream", "mem0", "rawrag", "dense15")
REV = "a8076d5608c93ba2a28983cd78aa99b01a163ae7"
HASHES = {
    "questions_32k.csv": "cccd34cf53e0bc4d9536c04cff5ca045156d9a4e227e83327112482840bbc93c",
    "shared_contexts_32k.jsonl": "217247ebfec9e8442fc53570c795ab69f21aad08745f7de78d9beab51b122d4a",
}


def digest(obj):
    return sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def read(file):
    return json.loads(file.read_bytes())


def rows(file):
    with file.open(newline="") as f:
        return list(csv.DictReader(f))


def persona():
    for name, digest in HASHES.items():
        assert sha256((T / name).read_bytes()).hexdigest() == digest
    with (T / "shared_contexts_32k.jsonl").open() as f:
        contexts = {
            k: [f"[{t['role'].upper()}] {t['content'].strip()}" for t in turns]
            for line in f
            for k, turns in json.loads(line).items()
        }
    questions = rows(T / "questions_32k.csv")
    idx = {x["question_id"]: x for x in questions}
    assert len(idx) == len(questions)
    return contexts, idx


def folders(s, m):
    if m in METHODS[:3]:
        return B / "mini700/inference", B / "mini700/judge-v1"
    if m == "dense15":
        root = B / "ablation700/qa" / s
    else:
        root = (B / "hsops/qa140" if s == "locomo" else B / "complete/qa") / m
    return root / "infer", root / "judge"


def contexts(s):
    out = {"dense15": read(B / "ablation700/inputs" / s / "context.json")}
    for m in ("rawrag", "mem0"):
        folder = (
            B / "complete" / m / s
            if s != "locomo"
            else B / "hsops" / ("mem0-140" if m == "mem0" else "rawrag140")
        )
        out[m] = read(folder / "context.json")
    return out


def receipt(folder, key, stage, origins):
    record = read(folder / "calls" / (key + ".json"))
    spec = record["spec"]
    attempts = record["attempts"]
    assert attempts[-1]["status"] == "ok" and spec["stage"] == stage
    assert digest(spec) == key and digest(attempts) == record["digest"]
    n = str(len(attempts))
    raw = folder / "raw" / key / n / "request.json"
    if raw.is_file():
        p = read(raw)["params"]
        origin = "raw"
    else:
        exchange = read(folder / "exchange" / key / (n + ".json"))
        p = exchange["request"]
        origin = exchange["requestOrigin"]
    origins[stage + "_" + origin] += 1
    text = p["input"][0]["text"]
    assert sha256(text.encode()).hexdigest() == spec["input"], key
    return text, attempts[-1]["output"]


def grade(row, case, gold, context, origins):
    s, m, k = row["suite"], row["method"], row["qid"]
    reader, judge = folders(s, m)
    text, answer = receipt(reader, row["reader"], "infer", origins)
    assert case["query"] in text and context in text and (context or m == "none"), (m, k)
    if s == "locomo":
        assert "The question is being asked on: " + case["meta"]["query_timestamp"] in text
    keys = row["judge"].split()
    target = gold["answers"]
    grades = []
    if s == "replay":
        assert not keys
        value = answer["choice"].strip().strip("(). ").lower()
        assert value in ("a", "b", "c", "d")
        score = int(value == target[-1].strip().strip("(). ").lower())
    else:
        value = answer["answer"]
        rubric = gold["meta"].get("rubric", [])
        assert len(keys) == (len(rubric) if s == "beam" else 1), (k, len(keys))
        for i, key in enumerate(keys):
            prompt, out = receipt(judge, key, "judge", origins)
            assert case["query"] in prompt and value in prompt, (m, k, "judge linkage")
            if s == "beam":
                assert rubric[i] in prompt and out["score"] in (0, 0.5, 1)
            else:
                assert str(target[0]) in prompt and type(out["correct"]) is bool, (m, k, "gold")
            grades.append(out)
        score = mean(o["score"] for o in grades) if s == "beam" else int(grades[0]["correct"])
    assert abs(score - float(row["score"])) < 1e-10 and int(row["invalid"]) == 0, (k, m)
    return dict(value=value, score=score, grades=grades, reader=row["reader"], keys=keys)


def normal(x):
    return " ".join(x.casefold().split())


def past_cutoff(turns, end, ctx):
    # Conservative lower bound. A contiguous 64-character prefix must be absent
    # from the entire permitted prefix. Matching paraphrases is out of scope.
    allowed = normal(" ".join(t[0] for t in turns[:end]))
    body = normal(ctx)
    for pos, (t, _, _) in enumerate(turns[end:], end + 1):
        phrase = normal(re.sub(r"^\[\w+\]\s*(?:(?:User|Assistant):\s*)?", "", t))[:64]
        if len(phrase) == 64 and phrase not in allowed and phrase in body:
            return [pos, phrase]
    return None


def compute():
    original, questions = persona()
    exclusions = read(B / "alignment/src/memory_bench/dataset/locomo_fixed_exclusions.json")
    ledger = rows(HERE.parent / "research/memory/Notes/Mini700-five.csv") + rows(
        B / "ablation700/qa/ledger.csv"
    )
    idx = {(r["suite"], r["qid"], r["method"]): r for r in ledger}
    assert len(idx) == len(ledger) == 4200
    panels = read(HERE / "mini700.lock.json")["panels"]
    out = []
    origins = Counter()
    dates = {}
    selected = {}
    for s in SUITES:
        folder = B / "mini700" / s
        blind = read(folder / "blind.json")
        gold = read(folder / "gold.json")
        h = read(folder / "history.json")
        extra = contexts(s)
        assert digest(gold) == panels[s]["gold"]
        assert (
            digest({k: {a: b for a, b in t.items() if a != "trace"} for k, t in blind.items()})
            == panels[s]["blind"]
        )
        ids = panels[s]["ids"]
        assert len(ids) == len(set(ids)) == 140 and set(ids) == blind.keys() == gold.keys()
        if s == "long":
            coverage = diagnose(blind, h, ids)
        for k in ids:
            case = blind[k]
            turns = h[case["user"]]
            contexts_by_m = {m: case[m] if m in case else extra[m][k] for m in METHODS}
            flags = {}
            if s == "locomo":
                ds = sorted({x[2] for x in turns})
                date = case["meta"]["query_timestamp"]
                flags = dict(excluded=k in exclusions, early=date < ds[-1])
                dates[case["user"]] = [ds.index(date) + 1, len(ds), date[:10], ds[-1][:10]]
            if s == "replay":
                ref = questions[k]
                uid = ref["shared_context_id"]
                assert uid == case["user"] and original[uid] == [x[0] for x in turns]
                assert ref["correct_answer"].strip("() ") == gold[k]["answers"][-1]
                assert case["query"] == case["retrieval"] + "\n\n" + "\n".join(
                    ast.literal_eval(ref["all_options"])
                )
                end = int(ref["end_index_in_shared_context"])
                assert 0 <= end <= len(turns)
                spans = [past_cutoff(turns, end, contexts_by_m[m]) for m in METHODS]
                flags = dict(end=end, beyond=len(turns) - end, seen=[v[0] if v else 0 for v in spans])
            runs = []
            for m in METHODS:
                row = idx[s, k, m]
                assert row["user"] == case["user"] and row["group"] == case["group"]
                runs.append(grade(row, case, gold[k], contexts_by_m[m], origins))
            out.append([s, k, case["group"], [a["score"] for a in runs], flags])
            if k in DETAILS:
                selected[k] = detail(s, k, turns, case, gold[k], contexts_by_m, runs)
    assert selected.keys() == DETAILS.keys()
    assert len(dates) == 10 and all(v[0] == 9 and v[2] < v[3] for v in dates.values())
    assert sum(x[4].get("excluded", False) for x in out) == 5
    assert sum(any(x[4].get("seen", [])) for x in out) == 73
    assert sum(x[4].get("beyond", 0) > 0 for x in out) == 140
    return dict(
        methods=METHODS,
        rows=out,
        origins=origins,
        dates=dates,
        cases=selected,
        persona=REV,
        coverage=coverage,
    )


# Curated examples are identified up front. Only bounded public source fragments,
# final answers and rubric feedback may be embedded. No hidden model reasoning.
DETAILS = {
    "aae3761f": (
        [
            (59, "four hours to drive there"),
            (71, "five hours to get there"),
            (301, "six hours to Washington"),
        ],
        "four hours to drive there|five hours to get there|six hours to Washington|Outer Banks|Tennessee",
    ),
    "69fee5aa": (
        [(145, "total of 37 coins"), (376, "just added a new coin")],
        "37 pre-1920|total of 37|1915-S Barber quarter",
    ),
    "184da446": (
        [(13, "currently on page 200"), (452, "now on page 220")],
        "page 220|page 200|Nearly Everything",
    ),
    "8cf51dda": (
        [(383, "Objectives:"), (383, "To develop biomarkers")],
        "Objectives:|To develop biomarkers|molecular subtypes",
    ),
    "41275add": (
        [(256, "How to Sit Properly at a Desk")],
        "Mayo Clinic|UfOvNlX9Hh0|How to Sit Properly",
    ),
    "conv-48_q87": (
        [(136, "Bali last year"), (516, "also in Rio de Janeiro"), (615, "meditation in Thailand")],
        "Bali|Rio de Janeiro|Thailand",
    ),
    "15_temporal_reasoning_0": (
        [(117, "I got on April 30"), (117, "size 11.5 on May 1")],
        "April 30|May 1",
    ),
    "a9d57942-e8ab-4da3-8d7c-215e6fc4f72c": (
        [
            (165, "After attending a writing workshop"),
            (166, "That sounds like a transformative experience"),
        ],
        "That sounds like a transformative experience",
    ),
    "8aef76bc": (
        [(2, "Seal the vase with Mod Podge or another sealant")],
        "Mod Podge|sealant|newspaper",
    ),
    "e66b632c": (
        [
            (32, "27 minutes and 45 seconds"),
            (485, "shaved off about a minute and a half"),
            (491, "26 minutes and 30 seconds"),
        ],
        "27 minutes|26 minutes|27:45|26:30",
    ),
    "a96c20ee_abs": (
        [(178, "a poster on my thesis research"), (518, "Harvard University")],
        "thesis research|Harvard University|undergrad course",
    ),
    "4dfccbf8": (
        [(404, "I just started taking ukulele lessons"), (406, "struggling with is fingerpicking")],
        "started taking ukulele|fingerpicking|ukulele lessons",
    ),
    "于晓薇_q18": (
        [
            (3263, "just set up a monthly investment"),
            (4392, "execution of the medical fund"),
            (4399, "Global Healthcare Fund"),
        ],
        "Asia Healthcare|medical fund fixed investment|Global Healthcare",
    ),
    "1_event_ordering_1": (
        [(41, "transaction CRUD endpoints")],
        "transaction CRUD|integration tests?|Gunicorn",
    ),
    "b46e15ed": (
        [(270, "24-Hour Bike Ride"), (455, "Books for Kids")],
        "24-Hour Bike Ride|Books for Kids",
    ),
    "6c4bc600-04c0-41be-841a-a1e149edd522": (
        [(6, "detailed book review"), (33, "I lost interest quickly")],
        "book review|lost interest|writing formal",
    ),
}


def excerpt(text, needle):
    text = " ".join(text.split())
    i = text.index(needle)
    a = max(i - 55, 0)
    b = i + len(needle) + 73
    return ("…" if a else "") + text[a:b] + ("…" if b < len(text) else "")


def detail(s, k, turns, case, gold, ctx, runs):
    anchors, pattern = DETAILS[k]
    source = []
    for pos, needle in anchors:
        text, role, date = turns[pos - 1]
        speaker = text.split(":", 1)[0] if s == "locomo" else role if s == "long" else ""
        source.append([pos, " · ".join(filter(None, (date[:10], speaker))), excerpt(text, needle)])
    for m, item in zip(METHODS, runs, strict=True):
        text = " ".join(ctx[m].split())
        matches = {}
        for hit in re.finditer(pattern, text, re.I):
            matches.setdefault(hit[0].lower(), hit[0])
        item["passages"] = [excerpt(text, x) for x in list(matches.values())[:3]]
    if k == "aae3761f":
        assert all(t in ctx["upstream"] for _, t in anchors)
        runs[2]["passages"] = [excerpt(ctx["upstream"], t) for _, t in anchors]
    if k == "8cf51dda":
        slot = json.loads(ctx["workspace"].split("\n", 1)[1])["candidates"]["B"]["text"]
        assert case["trace"]["trace"]["B"]["ids"] == [383]
        assert (
            len(slot) == 499
            and "Objectives:" not in ctx["workspace"]
            and turns[382][0].index("Objectives:") == 581
        )
        runs[1]["passages"] = [slot]
    if k == "41275add":
        store = B / "complete/mem0/long" / sha256(k.encode()).hexdigest()[:24]
        texts = [t for f in store.glob("*/stored.json") for t in read(f)["texts"]]
        assert len(texts) == 198 and len(read(store / "search.json")[k]) == 96
        assert not any(re.search("UfOvNlX9Hh0|How to Sit Properly at a Desk", t, re.I) for t in texts)
        assert "Mayo Clinic" in ctx["mem0"]
    if k == "8aef76bc":
        store = B / "complete/mem0/long" / sha256(k.encode()).hexdigest()[:24]
        texts = [fact for file in store.glob("*/stored.json") for fact in read(file)["texts"]]
        assert (
            read(store / "source.json") == turns
            and len(texts) == 193
            and len(read(store / "search.json")[k]) == 56
        )
        assert not any(re.search("vase|sealant|mod podge|newspaper", t, re.I) for t in texts)
    if k == "15_temporal_reasoning_0":
        assert runs[1]["value"] == "1 day." and runs[4]["value"] == "1 day passed."
        assert [runs[i]["score"] for i in (1, 4)] == [0.75, 0.5]
    if k == "conv-48_q87":
        assert k in read(B / "alignment/src/memory_bench/dataset/locomo_fixed_exclusions.json")
    if k == "a9d57942-e8ab-4da3-8d7c-215e6fc4f72c":
        assert past_cutoff(turns, 165, ctx["rawrag"])[0] == 166
    example = dict(
        question=case["query"],
        target=gold["answers"][-1],
        source=source,
        date=case["meta"].get("query_timestamp", "")[:10],
        rubric=gold["meta"].get("rubric", []),
        runs=runs,
        pattern=pattern,
    )
    assert not re.search(r"/Users/|Bearer |threadId|api_key", json.dumps(example), re.I)
    return example


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Checks require Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = json.loads(json.dumps(compute()))
    print(result["origins"])
    block = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    text = A.read_text()
    board = json.loads(text[18:-2])
    if args.write:
        key = '"badCases": '
        if key in text:
            left, tail = text.split(key)
            _, end = json.JSONDecoder().raw_decode(tail)
            text = left + key + block + tail[end:]
        else:
            text = text.rstrip().removesuffix("};").rstrip() + ",\n  " + key + block + "\n};\n"
        board["badCases"] = result
        assert json.loads(text[18:-2]) == board
        A.write_text(text)
    assert board["badCases"] == result
    print("4200 grades verified across 700 questions")
