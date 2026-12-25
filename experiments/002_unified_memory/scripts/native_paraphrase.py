"""Can the main model find evidence with a single native tool call and no Luna?"""

import argparse
import json
import re
import tempfile
from pathlib import Path

from luna_trial import (
    CASES,
    IDS,
    MAIN,
    STRING,
    Memory,
    dump,
    obj,
    run_turn,
    session,
    setup,
    tokens,
)


def expand(root, docs, aliases):
    # Expand only the disposable private search index. Originals and shared records are unchanged.
    with Memory(root, "b" * 32, "书稿") as mem, mem.db:
        for key, text in aliases.items():
            if key in docs and key.startswith("#"):
                mem.db.execute(
                    "UPDATE local_index SET tokens=? WHERE rowid=?",
                    (tokens(docs[key] + " " + text[:128]), int(key[1:])),
                )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true", required=True)
    parser.add_argument(
        "--aliases",
        type=Path,
        help="Use only a synthetic offline run from this fixture",
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700, exist_ok=False, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        docs = setup(root / "lab")
        if args.aliases:
            aliases = json.loads(args.aliases.read_text())["aliases"]
            expand(root / "lab", docs, aliases)
        sid = "b" * 32
        graph = root / "memory" / sid
        graph.parent.mkdir()
        (root / "lab" / "private" / "书稿" / sid).rename(graph)
        with session(MAIN, graph=graph) as c:
            for n, (group, question, gold, refs) in enumerate(CASES, 1):
                if group != "转述":
                    continue
                seen = []
                prompt = (
                    "仅根据本轮工具返回作答。请只调用一次 recall，查询里一起放入原词和可能的口语、同义改写或相关动作。"
                    "只输出答案专名及支持该答案的原始编号，找不到则答案为空字符串、编号为空列表。问题："
                    + question
                )
                reply, seconds = run_turn(
                    c, prompt, obj(answer=STRING, ids=IDS), calls=seen
                )
                for event in seen:
                    if (
                        event.get("status") != "completed"
                        or not event.get("result")
                        or event["result"].get("isError")
                    ):
                        raise ValueError(
                            "MCP did not return evidence: " + str(event)[:600]
                        )
                evidence = set(
                    re.findall(
                        r"(?:#|S)[0-9]+", json.dumps([x.get("result") for x in seen])
                    )
                )
                ok = (
                    len(seen) == 1
                    and reply["answer"].strip() == gold
                    and set(refs) <= set(reply["ids"]) <= evidence
                )
                out = {
                    "n": n,
                    "correct": ok,
                    "seconds": seconds,
                    "calls": len(seen),
                    "queries": [x["arguments"] for x in seen],
                    "evidence": sorted(evidence),
                    "reply": reply,
                }
                (args.output / f"{n}.json").write_text(dump(out))
                print(dump(out), flush=True)


if __name__ == "__main__":
    main()
