"""Offline export and independent score replay for the KoKoRo memory board.

No imported experiment runner, network dependency, model call, or application
state change. Building requires the local sealed artifacts. Verification uses
only this checkout and the Python standard library.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import fmean

from memory_atlas import (
    FIRST,
    PREFIX,
    ROOT,
    SECOND,
    SUFFIX,
    SUITES,
    check_export,
    dataset_sources,
    load,
    verify,
)

SUMMARY = ("FileSearch-fs900-final1", "FileSearch-fs2-y528")
CORE = SUITES[:5]
STAGES = ("search", "reader", "judge")
METRICS = ("calls", "attempts", "failures", "inputTokens", "outputTokens", "wall")
FIELDS = (
    "study",
    "method",
    "suite",
    "qid",
    "history",
    "view",
    "score",
    "invalid",
    "phase",
    "task",
    "source",
    "ability",
    "memory_tokens",
    "preview_tokens",
    *(f"{name}_{col}" for name in STAGES for col in METRICS),
)
SNAPSHOTS = ("scores.js", "references.js", "history.js", "board.js")
RAW = re.compile(
    r"/Users/|(?:^|[^\w])(?:sk-[\w-]{22,}|gh[pousr]_\w{22,}|Bearer \w{6,})"
    r"|\.kokoro/(?:shared|state)/|(?:session|thread)Id\"|BEGIN [\w ]*PRIVATE KEY"
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    )


def json_bytes(val):
    return (
        json.dumps(val, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    ).encode()


def maybe_write(path, data):
    if path.is_symlink():
        raise ValueError(f"unexpected symlink {path.name}")
    if not path.is_file() or path.read_bytes() != data:
        path.write_bytes(data)


def write_rows(path, rows):
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    for r in rows:
        for v in r.values():
            if isinstance(v, str) and (v.startswith(("=", "@", "+", "-")) or "\n" in v):
                raise ValueError("not an expected scalar in " + path.name)
        w.writerow(r)
    raw = buf.getvalue().encode()
    assert not RAW.search(raw.decode())
    if path.suffix == ".gz":
        out = io.BytesIO()
        with gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as f:
            f.write(raw)
        raw = out.getvalue()
    maybe_write(path, raw)


def read_rows(path):
    op = gzip.open if path.suffix == ".gz" else open
    with op(path, "rt", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def qid(suite, raw):
    if suite == "life":
        return "life-" + sha(raw.encode())[:24]
    assert re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", raw) and len(raw) < 105
    return raw


def history(raw):
    return sha(raw.encode())[:20]


def grade(v):
    if v is None or v == "":
        return ""
    if v in ("True", "False"):
        return int(v == "True")
    v = float(v)
    assert 0 <= v <= 1
    return v


def sealed(folder):
    a, s, c = [
        load(folder / (name + ".json")) for name in ("answers", "scores", "costs")
    ]
    for record in a, s, c:
        verify(digest(record["rows"]), record["digest"], "row checksum")
    assert s["answers"] == a["digest"]
    assert a["rows"].keys() == s["rows"].keys() == c["rows"].keys()
    if folder.parent.name == "arms":
        study = folder.parent.parent
        verify(
            digest(load(study / "lock.json")),
            load(study / "frozen.json")["digest"],
            "study lock",
        )
        done = load(study / "done.json")
        assert done["lock"] == load(study / "frozen.json")["digest"]
        verify(digest(c), done["receipts"][folder.name], "cost receipt")
        for name in ("scores", "answers"):
            verify(sha((folder / (name + ".json")).read_bytes()), c[name], "cost input")
    return a, s, c


def export_file_rows(home, target, ability):
    store = home / "fs-search"
    first = sorted(store.glob("experiments/*/*/scores.json"))
    second = sorted(store.glob("v2/studies/*/arms/*/scores.json"))
    assert (len(first), len(second)) == (70, 34)
    records, sources = [], []
    for path in first + second:
        folder = path.parent
        if path in first:
            method, study = folder.parent.name, folder.name
        else:
            method, study = folder.name, folder.parent.parent.name
        answers, scores, costs = sealed(folder)
        sources.append(
            {
                "study": study,
                "method": method,
                "n": len(scores["rows"]),
                "answer_rows_sha256": answers["digest"],
                "score_rows_sha256": scores["digest"],
                "cost_rows_sha256": costs["digest"],
            }
        )
        for key, s in sorted(scores["rows"].items()):
            c, a = costs["rows"][key], answers["rows"][key]
            assert s["reader"] == a["key"] and c["memory"] == a["memory"]
            assert key == s["suite"] + "__" + s["id"]
            assert (s["score"] is None) == (s.get("phase") == "before")
            assert all(s[k] == c[k] == a[k] for k in ("id", "bank", "suite"))
            src = s.get("source", "")
            assert (src in ability) == (s["suite"] == "mab")
            values = [
                study,
                method,
                s["suite"],
                qid(s["suite"], s["id"]),
                history(s["bank"]),
                s["view"],
                grade(s["score"]),
                int(s.get("invalid", False)),
                s.get("phase", ""),
                s.get("task", ""),
                src,
                ability.get(src, ""),
                int(c["memory"]),
                int(c["preview"]),
            ]
            for stage in STAGES:
                area = c[stage]
                assert area.get("inputTokens", 0) + area.get(
                    "outputTokens", 0
                ) == area.get("totalTokens", 0)
                values.extend(
                    round(float(area.get(k, 0)), 6)
                    if k == "wall"
                    else int(area.get(k, 0))
                    for k in METRICS
                )
            records.append(dict(zip(FIELDS, values, strict=True)))
    assert len(records) == 27866
    write_rows(target / "file-memory.csv.gz", records)
    write_rows(target / "receipts.csv", sources)
    # Policies that reuse existing answers. No extra Reader or Judge trials.
    choices = []
    for key, x in sorted(load(store / "v2/proof/compiled.json")["rows"].items()):
        suite, name = key.split("__", 1)
        assert x["path"] in ("Q8", "W2")
        choices.append(
            {
                "panel": "D189",
                "policy": "Auto",
                "suite": suite,
                "qid": qid(suite, name),
                "path": x["path"],
            }
        )
    decisions = store / "v2/decisions"
    folder = decisions / "studies/Window45"
    actions, lock, done = [
        load(folder / (n + ".json")) for n in ("decisions", "lock", "done")
    ]
    verify(digest(actions), done["actions"], "window choices")
    verify(digest(lock), done["lock"], "window policy")
    charges = []
    for key, x in sorted(actions.items()):
        suite, name = key.split("__", 1)
        item = lock["items"][key]
        assert x["program"] == item["preview"]["program"]
        assert ("key" in x) == item["preview"]["eligible"]
        usage = dict.fromkeys(("search_" + k for k in METRICS), 0)
        if "key" in x:
            receipt = x["key"]
            assert re.fullmatch("[a-f0-9]{64}", receipt)
            trace = load(decisions / "rpc/search/calls" / (receipt + ".json"))
            assert item["key"] == digest(trace["spec"]) == receipt
            assert digest(trace["attempts"]) == trace["digest"]
            assert trace["attempts"][-1]["output"] == {
                "mode": x["agent"],
                "reason": x["reason"],
            }
            usage.update(
                search_calls=1,
                search_attempts=len(trace["attempts"]),
                search_failures=len(trace["attempts"]) - 1,
            )
            for call in trace["attempts"]:
                usage["search_wall"] += call["wall"]
                for k in ("inputTokens", "outputTokens"):
                    usage["search_" + k] += call.get("usage", {}).get(k, 0)
        charges.append(dict(suite=suite, qid=qid(suite, name), **usage))
        for k, method in (("agent", "WindowAgent"), ("program", "WindowRule")):
            choices.append(
                {
                    "panel": "Window45",
                    "policy": method,
                    "suite": suite,
                    "qid": qid(suite, name),
                    "path": {"open": "W2", "stay": "Index"}[x[k]],
                }
            )
    write_rows(target / "window-choices.csv", charges)
    assert len(choices) == 279
    write_rows(target / "replay-routes.csv", choices)


def export_older(home, notes, target):
    native = home / "hs-native900/result"
    mab = {r["qid"]: r for r in read_rows(native / "mab-items.csv")}
    ability = {r["source"]: r["ability"] for r in mab.values()}
    assert len(ability) == 14
    rows = []
    for path in [
        notes / "Mini700-five.csv",
        home / "ablation700/qa/ledger.csv",
        native / "ledger.csv",
    ]:
        for r in read_rows(path):
            ht = path.parent == native
            suite = r["suite"]
            item = mab[r["qid"]] if suite == "mab" else {}
            rows.append(
                {
                    "method": r.get("method", "native"),
                    "suite": suite,
                    "qid": qid(suite, r["qid"]),
                    "history": history(r["bank"] if ht else r["user"]),
                    "score": grade(r["score"]),
                    "invalid": grade(r["invalid"]),
                    "group": r.get("group", ""),
                    "phase": r.get("phase", ""),
                    "task": r.get("task", ""),
                    "source": item.get("source", ""),
                    "ability": item.get("ability", ""),
                    "memory_tokens": int(r["memory_tokens" if ht else "memory"]),
                    "seconds": r.get("seconds", ""),
                    "input_tokens": r.get("input", ""),
                    "output_tokens": r.get("output", ""),
                    "recall_seconds": r.get("elapsed", ""),
                }
            )
    assert len(rows) == 5100
    write_rows(target / "baselines.csv.gz", rows)
    cuts = (
        (
            native / "ledger.csv",
            "native-retrieval.csv.gz",
            (
                "suite qid view through docs semantic bm25 graph temporal fused reranked final observations "
                "original_query_tokens effective_query_chars query_truncated elapsed embedding_ms rerank_ms memory_tokens invalid score"
            ),
        ),
        (
            notes / "SDE61.csv",
            "sde61.csv",
            "task source tier round arm reused success hidden visible empty_patch memory seconds input output cache attempts",
        ),
        (
            notes / "SDE12.csv",
            "sde12.csv",
            "qid source arm first_success characters seconds input output memory_tokens",
        ),
        (notes / "Reflect13.csv", "reflect13.csv", "qid category arm passed must trap"),
    )
    for path, name, cols in cuts:
        output = []
        for r in read_rows(path):
            record = {k: r[k] for k in cols.split()}
            if path.parent == native:
                record["qid"] = qid(r["suite"], r["qid"])
            output.append(record)
        write_rows(target / name, output)
    return ability


def replay_scores(rows):
    """Rebuild percentages from the exported rows, independent of the app scorer."""
    suites = defaultdict(list)
    update, sources = defaultdict(list), defaultdict(lambda: defaultdict(list))
    invalid = 0
    for r in rows:
        unit = r["suite"]
        assert unit in SUITES
        v = grade(r["score"])
        if float(r["invalid"]):
            assert v == 0
            invalid += 1
        if v == "":
            assert unit == "meme" and r["phase"] == "before"
        elif unit == "meme":
            assert r["phase"] == "after"
            update[r["task"]].append(v)
        elif unit == "mab":
            sources[r["ability"]][r["source"]].append(v)
        else:
            suites[unit].append(v)
    scores = {s: 100 * fmean(values) for s, values in suites.items()}
    if update:
        assert set(update) == {"Abs", "Agg", "Cas", "Del", "ER", "Tr"}
        scores["meme"] = 100 * fmean(fmean(x) for x in update.values())
    if sources:
        assert len(sources) == 4 and sum(map(len, sources.values())) == 14
        dimensions = []
        for k, by_source in sources.items():
            values = {s: fmean(x) for s, x in by_source.items()}
            if k == "Test_Time_Learning":
                rec = values.pop("recsys_redial_full")
                assert all(s.startswith("icl_") for s in values)
                dimensions.append((rec + fmean(values.values())) / 2)
            else:
                dimensions.append(fmean(values.values()))
        scores["mab"] = 100 * fmean(dimensions)
    mi = fmean(scores[k] for k in CORE) if set(CORE) <= scores.keys() else None
    return mi, [scores.get(s) for s in SUITES], invalid


def replay_costs(rows):
    def by(cols):
        return [sum(float(r[k]) for k in cols) for r in rows]

    totals = by([s + "_" + k for s in STAGES for k in ["inputTokens", "outputTokens"]])
    seconds = sorted(by(["search_wall", "reader_wall"]))
    return [
        fmean(totals),
        seconds[math.ceil(0.95 * len(rows)) - 1],
        sum(by(["search_calls"])),
        fmean(by(["memory_tokens"])),
    ]


def matched(a, b, label, eps=1e-6):
    if a is None or b is None:
        verify(a, b, label)
    elif abs(a - b) > eps:
        raise ValueError(f"{label}: {a} != {b}")


def replay(target, book):
    raw = read_rows(target / "file-memory.csv.gz")
    assert len(raw) == 27866 and tuple(raw[0]) == FIELDS
    assert sum(int(r["invalid"]) for r in raw) == 14
    earlier = read_rows(target / "baselines.csv.gz")
    assert len(earlier) == 5100
    runs = defaultdict(dict)
    for r in raw + earlier:
        k = (r.get("study", "baseline"), r["method"])
        q = (r["suite"], r["qid"])
        assert q not in runs[k]
        runs[k][q] = r
    assert len(runs) == 104 + 7
    for f in read_rows(target / "receipts.csv"):
        assert len(runs[(f["study"], f["method"])]) == int(f["n"])
        assert all(
            re.fullmatch("[0-9a-f]{64}", v)
            for k, v in f.items()
            if k.endswith("sha256")
        )
    split = {name: set(runs[name, "W2"]) for name in ("dev", "test", "confirm", "Y528")}
    assert not split["dev"] & split["test"]
    assert all(
        len(split[x]) == n
        for x, n in (("dev", 189), ("test", 711), ("confirm", 300), ("Y528", 528))
    )
    for (panel, method), entry in list(runs.items()):
        if panel == "baseline":
            for name in ("dev", "test"):
                runs[name, method] = {
                    k: r for k, r in entry.items() if k in split[name]
                }
            runs["all", method] = entry
        elif panel == "test":
            runs["all", method] = {**runs["dev", method], **entry}
        elif panel in ("ZFiles", "ZArchive"):
            runs["Z200", method] = entry
    for method in ("Index", "Ask", "FlexF", "Flex", "W2"):
        runs["D189", method] = runs[
            "Days189" if method in ("Index", "Ask") else "dev", method
        ]
    for method in ("Index", "W2"):
        runs["Window45", method] = runs["Days45", method]
    for r in read_rows(target / "replay-routes.csv"):
        current = runs[r["panel"], r["policy"]]
        path = "dev" if r["panel"] == "D189" else "Days45"
        q = (r["suite"], r["qid"])
        assert q not in current
        current[q] = runs[path, r["path"]][q]
    for r in read_rows(target / "window-choices.csv"):
        k = (r["suite"], r["qid"])
        index = runs["Window45", "WindowAgent"]
        index[k] = {**index[k], **r}
    n = cells = 0
    for panel, methods in book["panels"].items():
        for method, reference in methods.items():
            rows = list(runs[panel, method].values())
            label = f"{panel}/{method}"
            verify(len(rows), reference["n"], label + " question count")
            mi, scores, _invalid = replay_scores(rows)
            matched(mi, reference["mi"], label + " Index")
            for s, a, b in zip(SUITES, scores, reference["scores"], strict=True):
                matched(a, b, label + " " + s)
                cells += a is not None
            if reference["costs"] and reference["costs"][0] is not None:
                for metric, a, b in zip(
                    ("tokens", "p95", "search", "memory"),
                    replay_costs(rows),
                    reference["costs"],
                    strict=True,
                ):
                    matched(a, b, label + " " + metric, eps=0.00051)
            n += 1
    print(
        f"{len(raw)} file rows, {len(earlier)} baselines, {n} panel rows, {cells} suite scores"
    )
    return runs


DATA_FILES = (
    "file-memory.csv.gz",
    "receipts.csv",
    "replay-routes.csv",
    "window-choices.csv",
    "baselines.csv.gz",
    "native-retrieval.csv.gz",
    "sde61.csv",
    "sde12.csv",
    "reflect13.csv",
    "datasets.json",
    FIRST + ".csv",
    FIRST + ".json",
    FIRST + "-paired.csv",
    FIRST + "-checks.csv",
    FIRST + ".sha256",
    SECOND + ".csv",
    SECOND + ".json",
    SECOND + "-pairs.csv",
    SECOND + ".sha256",
)
EXPORTS = (*DATA_FILES, "SHA256SUMS")
EMBEDDED = '    <script id="memoryDownloads" type="application/json">'


def safe_bytes(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError(path.name)
    raw = path.read_bytes()
    text = (gzip.decompress(raw) if path.suffix == ".gz" else raw).decode()
    if RAW.search(text) or "\x00" in text:
        raise ValueError("unexpected local or secret field in " + path.name)
    return raw


def checksum_list(target):
    return "".join(
        f"{sha(safe_bytes(target / k))}  {k}\n" for k in sorted(DATA_FILES)
    ).encode()


def build(root, target):
    target.mkdir(parents=True, exist_ok=True)
    home = root / ".kokoro/benchmarks"
    notes = root / "research/memory/Notes"
    ability = export_older(home, notes, target)
    export_file_rows(home, target, ability)
    for name in SUMMARY:
        files = check_export(notes, name)
        for filename in (*files, name + ".sha256"):
            assert filename in DATA_FILES
            maybe_write(target / filename, safe_bytes(notes / filename))
    maybe_write(target / "datasets.json", json_bytes(dataset_sources(root)))
    maybe_write(target / "SHA256SUMS", checksum_list(target))


def inline_page(folder, target):
    import base64

    page = safe_bytes(folder / "index.html").decode()
    style = safe_bytes(folder / "board.css").decode()
    link = '<link rel="stylesheet" href="board.css" />'
    assert page.count(link) == 1 and "</style" not in style.lower()
    page = page.replace(link, "<style>\n" + style + "\n    </style>")
    scripts = []
    for file in SNAPSHOTS:
        tag = f'    <script defer src="{file}"></script>\n'
        assert page.count(tag) == 1
        page = page.replace(tag, "")
        js = safe_bytes(folder / file).decode()
        assert "</script" not in js.lower()
        scripts.append("    <script>\n" + js + "\n    </script>\n")
    downloads = {}
    for name in EXPORTS:
        blob = safe_bytes(target / name)
        if not name.endswith(".gz"):
            out = io.BytesIO()
            with gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as f:
                f.write(blob)
            blob = out.getvalue()
        downloads[name] = base64.b64encode(blob).decode("ascii")
    assert page.count("  </body>") == 1
    page = page.replace(
        "  </body>",
        EMBEDDED
        + json.dumps(downloads)
        + SUFFIX
        + "\n"
        + "".join(scripts)
        + "  </body>",
    )
    page = page.replace(
        "保留每版的表格、样式和数据。时间为北京时间，点击版本可在新标签页对照同一任务。",
        "随附各版本摘要与校验值，旧页面保留在研究工作区。时间为北京时间。",
    )
    return page.encode()


def check_page(folder, target):
    import base64

    page = safe_bytes(folder / "standalone.html").decode()
    assert page.count(EMBEDDED) == 1
    assert not re.search(
        r'<(?:link rel="stylesheet"|script [^>]*src=)', page, flags=re.IGNORECASE
    )
    packed = json.loads(page.split(EMBEDDED)[1].split(SUFFIX)[0])
    assert set(packed) == set(EXPORTS)
    for filename, encoded in packed.items():
        raw = base64.b64decode(encoded, validate=True)
        if not filename.endswith(".gz"):
            raw = gzip.decompress(raw)
        verify(sha(raw), sha(safe_bytes(target / filename)), filename)
    data = safe_bytes(folder / "index.html").decode()
    assert (
        page.split(PREFIX)[1].split(SUFFIX)[0] == data.split(PREFIX)[1].split(SUFFIX)[0]
    )
    assert safe_bytes(folder / "board.css").decode() in page
    for name in SNAPSHOTS:
        expected = safe_bytes(folder / name).decode()
        if name == "board.js":
            expected = expected.replace(
                "保留每版的表格、样式和数据。时间为北京时间，点击版本可在新标签页对照同一任务。",
                "随附各版本摘要与校验值，旧页面保留在研究工作区。时间为北京时间。",
            )
        assert expected in page, name
    print("Validated standalone HTML and", len(packed), "embedded result files")


def validate(root, bench):
    target = bench / "results"
    folder = bench / "leaderboard"
    verify(checksum_list(target), safe_bytes(target / "SHA256SUMS"), "export checksums")
    for name in SUMMARY:
        check_export(target, name)
    data = safe_bytes(folder / "index.html").decode()
    book = json.loads(data.split(PREFIX)[1].split(SUFFIX)[0])
    assert book["datasets"] == dataset_sources(root) == load(target / "datasets.json")
    for filename, checksum in book["inputs"].items():
        assert filename in DATA_FILES and sha(safe_bytes(target / filename)) == checksum
    for d in book["datasets"].values():
        assert d["url"].startswith("https://") and d["url"].count("https:") == 1
        assert d["revision"] in d["url"] and len(d["revision"]) == 40
        for f in d["files"]:
            assert d["revision"] in f["url"] and re.fullmatch(
                "[0-9a-f]{64}", f["sha256"]
            )
    cards = {}
    with (bench / "memory_methods.tsv").open(encoding="utf-8", newline="") as stream:
        for desc in csv.DictReader(stream, delimiter="\t", quoting=csv.QUOTE_NONE):
            key = desc.pop("id")
            assert key not in cards
            for item in desc["code"].split():
                assert (root / "benchmarks/filesearch" / item).is_file()
            cards[key] = desc
    assert len(cards) == 52 and book["cards"] == cards
    assert all("TrackB" not in values for values in book["panels"].values())
    assert sum(len(g) for g in book["examples"].values()) == 37
    runs = replay(target, book)
    for key, panel, suite, question in [
        ("age", "test", "long", "c18a7dc8"),
        ("day", "test", "long", "ce6d2d27"),
        ("gift", "Y528", "locomo", "conv-48_q57"),
    ]:
        for arm, (memory, calls, _, _, score) in book["examples"][key].items():
            row = runs[panel, arm][suite, question]
            assert (
                int(row["memory_tokens"]) == memory
                and int(row["search_calls"]) == calls
            )
            assert float(row["score"]) == score
    for name, count in [
        ("sde61.csv", 549),
        ("sde12.csv", 36),
        ("reflect13.csv", 39),
        ("native-retrieval.csv.gz", 900),
        ("replay-routes.csv", 279),
        ("window-choices.csv", 45),
        ("receipts.csv", 104),
    ]:
        assert len(read_rows(target / name)) == count, name


def main():
    if not __debug__:
        raise RuntimeError("Checks require Python without -O")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--bench", type=Path, help="staging directory, defaults to ROOT/benchmarks"
    )
    p.add_argument(
        "--build",
        action="store_true",
        help="re-export from the local, sealed experiment store",
    )
    p.add_argument(
        "--bundle",
        action="store_true",
        help="regenerate the single-page offline download",
    )
    opt = p.parse_args()
    bench = opt.bench or opt.root / "benchmarks"
    folder = bench / "leaderboard"
    target = bench / "results"
    if opt.build:
        build(opt.root, target)
    validate(opt.root, bench)
    if opt.bundle:
        maybe_write(folder / "standalone.html", inline_page(folder, target))
    check_page(folder, target)


if __name__ == "__main__":
    main()
