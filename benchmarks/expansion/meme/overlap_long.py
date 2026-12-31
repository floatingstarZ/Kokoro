"""Optional read-only comparison with the local Mini700 LongMemEval-S input documents."""

import gzip
import io
import json
import os
import subprocess
from collections import Counter, defaultdict

from .sources import (
    CACHE,
    HERE,
    LOCK,
    SUITE,
    decode,
    encode,
    episodes,
    require,
    save,
    sha,
)

# The Mini700 lock pins AMB's compressed docs. Never fetch missing objects.
DOC = "afef2a9c4b448b9b67342bf1102232332c1b10e0"
DIGEST = "429c949738911ad887e89756d68b40da66c81c82367ca6c59f66ef746b5c1a13"


def documents(stream):
    """Stream the pinned JSON array without materializing ~264 MB of text and its copies."""
    require(stream.read(1) == "[", "expected document array")
    decoder = json.JSONDecoder()
    tail = ""
    while chunk := stream.read(256 * 1024):
        buf, start = tail + chunk, 0
        while True:
            try:
                row, end = decoder.raw_decode(buf, start)
            except json.JSONDecodeError:
                tail = buf[start:].lstrip(", \t\r\n")
                break
            yield row
            start = end
            while start < len(buf) and buf[start] in ", \t\r\n":
                start += 1
    require(tail.strip() == "]", "truncated document array")


def signature(messages):
    return sha(encode([[m["role"], m["content"]] for m in messages]))


def compare(rows, banks):
    counts, episodes_hit, distinct, histories = Counter(), set(), set(), set()
    for e in rows:
        for session in e["sessions"]:
            key = signature(session["conversation"])
            if key in banks:
                counts[e["domain"] + "/" + session["type"]] += 1
                episodes_hit.add(e["episode_id"])
                distinct.add(key)
                histories.update(banks[key])
    return {
        "matched_occurrences": counts,
        "distinct_contents": len(distinct),
        "meme_episodes": len(episodes_hit),
        "mini700_histories": len(histories),
    }


def main():
    lock = (HERE.parents[1] / "mini700.lock.json").read_bytes()
    panel = decode(lock)["panels"]["long"]
    users = set(panel["ids"])
    ref = panel["refs"][1]
    require(
        len(users) == 140 and ref["oid"] == DOC and ref["sha256"] == DIGEST,
        "Mini700 lock mismatch",
    )
    raw = subprocess.check_output(
        ["git", "cat-file", "blob", DOC],
        cwd=CACHE.parents[1] / "hindsight-review/amb.git",
        env=dict(
            os.environ,
            GIT_ALLOW_PROTOCOL="",
            GIT_NO_LAZY_FETCH="1",
            GIT_OPTIONAL_LOCKS="0",
        ),
    )
    require(sha(raw) == DIGEST, "Mini700 document drift")
    banks, seen, n = defaultdict(set), set(), 0
    with io.TextIOWrapper(
        gzip.GzipFile(fileobj=io.BytesIO(raw)), encoding="utf-8"
    ) as stream:
        for doc in documents(stream):
            uid = doc["user_id"]
            if uid in users:
                banks[signature(decode(doc["content"]))].add(uid)
                seen.add(uid)
                n += 1
    require(seen == users, "missing Mini700 histories")
    result = {
        "mini700_lock_sha256": sha(lock),
        "documents_sha256": DIGEST,
        "documents": n,
        "distinct_contents": len(banks),
        "histories": len(users),
        "meme_revision": LOCK["sources"][SUITE]["revision"],
        "variants": {
            v: compare(episodes(SUITE, v), banks)
            for v in ("filler32k", "nofiller", "filler128k")
        },
    }
    save(CACHE / "overlap-long.json", encode(result))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
