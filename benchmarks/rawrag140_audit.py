"""Offline independent reconstruction from public history and recorded scores."""

import hashlib, json, math, re, sys, socket
from pathlib import Path
from collections import defaultdict, Counter
from statistics import mean, median
import ijson
from tokenizers import Tokenizer


def deny(event, args):
    if event == "socket.connect" and args[0].family in (
        socket.AF_INET,
        socket.AF_INET6,
    ):
        raise PermissionError("offline")


sys.addaudithook(deny)
out = Path(__file__).absolute().parents[1] / ".kokoro/benchmarks/hsops/rawrag140"
base = out.parents[1]
home = Path.cwd().resolve()
assert __debug__ and out.resolve() == out == home / ".kokoro/benchmarks/hsops/rawrag140"


def local(p):
    assert p.resolve() == p and p.is_relative_to(home)
    return p


def load(p):
    return json.loads(local(p).read_bytes())


def filehash(p):
    return hashlib.sha256(local(p).read_bytes()).hexdigest()


def hashval(d):
    return hashlib.sha256(
        json.dumps(d, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


sys.path.append(str(local(base / "codex-lab/env/lib/python3.12/site-packages")))
import tiktoken

enc = tiktoken.get_encoding("cl100k_base")
budget = tiktoken.get_encoding("o200k_base")
spec = load(out / "spec.json")
assert all(filehash(home / p) == s for p, s in spec["files"].items())
rec = load(out / "receipt.json")
assert rec["spec"] == hashval(spec)
assert filehash(out / "context.json") == rec["context"]
assert filehash(out / "text-only.json") == rec["plain"]
panel = base / "mini700/locomo"
rows = defaultdict(dict)
with local(panel / "blind.json").open("rb") as f:
    for key, ev, val in ijson.parse(f):
        if ev == "string":
            uid, _, field = key.partition(".")
            if field in ["user", "query", "meta.speaker_a", "meta.speaker_b"]:
                rows[uid][field] = val
contexts = load(out / "context.json")
plain = load(out / "text-only.json")
assert (
    rows.keys() == rec["rows"].keys() == contexts.keys() == plain.keys()
    and len(rows) == 140
)
assert len(list((out / "rows").glob("*.json"))) == 140
source = load(panel / "history.json")
tok = Tokenizer.from_file(str(local(base / "lab/assets/mini-lm/tokenizer.json")))
tok.no_padding()
tok.no_truncation()
tally = Counter()
cache = {}
for user, items in source.items():
    row = next(row for row in rows.values() if row["user"] == user)
    header = (
        "Conversation ID: "
        + user
        + "\nSpeaker A: "
        + row["meta.speaker_a"]
        + "\nSpeaker B: "
        + row["meta.speaker_b"]
        + "\n\n"
    )
    doc = header
    spans = []
    for raw, role, date in items:
        speaker, text = raw.split(": ", 1)
        m = re.search(r" \[image caption: (.*)\]$", text, re.DOTALL)
        if m:
            text = f"[{speaker} shared an image: {m[1]}] " + text[: m.start()]
            tally["captioned"] += 1
        line = f"[{date[:10]}] {speaker}: {text}"
        spans.append((len(doc), len(doc) + len(line), line))
        doc += line + "\n"
    doc = doc[:-1]
    ids = enc.encode_ordinary(doc)
    _, offsets = enc.decode_with_offsets(ids)
    offsets.append(len(doc))
    blocks = []
    for i in range(0, len(ids), 224):
        j = min(i + 256, len(ids))
        active = [
            k
            for k, (start, end, _) in enumerate(spans)
            if start < offsets[j] and end > offsets[i]
        ]
        first, last = active[0], active[-1] + 1
        body = (header if not i or not first else "") + "\n".join(
            line for _, _, line in spans[first:last]
        )
        blocks.append((i, j, first, last, body))
        tally["encoded_windows"] += 1
        tally["mini_truncated"] += len(tok.encode(enc.decode(ids[i:j])).ids) > 256
        if j == len(ids):
            break
    assert len(blocks) == spec["windows"][user]
    cache[user] = blocks
lens = []
plainlens = []
overlap = []
dates = []
for q, row in rows.items():
    ref = rec["rows"][q]
    p = out / "rows" / (hashval(q) + ".json")
    assert ref["row"] == p.name and ref["sha256"] == filehash(p)
    stored = load(p)
    r = stored["record"]
    assert stored["sha256"] == hashval(r) and r["spec"] == rec["spec"]
    assert (
        q == r["qid"]
        and row["user"] == r["user"]
        and r["query_sha"] == hashval(row["query"])
    )
    blocks = cache[r["user"]]
    order = r["ranking"]
    assert ref["candidates"] == len(order) == min(128, len(blocks))
    assert len(set(a["chunk_index"] for a in order)) == len(order)
    assert [a["rerank_rank"] for a in order] == list(range(1, len(order) + 1))
    assert sorted(a["embedding_rank"] for a in order) == list(range(1, len(order) + 1))
    assert order == sorted(
        order, key=lambda a: (-a["rerank_score"], a["embedding_rank"])
    )
    dense = sorted(order, key=lambda a: (-a["similarity_score"], a["chunk_index"]))
    assert [a["embedding_rank"] for a in dense] == list(range(1, len(order) + 1))
    overlap.append(
        len(
            {a["chunk_index"] for a in order[:15]}
            & {a["chunk_index"] for a in dense[:15]}
        )
    )
    tally["changed_first"] += dense[0]["chunk_index"] != order[0]["chunk_index"]
    tally["pair_truncations"] += r["pair_truncations"]
    tally["candidates"] += len(order)
    tally["possible"] += len(blocks)
    tally["exhaustive"] += len(blocks) == len(order)
    tally["rerank_seconds"] += r["rerank_seconds"]
    tally["dense_seconds"] += r["dense_seconds"]
    dates.append(r["utc"])
    expanded = []
    full = []
    seen = set()
    for n, a in enumerate(order, 1):
        assert math.isfinite(a["similarity_score"]) and math.isfinite(a["rerank_score"])
        index = a["chunk_index"]
        assert 0 <= index < len(blocks)
        start, end, first, last, body = blocks[index]
        assert [start, end, first, last] == [
            a[k] for k in ("start_token", "end_token", "start_turn", "end_turn")
        ]
        if n <= 15:
            turns = set(range(first, last))
            tally["shown_turns"] += len(turns)
            tally["repeated_turns"] += len(turns & seen)
            seen.update(turns)
            expanded.append(body)
            full.append(
                f"Memory {n} (chunk={index}, similarity={a['similarity_score']:.6f}, rerank={a['rerank_score']}):\n"
                + body
            )
    assert plain[q] == "\n\n".join(expanded)
    assert contexts[q] == "\n\n".join(full) and ref["context_sha"] == hashval(
        contexts[q]
    )
    lens.append(len(budget.encode_ordinary(contexts[q])))
    plainlens.append(len(budget.encode_ordinary(plain[q])))
report = dict(
    n=len(rows),
    source=filehash(Path(__file__).absolute()),
    context=rec["context"],
    first_row_utc=min(dates),
    last_row_utc=max(dates),
    counts=dict(tally),
    o200k=dict(
        mean=mean(lens),
        median=median(lens),
        min=min(lens),
        max=max(lens),
        above4096=sum(x > 4096 for x in lens),
        mean_body=mean(plainlens),
    ),
    mean_top15_intersection=mean(overlap),
)
dest = local(out / "independent.json")
if dest.exists():
    assert load(dest) == report
else:
    dest.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report, indent=2))
