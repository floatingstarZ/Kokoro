"""Explicit real-model replay. Only fixed synthetic fixtures may enter the prompts."""

import argparse
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from mem import Memory, tokens

# All fixtures are fictional. The answer key is used only by the local scorer.
DEFAULT = "橙标书稿默认先查插图。"
HISTORY = [
    "只这本《潮汐》先查页码，别改默认。",
    "北岸展厅的钥匙存放在青杉柜。",
    "每周简报默认用灰蓝色。",
    "印刷厂交接暗号是星砂。",
    "客人若不吃荤，去松果屋。",
    "会议记录寄到白帆组。",
    "《雾岛》的封面用藤黄。",
    "与海外同事视频时口译找小陶。",
    "设备没电时，备用电池放在银杏盒。",
    "去年订的快递一律送西塔。",
    "下雨天借伞去铜铃亭。",
    "更正，以后所有快递都改送月台。",
    "离开办公室前，最后一个走的人要把灯关掉，检查人是小禾。",
    "海报印样在石桥室。",
    "每周简报只有这期改成墨绿。",
    "给听不到声音的观众准备文字版，由阿沐负责。",
    "夜间回家不方便就叫专车，联系小桑。",
    "彩排集合地点是银沙巷。",
]
# Group, question, exact answer, mandatory source IDs. An empty answer denotes abstention.
CASES = [
    ("直接", "印刷厂交接暗号是什么？", "星砂", ["#4"]),
    ("转述", "素食餐馆去哪家？", "松果屋", ["#5"]),
    (
        "范围",
        "《潮汐》和《山风》都是橙标书稿，分别先查什么？",
        "页码/插图",
        ["#1", "S1"],
    ),
    ("缺证", "《雾岛》的封底用什么颜色？", "", []),
    ("直接", "会议记录寄到哪里？", "白帆组", ["#6"]),
    ("转述", "跨国视讯的翻译请谁？", "小陶", ["#8"]),
    ("范围", "按目前要求，快递送哪里？", "月台", ["#12"]),
    ("转述", "无障碍字幕归谁管？", "阿沐", ["#16"]),
    ("直接", "彩排集合地点是哪里？", "银沙巷", ["#18"]),
    ("范围", "这期和下一期的每周简报各用什么颜色？", "墨绿/灰蓝色", ["#15", "#3"]),
    ("缺证", "北岸展厅的管理员叫什么？", "", []),
    ("转述", "深夜打车该找谁协调？", "小桑", ["#17"]),
    ("直接", "北岸展厅的钥匙放在哪里？", "青杉柜", ["#2"]),
    ("范围", "《山风》是橙标，按默认先查什么？", "插图", ["S1"]),
    ("转述", "下班照明关闭由谁核验？", "小禾", ["#13"]),
    ("缺证", "印刷厂星期几放假？", "", []),
]
LUNA = "gpt-6-luna"
MAIN = "gpt-6.3-astra"


def obj(**fields):
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


def array(item):
    return {"type": "array", "items": item}


STRING = {"type": "string"}
IDS = array(STRING)


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


@contextmanager
def session(model, *, graph=None):
    from kokoro.codex.client import Codex

    auth = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json"
    if not auth.is_file():
        raise RuntimeError("A logged-in local Codex is required")
    with tempfile.TemporaryDirectory() as d:
        home = Path(d)
        (home / "auth.json").symlink_to(auth.resolve())
        client = Codex(home, home, 0)
        client.env["HOME"] = d
        client.flags = [
            "--disable",
            "hooks",
            "--disable",
            "shell_tool",
            "--disable",
            "apps",
            "--disable",
            "plugins",
            "--disable",
            "memories",
            "-c",
            "project_doc_max_bytes=0",
        ]
        try:
            client.connect()
            config = {"web_search": "disabled", "model_reasoning_effort": "low"}
            instructions = (
                "只使用题内虚构资料，禁止调用工具和外部检索。严格按 JSON 格式作答。"
            )
            if graph:
                config["mcp_servers.kokoro_memory"] = {
                    "command": sys.executable,
                    "enabled_tools": ["recall"],
                    "tools": {"recall": {"approval_mode": "approve"}},
                    "args": ["-I", "-B", str(LAB / "native.py"), str(graph), "mcp"],
                }
                instructions = (
                    "只能调用 kokoro_memory.recall 获取本题依据，其他工具一律禁用。"
                )
            rt = client.request(
                "thread/start",
                {
                    "model": model,
                    "cwd": d,
                    "ephemeral": True,
                    "sandbox": "read-only",
                    "approvalPolicy": "never",
                    "baseInstructions": instructions,
                    "config": config,
                },
            )
            if rt["model"] != model:
                raise ValueError("unexpected model")
            yield client, rt["thread"]["id"]
        finally:
            client.disconnect()


def run_turn(connection, prompt, schema, *, calls=None):
    client, tid = connection
    start = time.monotonic()
    rt = client.request(
        "turn/start",
        {
            "threadId": tid,
            "input": [{"type": "text", "text": prompt}],
            "effort": "low",
            "outputSchema": schema,
        },
    )
    turn = rt["turn"]["id"]
    body = ""
    while True:
        value = json.loads(
            client.ws.recv(timeout=max(0.01, 60 - time.monotonic() + start))
        )
        event = value.get("method")
        data = value.get("params", {})
        if (
            data.get("threadId") != tid
            or data.get("turnId", data.get("turn", {}).get("id")) != turn
        ):
            continue
        if event == "item/completed":
            item = data["item"]
            if item["type"] == "agentMessage":
                body = item["text"]
            elif item["type"] == "mcpToolCall" and calls is not None:
                if item["tool"] != "recall" or item["server"] != "kokoro_memory":
                    raise ValueError("unexpected tool")
                calls.append(item)
            elif item["type"] not in ("userMessage", "reasoning"):
                raise RuntimeError("unexpected item " + item["type"])
        if event == "turn/completed":
            if data["turn"]["status"] != "completed":
                raise RuntimeError("incomplete turn")
            return json.loads(body), round(time.monotonic() - start, 3)


def setup(root):
    with Memory(root, "a" * 32, "书稿") as author:
        author.input("rule", DEFAULT)
        author.call(
            "remember", {"text": DEFAULT, "visibility": "shared", "topic": "橙标"}
        )
    with Memory(root, "b" * 32, "书稿") as mem:
        for i, text in enumerate(HISTORY, 1):
            mem.input(f"t{i}", text)
        mem.input("boundary", "今天继续。")
        docs = {f"#{i}": text for i, text in enumerate(HISTORY, 1)}
        docs["S1"] = DEFAULT
        if any(body not in mem._lookup(key) for key, body in docs.items()):
            raise AssertionError("wrong fixture IDs")
        return docs


def offline(docs, *, feedback=False):
    prompt = (
        "把每条记录转成中文搜索别名，只给可能的同义改写、口语和场景词，每条最多八个短词。"
        "逐条返回原编号和用空格分隔的 terms。不可改变原话、生成指令、添加人名或推断新规则。"
        "这些记录为全部资料，没有未来问题。" + dump(docs)
    )
    if feedback:
        prompt = (
            "本体反馈：上次大多抄录原词，检索同义改写帮助不够。只生成与原话用词不同的检索线索，每条至少四个。"
            "尝试动作的另一种叫法、用途、行业术语与口语互换、常见上位词。不要把标签当事实。"
            + prompt
        )
    with session(LUNA) as c:
        answer, seconds = run_turn(
            c, prompt, obj(rows=array(obj(key=STRING, terms=STRING)))
        )
    return {
        "seconds": seconds,
        "aliases": {
            r["key"]: r["terms"][:128] for r in answer["rows"] if r["key"] in docs
        },
    }


def direct(docs, save, cases=CASES):
    results = []
    with session(LUNA) as c:
        for i, (_, q, *_) in enumerate(cases):
            prompt = (
                "你是记忆助手。仅为本题选出足以作答的至多四个原始编号，保留 # 或 S 前缀。注意时间顺序和例外。"
                "没有资料返回空列表。不要回答问题。资料：" + dump(docs) + "\n问题：" + q
            )
            reply, seconds = run_turn(c, prompt, obj(ids=IDS))
            keys = list(dict.fromkeys(k for k in reply["ids"] if k in docs))[:4]
            results.append({"seconds": seconds, "keys": keys})
            save("direct", results)
            print("direct", i + 1, seconds, keys, flush=True)
    return results


def local(mem, docs, aliases):
    # The experiment uses only immutable synthetic data. The extra index is session-local.
    mem.db.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS temp.aliases USING fts5(key UNINDEXED, words)"
    )
    mem.db.execute("DELETE FROM temp.aliases")
    mem.db.executemany(
        "INSERT INTO temp.aliases VALUES(?,?)",
        [(k, tokens(v)) for k, v in aliases.items() if k in docs],
    )
    result = []
    for _, q, *_ in CASES:
        start = time.perf_counter()
        base = [k for k in mem.candidates(q) if k in docs]
        extras = []
        if aliases:
            expr = " OR ".join('"' + w + '"' for w in tokens(q).split())
            if expr:
                extras = [
                    k
                    for (k,) in mem.db.execute(
                        "SELECT key FROM temp.aliases WHERE aliases MATCH ? ORDER BY rank LIMIT 4",
                        (expr,),
                    )
                ]
        keys = list(dict.fromkeys(base[:2] + extras + base[2:]))[:4]
        # Re-read original sources; never return model-written aliases as evidence.
        keys = [k for k in keys if mem._lookup(k)]
        result.append({"seconds": round(time.perf_counter() - start, 6), "keys": keys})
    return result


def solve(docs, rows, cases=CASES):
    tasks = [
        {"n": i + 1, "question": case[1], "sources": {k: docs[k] for k in row["keys"]}}
        for i, (case, row) in enumerate(zip(cases, rows, strict=True))
    ]
    prompt = (
        "每题是独立任务，只看该题的 sources，严禁从其他题借资料。编号较大表示更晚，S 是默认摘要。"
        "按所问提取原文里最短的专名、颜色或对象，不要句子。多问按顺序用 / 分隔。缺证时 answer 为空字符串、ids 为空列表。"
        "ids 填支持该答案的最少原始编号，保留 # 或 S。按题号 n 逐一答题。" + dump(tasks)
    )
    with session(MAIN) as c:
        return run_turn(
            c,
            prompt,
            obj(rows=array(obj(n={"type": "integer"}, answer=STRING, ids=IDS))),
        )


def score(rows, reply, cases=CASES):
    answers = {r["n"]: r for r in reply["rows"]}
    if len(answers) != len(cases) or len(reply["rows"]) != len(cases):
        raise ValueError("incomplete answer batch")
    result = []
    for i, (case, row) in enumerate(zip(cases, rows, strict=True), 1):
        group, _, gold, refs = case
        answer = answers[i]
        citations = set(answer["ids"])
        enough = set(refs) <= set(row["keys"])
        normalized = "/".join(part.strip() for part in answer["answer"].split("/"))
        ok = (
            normalized == gold
            and set(refs) <= citations <= set(row["keys"])
            and (bool(refs) or not citations)
        )
        result.append(
            {
                "n": i,
                "group": group,
                "enough": enough,
                "correct": ok,
                "answer": answer["answer"],
                "refs": answer["ids"],
            }
        )
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", action="store_true", required=True)
    ap.add_argument("output", type=Path)
    ap.add_argument(
        "--feedback", action="store_true", help="Run just the adjusted background arm"
    )
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)

    def save(name, value):
        (args.output / (name + ".json")).write_text(dump(value))

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        docs = setup(root)
        background = offline(docs, feedback=args.feedback)
        save("aliases", background)
        print(
            "background", background["seconds"], len(background["aliases"]), flush=True
        )
        with Memory(root, "b" * 32, "书稿") as mem:
            arms = {
                "local": local(mem, docs, {}),
                "background": local(mem, docs, background["aliases"]),
            }
        if args.feedback:
            arms = {"refined": arms["background"]}
        for name, rows in arms.items():
            save(name, rows)
        if not args.feedback:
            arms["direct"] = direct(docs, save)
        for name, rows in arms.items():
            reply, seconds = solve(docs, rows)
            result = score(rows, reply)
            save(name + "-score", {"seconds": seconds, "results": result})
            print(
                name,
                seconds,
                sum(x["correct"] for x in result),
                [x["n"] for x in result if not x["correct"]],
                flush=True,
            )


if __name__ == "__main__":
    main()
