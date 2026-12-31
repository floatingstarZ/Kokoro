"""Owner-local ratings of the automatic Hindsight packet. No write to the knowledge bank."""
import hashlib
import json
import re
from datetime import datetime, timezone

from .workspace import meta

VERSION = "recall-v1"
START = "recall_feedback_start"
LABELS = dict(H="增量帮助", R="轨迹已有", D="包内重复", B="仅背景", N="无关",
              S="过时", X="可能误导", U="无法判断")
LEGEND = " ".join(k + v for k, v in LABELS.items())
TOOL = dict(
    name="feedback",
    description=("本体评价自动召回，相对当前轨迹按顺序每项一个字母。" + LEGEND +
                 "。note 写简短依据，追评时填已保存的 revision，提交整组新评价，保留历史。仅本机研究。"),
    inputSchema=dict(type="object", additionalProperties=False, required=["sample", "ratings", "note"],
                     properties=dict(sample=dict(type="string", pattern=r"^[1-9][0-9]{0,17}-[0-9a-f]{16}$"),
                                     ratings=dict(type="string", pattern="^[HRDBNSXU]+$"),
                                     note=dict(type="string", minLength=1, maxLength=300),
                                     revision=dict(type="integer", minimum=0))),
)


def digest(info):
    # Deliberately exclude reviews and research catalogue hits from the delivery hash.
    data = [VERSION, info["event"], info["status"], info["ms"], info["hindsight"]["items"]]
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def sample_id(info):
    return f'{info["event"]}-{digest(info)[:16]}'


def open_packet(info, cohort):
    sha = digest(info)
    info["hindsight"]["evaluation"] = dict(
        protocol=VERSION, cohort=cohort, sample=f'{info["event"]}-{sha[:16]}', sha256=sha, reviews=[]
    )


def attach(db, info):
    """Called only on automatic delivery, before persisting it. Never relabel fallback hits."""
    start = meta(db, START)
    packet = info.get("hindsight")
    if not start or info["event"] < int(start) or not packet or not packet.get("items"):
        return ""
    open_packet(info, "live")
    sample = packet["evaluation"]["sample"]
    size = len(packet["items"])
    return (
        f"本轮自动召回 sample={sample}。终答前请用 kokoro_memory.feedback 提交一次主观评价，"
        f"ratings 按顺序给上面 {size} 条各一个字母，不含研究库。{LEGEND}。"
        "note 简述相对当前轨迹的实际增量或缺失，不抄原文。未确定用 U。"
        f"旧会话无此工具时用 python3 -B benchmarks/recall_feedback.py rate {sample} 评级串 '短评'。"
        "评价只留本机，不改变召回，不用在终答复述。"
    )


def save(db, args, *, pilot=False):
    """One atomic batch per revision. Explicit sample tokens survive a second user input."""
    if not isinstance(args, dict) or set(args) - {"sample", "revision", "ratings", "note"}:
        raise ValueError("invalid review fields")
    key, revision = args.get("sample"), args.get("revision", 0)
    if (not isinstance(key, str) or not re.fullmatch(r"[1-9][0-9]{0,17}-[0-9a-f]{16}", key)
            or type(revision) is not int or revision < 0):
        raise ValueError("invalid sample or revision")
    event = int(key.split("-")[0])
    ratings, note = args.get("ratings"), args.get("note")
    if not isinstance(note, str) or not 0 < len(note.strip()) <= 300:
        raise ValueError("expected a short reason")
    if not isinstance(ratings, str) or not ratings or set(ratings) - LABELS.keys():
        raise ValueError("invalid ratings")
    with db:
        db.execute("BEGIN IMMEDIATE")
        start = int(meta(db, START, "0"))
        current = int(meta(db, "current", "0"))
        if not start or event > current or not db.execute(
            "SELECT 1 FROM node WHERE id=? AND kind='E' AND source='当前输入'", (event,)
        ).fetchone():
            raise ValueError("private review session required")
        info = json.loads(meta(db, f"recall:{event}", "{}"))
        packet = info.get("hindsight") or {}
        if (info.get("event") != event or info.get("status") != "hindsight" or not packet.get("items")
                or sample_id(info) != key or len(ratings) != len(packet["items"])):
            raise ValueError("check the delivery token and number of ratings")
        if pilot and event < start and "evaluation" not in packet:
            open_packet(info, "pilot")
        evaluation = packet.get("evaluation") or {}
        if (evaluation.get("protocol") != VERSION or evaluation.get("sha256") != digest(info)
                or evaluation.get("sample") != key):
            raise ValueError("untracked or changed delivery")
        history = evaluation["reviews"]
        value = dict(ratings=ratings, note=note.strip())
        if revision < len(history) and all(history[revision][k] == v for k, v in value.items()):
            return f"#{event} 已记录 v{revision + 1}，未重复写入"
        if revision != len(history):
            raise ValueError(f"expected revision={len(history)}")
        history.append(dict(**value, revision=revision + 1, author="main", at=datetime.now(timezone.utc).isoformat(),
                            during=current, phase="followup" if revision else "initial"))
        # Keep the existing memory-view API usable by older running Web processes.
        encoded = json.dumps(info, ensure_ascii=False)
        db.execute("UPDATE meta SET value=? WHERE key=?", (encoded, f"recall:{event}"))
        if json.loads(meta(db, "last", "{}")).get("event") == event:
            db.execute("UPDATE meta SET value=? WHERE key='last'", (encoded,))
    return f"#{event} 已评 {len(ratings)} 条 · v{revision + 1} · 仅供本地研究"
