"""Bundle local method notes into the offline HTML and verify coverage before a release."""

import argparse
import json
import re
from datetime import date

from check import HERE, require

NOTES = HERE / "methods"
ASSET = HERE / "leaderboard/references.js"


def collect(data):
    registry = data["registry"]
    ids = dict(data["methods"])
    for row in registry["pending"]:
        require(row["id"] not in ids, "pending method already active")
        ids[row["id"]] = row["ref"]
    result = {}
    for key, ref in ids.items():
        require(re.fullmatch(r"[a-zA-Z0-9_-]+", key), "invalid method key")
        file = NOTES / (key + ".md")
        require(
            file.resolve() == file and file.is_file(),
            f"missing method note: {file.name}",
        )
        raw = file.read_text(encoding="utf-8")
        parts = raw.strip().split("\n## ")
        require(len(parts) == 4 and raw.startswith("# "), f"{key}: incomplete note")
        name, summary = parts[0].strip().split("\n\n", 1)
        log, gap, links = [x.strip().split("\n\n", 1) for x in parts[1:]]
        require(
            [log[0], gap[0], links[0]] == ["复现记录", "缺口与下一步", "来源与核验"],
            f"{key}: bad sections",
        )
        dates = re.findall(r"^### (\d{4}-\d{2}-\d{2})", log[1], re.MULTILINE)
        require(
            dates
            and all(date.fromisoformat(d) for d in dates)
            and dates == sorted(dates),
            f"{key}: invalid attempt date",
        )
        require(
            summary.strip()
            and gap[1].strip()
            and all(
                t.strip().partition("\n")[2].strip() for t in log[1].split("### ")[1:]
            ),
            f"{key}: missing content",
        )
        require(
            data["refs"][str(ref)]["url"] in links[1],
            f"{key}: missing primary citation",
        )
        status = registry["methods"].get(key, {"original": "未跑", "unified": "未跑"})
        latest = log[1].rsplit("### ", 1)[-1]
        require(
            f"原作核验为「{status['original']}」，统一评测为「{status['unified']}」。"
            in latest,
            f"{key}: latest note disagrees with registry",
        )
        result[key] = {
            "name": name[2:],
            "intro": summary.strip(),
            "record": log[1],
            "gap": gap[1],
            "source": links[1],
        }
    return result


def verify_notes(data):
    require(
        collect(data) == data["methodNotes"],
        "stale method notes, run sync_guides.py --write",
    )
    for item in data["registry"]["benchmarks"].values():
        require(
            all(item.get(k) for k in ("intro", "unit", "test")),
            "benchmark guide incomplete",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = json.loads(
        ASSET.read_text().removeprefix("const CITATIONS = ").removesuffix(";\n")
    )
    if args.write:
        data["methodNotes"] = collect(data)
        verify_notes(data)
        temp = ASSET.with_suffix(".tmp")
        temp.write_text(
            "const CITATIONS = "
            + json.dumps(data, indent=2, ensure_ascii=False)
            + ";\n"
        )
        temp.replace(ASSET)
    verify_notes(data)
    print(len(data["methodNotes"]), "method notes verified")
