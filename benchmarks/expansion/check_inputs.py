"""Cross-check the two writers on identical blind histories, without model calls."""

import json
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "memora"))
from audit import mini_inputs  # noqa: E402
from adapter import batches  # noqa: E402
from evermemos.adapter import prepare_blind, add_batch  # noqa: E402


def verify():
    stats = Counter()
    for _, sessions, retrieval, cutoff in mini_inputs():
        history = [
            (text, role, s.at.isoformat()) for s in sessions for role, text in s.turns
        ]
        req = prepare_blind(history, retrieval=retrieval, query_timestamp=cutoff)
        (bank,) = add_batch([req])
        original = [(text, role) for text, role, _ in history]
        data = [(m.content, m.speaker_name) for m in bank.messages]
        if data != original or any(m.metadata for m in bank.messages):
            raise ValueError("EverMemOS history changed")
        for policy in ("first_block", "all_blocks"):
            turns = [
                (m["content"], m["role"])
                for chat, _ in batches(sessions, policy=policy)
                for m in chat
            ]
            expected = [(text, role) for s in sessions for role, text in s.turns[:32]]
            if turns != (original if policy == "all_blocks" else expected):
                raise ValueError("Memora history changed")
            stats[policy] += len(turns)
            if turns != original:
                stats["first_block_affected"] += 1
        stats["histories"] += 1
        stats["turns"] += len(data)
    if stats != dict(
        histories=140,
        turns=69331,
        first_block=69076,
        all_blocks=69331,
        first_block_affected=8,
    ):
        raise ValueError(stats)
    return stats


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
