"""Independently pair KoKoRo App Server trials with the previous CLI results."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / ".kokoro/benchmarks/reader03"
OLD = ROOT.parent / "reader02"
SITE = HERE / "leaderboard/references.js"


def load(f):
    return json.loads(f.read_text())


def digest(x):
    return hashlib.sha256(
        json.dumps(
            x, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def check(x):
    if not x:
        raise ValueError("Reader03 evidence mismatch")


def verify(write):
    f = load(ROOT / "manifest.json")
    prev = load(OLD / "answers.json")
    results = load(OLD / "results.json")["rows"]
    ids = list(results)
    check(
        len(ids) == 12
        and len(f["tasks"]) == 72
        and f["plan"]
        == hashlib.sha256((HERE / "READER03_PLAN.md").read_bytes()).hexdigest()
    )
    for file in ("reader03.py", "reader02.py"):
        check(
            f["versions"][file]
            == hashlib.sha256((HERE / file).read_bytes()).hexdigest()
        )
    modes = {
        "A": ("native", "native"),
        "B": ("native", "developer"),
        "C": ("none", "developer"),
    }
    profiles = f["profiles"]
    for a, (tools, role) in modes.items():
        check(profiles[a] == dict(profiles["C"], tools=tools, prompt_role=role))
    check(load(HERE / "reader03_profile.json") == profiles["C"])
    probe = load(ROOT / "probe.json")
    check(
        probe["C"]["roles"] == ["user"]
        and all(p["tools"] == 0 and p["schema"] for p in probe.values())
    )
    rows = {}
    logs = []
    retries = 0
    for s in f["tasks"]:
        q, h, a = s["qid"], s["context"], s["arm"]
        check(s["profile"] == digest(profiles[a]) and s["plan"] == f["plan"])
        ev = load(ROOT / "calls" / (digest(s) + ".json"))
        logs.append(ev)
        check(ev["spec"] == s and digest(ev["attempts"]) == ev["sha"])
        check(
            len(ev["attempts"]) in (1, 2)
            and all(t["status"] == "failed" for t in ev["attempts"][:-1])
        )
        retries += len(ev["attempts"]) - 1
        r = ev["attempts"][-1]
        meta = r["meta"]
        check(
            meta["model"] == "gpt-6-luna"
            and meta["codex"] == "0.180.0"
            and meta["effort"] == "high"
            and meta["ephemeral"]
        )
        check(
            meta["base"] == meta["developer"] == (None if a == "A" else "")
            and meta["isolated"] == (a == "C")
        )
        check(
            not (meta["memory"] or meta["mcp"] or meta["skills"])
            and not meta["sandbox"]["networkAccess"]
        )
        check(
            r["status"] == "ok"
            and r["choice"] in list("abcd")
            and set(r["items"]) <= {"userMessage", "agentMessage", "reasoning"}
        )
        prior = load(OLD / "reader" / (prev[q][h]["key"] + ".json"))
        check(
            digest(prior) == prev[q][h]["hash"]
            and prior["spec"]["input"] == s["input"]
            and prior["spec"]["schema"] == json.loads(profiles[a]["output_schema"])
        )
        prior_attempt = prior["attempts"][-1]
        row = rows.setdefault(
            (q, h),
            dict(CLI=(prior_attempt["usage"]["input_tokens"], prev[q][h]["choice"])),
        )
        check(a not in row)
        row[a] = (r["usage"]["inputTokens"], r["choice"])
    receipt = load(ROOT / "receipt.json")
    check(receipt["evidence"] == digest(logs) and len(rows) == 24)

    def points(arm, h):
        return [int(rows[q, h][arm][1] == results[q]["gold"].lower()) for q in ids]

    def compare(a, h, b, g):
        changes = [v - w for v, w in zip(points(a, h), points(b, g))]
        gaps = [rows[q, h][a][0] - rows[q, g][b][0] for q in ids]
        return dict(
            up=changes.count(1),
            down=changes.count(-1),
            changes=sum(rows[q, h][a][1] != rows[q, g][b][1] for q in ids),
            mean=mean(gaps),
            lo=min(gaps),
            hi=max(gaps),
        )

    failed = {
        (log["spec"]["qid"], log["spec"]["context"], log["spec"]["arm"])
        for log in logs
        if len(log["attempts"]) > 1
    }
    summary = {}
    for a in ["CLI", "A", "B", "C"]:
        summary[a] = dict(
            first=[
                sum(hit for q, hit in zip(ids, points(a, h)) if (q, h, a) not in failed)
                for h in ("R2", "R4")
            ],
            memory=sum(points(a, "R2")),
            none=sum(points(a, "R4")),
            gain=compare(a, "R2", a, "R4"),
            inputs=[mean(rows[q, h][a][0] for q in ids) for h in ["R2", "R4"]],
        )
    pairs = {
        a + b: [compare(a, h, b, h) for h in ["R2", "R4"]]
        for a, b in [("B", "A"), ("C", "B"), ("C", "A"), ("C", "CLI")]
    }
    info = dict(
        summary=summary,
        pairs=pairs,
        plan=f["plan"],
        evidence=receipt["evidence"],
        retries=retries,
        n=len(ids),
    )
    print(json.dumps(info, ensure_ascii=False))
    for q in ids:
        print(
            q[:8],
            results[q]["gold"],
            *[
                "".join(rows[q, h][a][1] for a in ("CLI", "A", "B", "C"))
                for h in ["R2", "R4"]
            ],
        )
    catalog = json.loads(SITE.read_text()[18:-2])
    if write:
        catalog["reader03"] = info
        SITE.write_text(
            "const CITATIONS = "
            + json.dumps(catalog, indent=2, ensure_ascii=False)
            + ";\n"
        )
    else:
        check(catalog["reader03"] == info)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    verify(ap.parse_args().write)
