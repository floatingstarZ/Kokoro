"""Rescore frozen Codex predictions and check the public aggregate. Never starts a reader."""

import argparse
import math
import re
import statistics

from codex_reader import (
    BASE,
    CLI,
    FLAGS,
    HERE,
    QA,
    digest,
    pm_panel,
    read,
    requests,
    require,
    save,
    sha,
)

ARMS = {
    "pm14": ["none", "bm25", "workspace", "rrf", "native", "full"],
    "replay": ["none", "bm25", "workspace", "upstream4k", "upstream"],
}
ASSET = HERE / "leaderboard/references.js"
KEY = "c0468a5ce503e1761958dca6b217001beb7ca852280f2619c37b0d5e3796b455"


def file_sha(p):
    return sha(p.read_bytes())


def wilson(h, n):
    z = 1.95996398454
    p = h / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    radius = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [
        round(100 * max(0, center - radius), 1),
        round(100 * min(1, center + radius), 1),
    ]


def inputs(suite):
    if suite == "pm14":
        panel = pm_panel()
        keys = read(QA.parents[1] / "judge/key.json")
        require(digest(keys) == KEY, "QA label drift")
        gold = {k: v["gold"] for k, v in keys.items() if v["suite"] == "PersonaMem-v2"}
        return panel, gold, set()
    from codex_replay import build

    panel, gold = build()
    require(
        read(BASE / "replay/blind.json") == panel
        and read(BASE / "replay/key.json") == gold,
        "AMB changed",
    )
    excluded = set()
    for k, r in panel.items():
        opts = re.split(r"(?m)^\([abcd]\)\s*", r["question"][len(r["query"]) :])[1:]
        require(len(opts) == 4, "AMB options")
        if len({" ".join(o.casefold().split()) for o in opts}) < 4:
            excluded.add(k)
    require(len(excluded) == 1, "AMB ambiguity changed")
    return panel, gold, excluded


def receipt(suite, arm):
    if arm == "native":
        p = BASE / "hindsight/trial1/receipt.json"
        r = read(p)
        require(
            r["panel"] == file_sha(QA)
            and r["output"] == file_sha(BASE / "hindsight/native.json")
            and r["script"]
            == file_sha(p.parent / "run.py")
            == file_sha(HERE / "codex_hindsight.py")
            and all(
                file_sha(QA.parents[2] / "assets" / k) == v
                for k, v in r["models"].items()
            ),
            "Hindsight drift",
        )
        return file_sha(p)
    if arm not in {"bm25", "workspace", "rrf"}:
        return None
    root = BASE / ("retrievers" if suite == "pm14" else "replay")
    p = root / (arm + ".receipt.json")
    r = read(p)
    require(
        all(file_sha(HERE.parent / k) == v for k, v in r["spec"]["sources"].items()),
        "retrieval source drift",
    )
    require(file_sha(root / (arm + ".json")) == r["output_sha256"], "retrieval drift")
    require(
        r["spec"]["panel_file"]
        == file_sha(QA if suite == "pm14" else root / "blind.json"),
        "retrieval sample drift",
    )
    return file_sha(p)


def score(suite, arms):
    panel, gold, excluded = inputs(suite)
    require(
        set(gold) == set(panel) and all(x in list("ABCD") for x in gold.values()),
        "bad keys",
    )
    folder = BASE / suite
    plan = file_sha(
        HERE / ("CODEX_PLAN.md" if suite == "pm14" else "CODEX_REPLAY_PLAN.md")
    )
    require(plan in (folder / "plan.sha").read_text(), "missing plan receipt")
    expected = {arm: {} for arm in arms}
    for spec, _ in requests(panel, suite, arms, plan):
        expected[spec["arm"]][spec["qid"]] = spec
    rows = {}
    control = set()
    for arm in arms:
        manifest = read(folder / "manifests" / (arm + ".json"))
        require(
            manifest
            == {
                "reader": file_sha(HERE / "codex_reader.py"),
                "blind": digest(panel),
                "requests": {k: digest(s) for k, s in expected[arm].items()},
            },
            "protocol drift " + arm,
        )
        usage = []
        times = []
        tokens = []
        correct = set()
        invalid = 0
        retries = 0
        proof = {}
        for k, entry in manifest["requests"].items():
            leaf = folder / "runs" / (entry + ".json")
            record = read(leaf)
            require(
                record["spec"] == expected[arm][k]
                and record["sha"] == digest(record["attempts"]),
                "run mismatch",
            )
            proof[k] = file_sha(leaf)
            attempts = record["attempts"]
            require(
                len(attempts) == 1
                or len(attempts) == 2
                and attempts[0]["status"] == "transport",
                "invalid retry",
            )
            retries += len(attempts) - 1
            last = attempts[-1]
            if last["status"] == "ok":
                require(
                    last["exit"] == 0
                    and last["prediction"] in list("ABCD")
                    and set(last["items"]) <= {"agent_message", "reasoning"},
                    "invalid response",
                )
                if last["prediction"] == gold[k]:
                    correct.add(k)
            else:
                invalid += 1
            usage.append(last.get("usage", {}))
            times.append(sum(t["seconds"] for t in attempts))
            tokens.append(record["spec"]["tokens"])
        if arm == "none":
            control = correct
        n = len(panel)
        h = len(correct)
        proof_sha = digest(
            {
                "files": proof,
                "manifest": manifest,
                "labels": digest(gold),
                "retrieval": receipt(suite, arm),
            }
        )
        rows[arm] = {
            "hits": h,
            "n": n,
            "ci": wilson(h, n),
            "wins": len(correct - control),
            "losses": len(control - correct),
            "failures": invalid,
            "retries": retries,
            "mem": round(statistics.mean(tokens)),
            "maxMem": max(tokens),
            "p50": round(statistics.median(times), 2),
            "p95": round(sorted(times)[math.ceil(0.95 * n) - 1], 2),
            "sensitivity": [len(correct - excluded), n - len(excluded)]
            if excluded
            else None,
            "usage": {
                key: round(statistics.mean(u[key] for u in usage if key in u))
                for key in ("input_tokens", "cached_input_tokens", "output_tokens")
                if all(key in u for u in usage)
            },
            "sha": proof_sha,
        }
        require(
            arm in ("full", "upstream") or max(tokens) <= 4096, "memory budget exceeded"
        )
    return {"rows": rows, "protocol": plan, "sample": digest(panel)}


def notes():
    result = {}
    for arm in sorted(set().union(*ARMS.values())):
        text = (HERE / "codex_methods" / (arm + ".md")).read_text()
        title, header, body, _ = text.strip().split("\n\n")
        date, kind = header.split(" · ")
        require(title.startswith("# ") and body and kind and date, "missing note")
        result[arm] = {"name": title[2:], "date": date, "kind": kind, "body": body}
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    data = {
        "notes": notes(),
        "cli": CLI,
        "model": FLAGS[FLAGS.index("--model") + 1],
        "effort": FLAGS[FLAGS.index("--effort") + 1],
        "panels": {k: score(k, v) for k, v in ARMS.items()},
        "amb": read(BASE / "amb/summary.json"),
    }
    text = ASSET.read_text()
    require(text.startswith("const CITATIONS = ") and text.endswith(";\n"), "catalog")
    import json

    cat = json.loads(text[18:-2])
    if args.write:
        cat["codex"] = data
        tmp = ASSET.with_suffix(".pending")
        tmp.write_text(
            "const CITATIONS = " + json.dumps(cat, indent=2, ensure_ascii=False) + ";\n"
        )
        tmp.replace(ASSET)
        save(BASE / "summary.json", data)
    require(cat["codex"] == data, "codex layer out of date")
    for suite, p in data["panels"].items():
        for m, r in p["rows"].items():
            print(
                suite,
                m,
                r["hits"],
                r["n"],
                r["wins"],
                r["losses"],
                "errors",
                r["failures"],
            )


if __name__ == "__main__":
    main()
