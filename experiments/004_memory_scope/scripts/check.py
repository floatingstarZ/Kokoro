"""Validate the public development fixture. No retrieval or model calls."""

import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check():
    config = json.loads((ROOT / "configs/pilot.json").read_text(encoding="utf-8"))
    data = json.loads((ROOT / "tests/dev.json").read_text(encoding="utf-8"))
    if data["split"] != "dev" or config["model_calls"] != 0:
        raise ValueError("Expected an offline development fixture")
    if min(config["max_sources"], config["max_chars_including_sources"]) < 1:
        raise ValueError("Invalid presentation budget")
    history = {}
    for row in data["history"]:
        if row["id"] in history:
            raise ValueError("Duplicate source ID")
        history[row["id"]] = date.fromisoformat(row["date"]), row["text"]
    for query in data["queries"]:
        cutoff = date.fromisoformat(query["as_of"])
        answer = query["expected"]
        if answer is None and query["source"] is None:
            continue
        written, body = history[query["source"]]
        if written > cutoff or not answer or answer not in body:
            raise ValueError(f"Invalid source for {query['text']}")
    print(f"开发样例结构检查通过，{len(history)} 条记录，{len(data['queries'])} 个问题。未运行检索。")


if __name__ == "__main__":
    check()
