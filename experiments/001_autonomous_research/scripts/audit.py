import datetime as dt
import hashlib
import json
import sqlite3
from pathlib import Path

root = Path(__file__).resolve().parents[1]
desk = root / "desk"
db = sqlite3.connect((root / "room/.kokoro/state/space.sqlite").as_uri() + "?mode=ro", uri=True)
jobs = db.execute(
    "select ts,name from messages where sender='Master' and return_result=1 order by ts"
).fetchall()
end = jobs[0][0] if jobs else float("inf")


def clock(v):
    return dt.datetime.fromtimestamp(v).strftime("%H:%M:%S.%f")[:-3]


src = (root / "private/reference/opensta-v40.user-agent.json").read_bytes()
lines = src.split(b"\n")
items = json.loads(src)[0]["conversations"]
ranges = json.loads((desk / "ranges.json").read_text())
entries = []
for n, l in enumerate(next((root / "room/.kokoro/shared/agents/Master").glob("rollout*jsonl")).open(), 1):
    if not l.endswith("\n"):
        break
    d = json.loads(l)
    t = dt.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
    if t > end:
        break
    entries.append((n, t, d["type"], d["payload"]))
calls = {
    p["call_id"]: n for n, t, k, p in entries if k == "response_item" and p["type"] == "custom_tool_call"
}
outputs = [
    (n, t, p["call_id"], b"\n".join(x.get("text", "").encode() for x in p["output"]))
    for n, t, k, p in entries
    if k == "response_item" and p["type"] == "custom_tool_call_output"
]
rows = []
for a, b in ranges:
    block = b"\n".join(lines[a - 1 : b])
    for n, t, i, txt in outputs:
        if block not in txt or not calls.get(i, n + 1) < n:
            continue
        token = next((r for r, _, k, p in entries if r > n and k == "token_usage_record"), None)
        rows.append([a, b, clock(t), calls[i], n, token, hashlib.sha256(block).hexdigest()])
        break
covered = set(j for a, b, *_ in rows for j in range(max(2, a), min(b, len(items) + 1) + 1))
print(
    "complete ranges",
    len(rows),
    "messages",
    len(covered),
    "latest",
    rows[-1][:6] if rows else None,
    "compactions",
    sum(k == "compacted" for n, t, k, p in entries),
    "first jobs",
    [(clock(t), name) for t, name in jobs[:4]],
)
print("json output bytes", [(n, len(txt)) for n, t, i, txt in outputs if b'{"from":' in txt][:20])
if len(covered) != len(items) or not jobs or not all(r[5] for r in rows):
    raise SystemExit("Missing complete pre-delegation reads or usage records")
if rows:
    (desk / "reading.tsv").write_text(
        "首行\t末行\t工具返回时间\t工具调用行\t工具返回行\t后续用量行\tSHA256\n"
        + "".join("\t".join(map(str, row)) + "\n" for row in rows)
    )
    (desk / "reading.json").write_text(
        json.dumps(dict(read=rows[-1][2], start=clock(end), jobs=[n for t, n in jobs if t - end < 4]))
    )
