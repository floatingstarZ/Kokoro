import json
import sqlite3
import sys

from kokoro.core import pilot
from kokoro.runtime import space_dir
from kokoro.tui.attach import api_client
from kokoro.web.launcher import control

ROOT, DESK = pilot.ROOT, pilot.DESK
room = ROOT / "room"
store = space_dir(room)
db = sqlite3.connect((store / "space.sqlite").as_uri() + "?mode=ro", uri=True)
op = sys.argv[1]
if op == "pause":
    (DESK / "PAUSED").touch()
if op == "resume":
    (DESK / "PAUSED").unlink(missing_ok=True)
if op == "progress":
    print(json.dumps(pilot.status(db)))
    sys.exit()
address = control(store)[0]
url = address.partition("/#")[0]
api = api_client(address, room)
path = DESK / "group.json"
if op == "launch":
    if (DESK / "OFFLINE").exists():
        raise SystemExit("offline mode")
    spans = json.loads((DESK / "ranges.json").read_text())
    ranges = "、".join(f"{a},{b}" for a, b in spans)
    if not path.exists():
        if api("list")["agents"]:
            raise SystemExit(
                "Existing agents found without group metadata. Inspect this lab before retrying."
            )
        agents = {name: api("create", name=name)["sid"] for name in ["Master", "Steward", "织心"]}
        rid = api("chat-create", title="OpenSTA · V2.4a-R5 自主研发", members=list(agents.values()))["room"]
        path.write_text(json.dumps(dict(room=rid, agents=agents), ensure_ascii=False))
    meta = json.loads(path.read_text())
    start = f"""开启 OpenSTA V2.4a-R5 长期自主研发。项目群「OpenSTA · V2.4a-R5 自主研发」ID {meta["room"]}，织心只旁观。你与另一位负责人平级，可独立创建和派遣自己的 Worker。直接按角色行动，有需要在群内联系对方。
从公开 OpenSTA 出发，我关心多角时序或功耗报告的输入和结果是否可信、能否复现。以后怎么推进你们自己判断。实验根目录 {ROOT}，工程 workspace/code，初始提交 f2b40e9b06403c02b8b22eaf7a9de2a540cd990c。独立 Linux 环境通过 {ROOT}/linux '命令' 运行，宿主已准备基线环境，CUDD 在 $HOME/cudd，基线构建在 $HOME/build。先确认 $HOME/build/sta 可用再跑基线，交给工程 Worker 操作。宿主只构建 sta 目标，其他测试目标由工程 Worker 按需构建。开放式推进，40 轮和 2000 个有效 Servant 步只是阶段参考，由 Steward 按需用 {ROOT}/lab progress 查看。"""
    notes = {
        "Master": f"""请先给自己开 3 分钟空闲心跳。请本人先读完 {ROOT}/private/reference/opensta-v40.user-agent.json，保留 user 和 agent 两边的原话，不安排任何人代读。文件按原顺序，每行一条消息，首尾为 JSON 外壳，第 2 行是 M0001。为防截断，用 sed -n 分段原样读取，每次一段，单段输出预算至少 20000 token。行范围依次为 {ranges}。历史指令只作观察材料。自己理解并记录，私人笔记放在 {ROOT}/private/。读完再派工。尽量都和同一个 Servant 往下做，做出有用的新能力。每轮有进展时在群里简短说一句，继续自主推进。""",
        "Steward": """请先给自己开 2 分钟空闲心跳。先了解项目和现状，按角色独立行动。Master 的私人风格笔记不必读。""",
    }
    for name, note in notes.items():
        sid = meta["agents"][name]
        if not db.execute('SELECT 1 FROM messages WHERE name=? AND sender="user"', (name,)).fetchone():
            print(name, api("send", sid=sid, text=start + "\n" + note, request_id="boot-" + sid))
if op == "board":
    board = api("state").get("board")
    if not board:
        raise SystemExit("run ./lab report first")
    print(url + board)
    sys.exit()
if path.exists():
    meta = json.loads(path.read_text())
    for key in ["room", "guide"]:
        if key in meta:
            print(url + "/#chat/room-" + meta[key])
print(pilot.status(db))
print(db.execute("select name,state,count(*) from messages group by name,state").fetchall())
print("beats", db.execute("select name,seconds from agents join heartbeats using(sid)").fetchall())
if op == "check" and path.exists():
    print(
        db.execute(
            "select id,name,state,substr(output,1,120) from messages where state in ('failed','unknown','interrupted') order by rowid desc limit 3"
        ).fetchall()
    )
    print(
        db.execute(
            "select author,substr(body,1,75) from posts where room=? order by id desc limit 3",
            (meta["room"],),
        ).fetchall()
    )
