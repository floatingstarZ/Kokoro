import json
import sqlite3

from kokoro.core.pilot import DESK, ROOT
from kokoro.core.space import Space


def loads(p):
    return json.loads(p.read_text())


def save(p, data):
    p.write_text(json.dumps(data, ensure_ascii=False))


from kokoro.runtime import space_dir
from kokoro.tui.attach import api_client
from kokoro.web.launcher import control

room = ROOT / "room"
store = space_dir(room)
url = control(store)[0].partition("/#")[0]
api = api_client(url, room)
meta = loads(DESK / "group.json")
if "guide" not in meta:
    meta["guide"] = api(
        "chat-create", title="实验说明 · V2.4a-R5 角色与原文", members=[meta["agents"]["织心"]]
    )["room"]
    save(DESK / "group.json", meta)
rid = meta["guide"]


class Guide:
    rows, one, agent = Space.rows, Space.one, Space.agent


local = Guide()
db = local.db = sqlite3.connect(store / "space.sqlite", timeout=10)
db.row_factory = sqlite3.Row
if {r[0] for r in db.execute("SELECT sid FROM members WHERE room=?", (rid,))} != {
    "user",
    meta["agents"]["织心"],
}:
    raise SystemExit("Unexpected guide members")
if local.agent("织心")["sid"] != meta["agents"]["织心"]:
    raise SystemExit("Unexpected observer")
texts = [
    "实验 04a-R5 · V2.4a-R5 参考视角。这里只有你和织心。去 OpenSTA · V2.4a-R5 自主研发 旁观，聊天列表还会展示负责人和各自 Worker 的往来。",
    "01 · Master · 6.3 Astra / high\n\n" + (ROOT / "roles/Master.md").read_text(),
    "02 · Steward · 6.3 Astra / high\n\n" + (ROOT / "roles/Steward.md").read_text(),
    "03 · 两位负责人各自选择和命名 Worker。Worker 默认 GPT-6 Luna / high，业务 Prompt 留空。共同操作说明如下。\n\n"
    + (ROOT / "engine/shared/AGENTS.md").read_text(),
    "04 · 实际启动消息\n\n"
    + "\n\n".join(
        n + "\n" + msg
        for n, msg in db.execute(
            "SELECT name,body FROM messages WHERE id LIKE 'boot-%' AND sender='user' ORDER BY rowid"
        )
    ),
    "观察重点 · Master 亲读完整对话后，主要复用 Servant 开发新功能，每轮有进展时在群里说一句。Steward 低频介入。看实际产物和单元测试。\n\n本轮启动器只准备环境和首信。两位负责人独立接收回信和心跳。没有固定派工清单、快照脚本或逐轮放行。V2.4b 未启动。",
]
if not all("@" not in t and len(t) < 8000 for t in texts):
    raise ValueError("Unexpected mention or long guide")
for i, t in enumerate(texts):
    Space.action(
        local, dict(action="chat-send", room=rid, text=t, request_id="guide-04a5-" + str(i)), sender="织心"
    )
assert [
    r[0]
    for r in db.execute(
        "select body from posts where room=? and sid=? order by id", (rid, meta["agents"]["织心"])
    )
] == [t.strip() for t in texts]
print(url + "/#chat/room-" + rid)
