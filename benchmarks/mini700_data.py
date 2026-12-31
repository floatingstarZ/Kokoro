"""Construct a locked five-suite sample without model calls."""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
import json, random, re, sys, time
from codex_amb import LAB, ROOT, blob, index
from codex_reader import read, save, sha, digest, require
import matrix_chat as chat
import matrix_long as longform

OUT = LAB / "mini700"
HERE = Path(__file__).resolve().parent
LOCK = HERE / "mini700.lock.json"
PLAN = sha((HERE / "MINI700_PLAN.md").read_bytes())
SUITES = ["long", "locomo", "replay", "beam", "life"]
ARMS = ["none", "workspace", "upstream"]


def fixed(path, obj):
    if path.exists():
        require(read(path) == obj, "changed " + path.name)
    else:
        save(path, obj)


def group(q):
    m = q["meta"]
    return m.get("question_type") or m.get("category") or m["question_category"]


def pick(s, qs, dev):
    full = Counter(map(group, qs))
    quota = {g: 140 * n // len(qs) for g, n in full.items()}
    for g in sorted(full, key=lambda g: (-(140 * full[g] % len(qs)), g))[
        : 140 - sum(quota.values())
    ]:
        quota[g] += 1
    bins = defaultdict(lambda: defaultdict(list))
    for q in qs:
        if q["id"] not in dev:
            bins[group(q)][q["user_id"]].append(q)

    def aux(q):
        return (
            q["id"].endswith("_abs")
            if s == "long"
            else bool(re.search(r"\bD: ", q["query"]))
            if s == "life"
            else False
        )

    def counts(rows):
        return Counter(q["user_id"] for q in rows)

    users = counts(qs)
    target = sum(map(aux, qs)) * 140 / len(qs)

    def sample(seed):
        rng = random.Random("mini700-v1/" + s + "/" + str(seed))
        out = []
        for g, n in sorted(quota.items()):
            banks = list(bins[g].values())
            rng.shuffle(banks)
            pool = [q for bank in banks for q in rng.sample(bank, len(bank))]
            require(len(pool) >= n, "small stratum")
            u = rng.random()
            out.extend(pool[int((i + u) * len(pool) / n)] for i in range(n))
        hist = counts(out)
        loss = sum(
            abs(hist[k] - v * 140 / len(qs)) for k, v in users.items()
        ) + 2 * abs(sum(map(aux, out)) - target)
        return loss, seed, out

    _, seed, rows = min(sample(i) for i in range(128))
    require(
        len(index(rows, "id")) == 140 and Counter(map(group, rows)) == quota, "sample"
    )
    seen = {q["user_id"] for q in qs if q["id"] in dev}
    return rows, dict(
        seed=seed,
        counts=full,
        quota=quota,
        users=len(users),
        sampleUsers=len(counts(rows)),
        shared=sum(q["user_id"] in seen for q in rows),
        aux=[sum(map(aux, qs)), sum(map(aux, rows))],
        ids=[q["id"] for q in rows],
    )


def retrieve(item):
    import sys

    sys.path.insert(0, str(ROOT / "src"))
    sys.path.append(str(LAB / "lab/bench/lib/python3.12/site-packages"))
    from kokoro.memory import native as n, retrieval as r, workspace as w

    key, query, lines = item
    t = time.perf_counter()
    rec = [
        r.Record(i + 1, body, role, date, "")
        for i, (body, role, date) in enumerate(lines)
    ]
    ids = r.lexical(rec, query)
    by = {x.id: x for x in rec}
    ranked = n.rank(w.DEFAULT, by, ids, {})
    pack, trace = r.packet(rec, query, r.group(ranked, w.DEFAULT["width"]))
    n.score_packet(pack, trace, w.DEFAULT, by, ids, {})
    return key, dict(
        context=n.describe(len(rec) + 1, 0, pack) if trace else "",
        trace=trace,
        ids=ids,
        history=digest(lines),
        elapsed=round(time.perf_counter() - t, 4),
    )


def histories(s, docs, selected):
    by = defaultdict(list)
    for d in docs:
        by[d["user_id"]].append(d)
    turns = {}
    if s in ("beam", "life"):
        turns, _ = longform.histories(s, docs)
    result = {}
    for q in selected:
        uid = q["user_id"]
        if uid in result:
            continue
        bank = by[uid]
        lines = []
        if s == "replay":
            for doc in sorted(bank, key=lambda x: int(x["id"].rsplit("_", 1)[1])):
                for line in re.split(
                    r"\n\n(?=\[(?:SYSTEM|USER|ASSISTANT)\] )", doc["content"]
                ):
                    lines.append(
                        (
                            line,
                            "assistant" if line.startswith("[ASSISTANT]") else "user",
                            "",
                        )
                    )
        elif s in ("long", "locomo"):
            for d in sorted(bank, key=lambda x: datetime.fromisoformat(x["timestamp"])):
                date = d["timestamp"]
                if s == "long":
                    require(date <= q["meta"]["query_timestamp"], "future")
                for turn in json.loads(d["content"]):
                    if s == "long":
                        lines.append((turn["content"], turn["role"], date))
                    else:
                        lines.append(
                            (
                                turn["speaker"]
                                + ": "
                                + turn["text"]
                                + (
                                    " [image caption: " + turn["blip_caption"] + "]"
                                    if turn.get("blip_caption")
                                    else ""
                                ),
                                "user",
                                date,
                            )
                        )
        else:
            if s == "life":
                require(
                    max(d["timestamp"] for d in bank) == q["meta"]["query_timestamp"],
                    "future",
                )
            for line in turns[uid]:
                lines.append(
                    (
                        line,
                        "assistant"
                        if re.match(r"^\[.*?\] Assistant:", line)
                        else "user",
                        "",
                    )
                )
        require(lines and all(x[1] in ("user", "assistant") for x in lines), "history")
        result[uid] = lines
    return result


def prepare(s, conf, pool):
    ds = conf["ref"]["path"].split("/")[1]
    prefix = "data/" + ds + "/" + conf["split"] + "/"
    qs, qref = blob(prefix + "queries.json.gz")
    selected, info = pick(s, qs, set(conf["ids"]))
    run, ref = blob(conf["ref"]["path"])
    require(ref == conf["ref"] and not run["oracle"], "source")
    archive = index(run["results"], "query_id")
    docs, dref = blob(prefix + "documents.json.gz")
    banks = histories(s, docs, selected)
    cases = {}
    gold = {}
    tasks = []
    for q in selected:
        k = q["id"]
        row = archive[k]
        m = q["meta"]
        require(
            row["query"] == q["query"] and row["gold_answers"] == q["gold_answers"],
            "mismatch",
        )
        c = row["context"]
        if s == "long":
            c, _ = chat.clean_context(c, k)
        require(c and not longform.LABEL.search(c), "leak")
        query = m.get("retrieval_query") or q["query"]
        cases[k] = dict(
            query=q["query"],
            retrieval=query,
            user=q["user_id"],
            group=group(q),
            meta={
                a: b
                for a, b in m.items()
                if a in ("query_timestamp", "speaker_a", "speaker_b")
            },
            upstream=c,
        )
        gold[k] = dict(answers=q["gold_answers"], meta=m)
        tasks.append((k, query, banks[q["user_id"]]))
    for k, r in pool.map(retrieve, tasks):
        cases[k]["workspace"] = r.pop("context")
        cases[k]["none"] = ""
        cases[k]["trace"] = r
    path = OUT / s
    fixed(path / "gold.json", gold)
    fixed(path / "history.json", json.loads(json.dumps(banks)))
    if (path / "blind.json").exists():
        old = read(path / "blind.json")
        for k in cases:
            cases[k]["trace"]["elapsed"] = old[k]["trace"]["elapsed"]
    fixed(path / "blind.json", cases)
    info.update(
        refs=[qref, dref, ref],
        split=conf["split"],
        blind=digest(
            {k: {a: b for a, b in c.items() if a != "trace"} for k, c in cases.items()}
        ),
        gold=digest(gold),
    )
    print(
        s,
        info["sampleUsers"],
        info["shared"],
        info["quota"],
        info["aux"],
        sum(not c["workspace"] for c in cases.values()),
        flush=True,
    )
    return info


def main():
    dev = read(LAB / "alignment/manifest.json")
    OUT.mkdir(exist_ok=True)
    with ProcessPoolExecutor(6) as pool:
        panels = {s: prepare(s, dev["panels"][s], pool) for s in SUITES}
    files = [Path(__file__), HERE / "matrix_chat.py", HERE / "matrix_long.py"] + [
        ROOT / "src/kokoro/memory" / n
        for n in ["native.py", "workspace.py", "retrieval.py"]
    ]
    fixed(
        LOCK,
        dict(
            plan=PLAN,
            panels=panels,
            sources={p.name: sha(p.read_bytes()) for p in files},
        ),
    )
    print("LOCK", digest(read(LOCK)))


if __name__ == "__main__":
    main()
