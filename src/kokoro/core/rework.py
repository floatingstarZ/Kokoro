"""One explicit grant per user turn. The Runner lock serializes peer requests and turn events."""

import json
import uuid

from kokoro.errors import RequestError


def stop(space, root):
    space.db.execute("UPDATE reworks SET stopped=1 WHERE id=?", (root,))
    space.db.execute("UPDATE messages SET state='cancelled' WHERE rework=? AND state='queued'", (root,))


def revoke(space, sid):
    # Called inside the release/delete transaction. Never transfer a grant by name.
    for grant in space.rows("SELECT * FROM reworks WHERE stopped=0"):
        if sid in (grant["sponsor"], grant["lead"]) or sid in json.loads(grant["team"]):
            stop(space, grant["id"])


def describe(space, root):
    grant = space.one("SELECT * FROM reworks WHERE id=?", root)
    names = {a["sid"]: a["name"] for a in space.rows("SELECT sid,name FROM agents")}
    left = grant["quota"] - grant["used"]
    return {
        "id": root,
        "lead": names.get(grant["lead"]),
        "team": [names.get(sid) for sid in json.loads(grant["team"])],
        "limit": grant["quota"],
        "used": grant["used"],
        "remaining": left,
        "state": "stopped" if grant["stopped"] else "active" if left else "exhausted",
        "messages": space.rows(
            """SELECT id,name,state,decision,reply_to FROM messages WHERE rework=? ORDER BY rowid""",
            root,
        ),
    }


def start(space, active, data):
    sponsor = active["sid"]
    lead = space.agent(data.get("name"))
    token, quota, names = data.get("request_id"), data.get("limit"), data.get("team")
    if not isinstance(token, str) or not token.strip() or len(token) > 100:
        raise RequestError("返工重试标识应为 1–100 个字符")
    if type(quota) is not int or not 1 <= quota <= 8:
        raise RequestError("派工上限应为 1–8 的整数")
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        raise RequestError("请指定本次授权的直属 Worker")
    workers = [space.agent(name) for name in names]
    team = json.dumps(sorted({a["sid"] for a in workers}))
    prior = space.one(
        """SELECT r.*,m.body FROM reworks r LEFT JOIN messages m ON m.id=r.id
           WHERE sponsor=? AND token=?""",
        sponsor,
        token,
    )
    if prior:
        if (prior["lead"], prior["team"], prior["quota"], prior["body"]) != (
            lead["sid"],
            team,
            quota,
            data["text"],
        ):
            raise RequestError("同一返工重试标识对应的请求已变化")
        return describe(space, prior["id"])
    if space.one("SELECT 1 FROM reworks WHERE origin=?", active["id"]):
        raise RequestError("本轮已授权返工，不能重开")
    if (
        lead["sid"] == sponsor
        or lead["closed_at"]
        or any(a["owner_sid"] != lead["sid"] or a["sid"] == sponsor or a["closed_at"] for a in workers)
    ):
        raise RequestError("请指定其他负责人和其已打开的直属 Worker，不能包含发起人")
    root = uuid.uuid4().hex
    space.db.execute(
        "INSERT INTO reworks(id,origin,sponsor,token,lead,team,quota) VALUES(?,?,?,?,?,?,?)",
        (root, active["id"], sponsor, token, lead["sid"], team, quota),
    )
    space.enqueue(root, lead["name"], active["name"], data["text"], None, 1, rework=root)
    return describe(space, root)


def handle(space, active, data):
    op = data["action"]
    direct = active["depth"] == 0 and active["sender"] == "user" and not active["timer_id"]
    with space.db:
        if op in ("rework-start", "rework-send"):
            text = data.get("text")
            if not isinstance(text, str) or not text.strip() or len(text) > 50000:
                raise RequestError("请输入 1–50000 个字符")
        if op == "rework-start":
            if not direct:
                raise RequestError("仅用户直接发起的轮次可授权返工")
            return start(space, active, data)

        root = data.get("id") or active["rework"]
        grant = space.one("SELECT * FROM reworks WHERE id=?", root)
        if not grant or active["sid"] not in (grant["sponsor"], grant["lead"]):
            raise RequestError("没有对应的返工授权")
        if op == "rework-status":
            return describe(space, root)
        if op == "rework-stop":
            if not direct and root != active["rework"]:
                raise RequestError("只能停止当前返工")
            stop(space, root)
            return describe(space, root)

        # Only the initial delegation or its Runner-generated result can authorize one step.
        if (
            active["sid"] != grant["lead"]
            or root != active["rework"]
            or active["id"] != data.get("decision")
            or (active["id"] != root and not active["reply_to"])
        ):
            raise RequestError("只能依据当前返工委托或回信派工")
        target = space.agent(data.get("name"))
        if target["sid"] not in json.loads(grant["team"]) or target["owner_sid"] != grant["lead"]:
            raise RequestError("目标不在本次授权的直属 Worker 中")
        prior = space.one("SELECT * FROM messages WHERE decision=?", active["id"])
        if prior:
            if (prior["name"], prior["body"]) != (target["name"], text):
                raise RequestError("本轮已派工，不能更改决定")
            return {"id": prior["id"], "state": prior["state"]}
        if target["closed_at"]:
            raise RequestError("目标会话已关闭")
        updated = space.db.execute(
            "UPDATE reworks SET used=used+1 WHERE id=? AND stopped=0 AND used<quota", (root,)
        )
        if not updated.rowcount:
            raise RequestError("返工已停止或额度耗尽")
        job = uuid.uuid4().hex
        space.enqueue(
            job,
            target["name"],
            active["name"],
            text,
            None,
            2,
            auto=True,
            rework=root,
            decision=active["id"],
        )
        return {"id": job, "state": "queued"}
