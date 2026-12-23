import json
from pathlib import Path

for p in Path("room/.kokoro/shared/agents").glob("*/rollout-*.jsonl"):
    t = [json.loads(l) for l in p.open() if l.endswith("\n")]
    k = p.parent.name
    role = k if k in ("Master", "Steward") else "Worker"
    r = (Path("roles") / (role + ".md")).read_text().strip()
    turns = [e["payload"] for e in t if e["type"] == "turn_context"]

    def texts(x):
        if isinstance(x, str):
            yield x
        if isinstance(x, list):
            for i in x:
                yield from texts(i)
        if isinstance(x, dict):
            for i in x.values():
                yield from texts(i)

    m = list(texts(t[:10]))
    print(
        k,
        [(u["model"], u["effort"]) for u in turns[:1]],
        "role",
        any(r in s for s in m) if r else "empty",
        "unit test rule",
        any("新增或修改行为要写并运行单元测试" in s for s in m),
    )
