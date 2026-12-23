"""Private local experiment: aggregate counters only, never export messages or prompts."""

import collections
import datetime
import json
import re
import sqlite3
from pathlib import Path

base = Path(__file__).resolve().parents[1]
root = base / "room/.kokoro"
db = sqlite3.connect((root / "state/space.sqlite").as_uri() + "?mode=ro", uri=True)
sources = {}
for turn, sender, mid, reply, timer in db.execute(
    "select turn,sender,id,reply_to,timer_id from messages where name='Master' and turn is not null"
):
    sources[turn] = (
        "群聊"
        if mid.startswith("chat-")
        else "心跳"
        if sender == "Master" or timer
        else "回信"
        if reply
        else "首信"
        if sender == "user"
        else "其他"
    )


def records(name):
    with next((root / "shared/agents" / name).glob("rollout-*.jsonl")).open() as f:
        for l in f:
            if l.endswith("\n"):
                yield json.loads(l)


def time(d):
    return datetime.datetime.fromisoformat(d["timestamp"]).astimezone().strftime("%H:%M:%S")


log = list(records("Master"))
info = [
    e
    for e in log
    if e["type"] == "event_msg" and e["payload"]["type"] == "token_count" and e["payload"].get("info")
][-1]
assert not any(e["type"] == "compacted" for e in log)
current = info["payload"]["info"]
prev = 0
tool = None
stats = collections.Counter()
turns = []
inc = []
replies = []
seen = set()
chars = dup = 0
counts = collections.Counter()
for d in log:
    if d == info:
        break
    p = d["payload"]
    if d["type"] == "turn_context":
        src = sources.get(p["turn_id"], "其他")
        row = {"start": time(d), "kind": src, "n": 0, "output": 0, "tools": 0, "base": prev}
        turns.append(row)
    elif d["type"] == "response_item":
        if p["type"] == "custom_tool_call_output":
            tool = "\n".join(a.get("text", "") for a in p["output"])
    elif d["type"] == "token_usage_record":
        u = p["usage"]
        diff = u["input_tokens"] - prev
        out = u["output_tokens"]
        prev = u["total_tokens"]
        assert u["input_tokens"] + out == prev
        if tool is not None:
            cat = "参考历史" if '{"from":"' in tool else "其他工具"
            row["tools"] += diff
            if cat == "其他工具":
                for line in tool.splitlines():
                    x = line.strip()
                    if len(x) < 24:
                        continue
                    chars += len(x)
                    if x in seen:
                        dup += len(x)
                    seen.add(x)
                if re.search("待我处理 [0-9]+ · 我在等", tool):
                    counts["含收件箱摘要"] += 1
            inc.append((diff, len(turns), cat))
        elif not row["n"]:
            cat = "首请求" if len(turns) == 1 else "回信等轮首输入" if src == "回信" else "其余轮首输入"
            if src == "回信":
                replies.append(diff)
        else:
            cat = "其余轮首输入"
        stats[cat] += diff
        stats["模型输出"] += out
        row["n"] += 1
        row["output"] += out
        row["end"] = prev
        tool = None
turns = [t for t in turns if t["n"]]
total = current["total_token_usage"]
assert prev == current["last_token_usage"]["total_tokens"] == sum(stats.values())
assert sum(t["output"] for t in turns) == total["output_tokens"]
part = {
    k: [
        sum(1 for t in turns if t["kind"] == k),
        sum(t["n"] for t in turns if t["kind"] == k),
        sum(t["end"] - t["base"] for t in turns if t["kind"] == k),
    ]
    for k in sorted(set(t["kind"] for t in turns))
}
report = dict(
    ts=time(info),
    start=turns[0]["start"],
    window=current["model_context_window"],
    latest=prev,
    parts=dict(stats),
    usage=total,
    requests=sum(t["n"] for t in turns),
    rates=part,
    turns=turns,
    tools=len(inc),
    history_calls=sum(x[2] == "参考历史" for x in inc),
    dups=[dup, chars],
    counts=dict(counts),
)
(base / "desk/context-sample.json").write_text(json.dumps(report, ensure_ascii=False))
print({k: v for k, v in report.items() if k != "turns"})
print("peaks", sorted(inc, reverse=True)[:10])
print("first/last", turns[0], turns[-1])
