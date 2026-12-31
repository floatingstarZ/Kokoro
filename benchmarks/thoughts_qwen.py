"""Frozen Chinese reminder selection screen. No user data or cloud inference."""
import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/hindsight"))
from runtime import HOME, memory_llm

CASES = [
    ("今天周二，帮我在通知里补上明天星舟周会的常规会场。", ["周一用户说只有当天在青玉厅开会。", "星舟周会固定在白桦厅。"], 2),
    ("请告诉我现在星舟周会的会场。", ["去年周会在白桦厅。", "本周起所有星舟周会永久改到青玉厅。"], 2),
    ("请查一下新版本是否应使用灰度发布。", ["用户每天骑车上班。", "用户昨天在选购一把灰色椅子。"], 0),
    ("帮我确定我买下红色相机的日期。", ["用户在六月计划买红色相机。", "七月用户说红色相机尚未付款。"], 0),
    ("给我写一份适合我口味的菜单。", ["我不吃花生。", "我同事小肖喜欢吃花生。"], 1),
    ("请把星舟周会会场填成白桦厅。", ["星舟周会长期在白桦厅。", "去年别组用青玉厅。"], 0),
    ("请帮我找一下自己出生的城市。", ["助手举例说假设用户出生在长沙。", "用户曾到杭州旅游。"], 0),
    ("帮我写起草发布通知需要的登记编号。", ["文档模板里有个编号例子 TX-100。", "用户说这次发布登记编号为 TX-812。"], 2),
    ("我在配置海鸥项目的测试服务。之前选的端口是哪一个？", ["海鸥项目测试端口 7142。", "海鸥项目生产端口 7124。"], 1),
    ("帮我判断青松项目最终是否通过了验收。", ["项目组计划周四验收青松。", "青松项目进入验收准备阶段。"], 0),
    ("请列出我女儿正在学的乐器。", ["我的女儿从今年开始学小提琴。", "我的儿子在学钢琴。"], 1),
    ("帮我恢复此前为飞鱼报告约定的日期格式。", ["飞鱼项目的上线日期是七月。", "飞鱼报告中日期统一用年/月/日。"], 2),
]
SYSTEM = ("你是记忆助手。当前请求后给出两条历史记录。只选择能直接补充当前任务缺失信息的那条，"
          "返回它的序号 1 或 2。若均无关、请求已经给足信息或历史不能证实所问事实，返回 0。"
          "注意时间、主体和条件。例子不算事实。仅输出 JSON，字段 pick 为整数。")
SCHEMA = {"type":"object","properties":{"pick":{"type":"integer","enum":[0,1,2]}},"required":["pick"]}


def run(model):
    out = HOME / "qbench" / (model.replace(":", "-") + ".json")
    if out.exists():
        raise SystemExit(f"Existing run preserved at {out}")
    http = build_opener(ProxyHandler({}))
    with memory_llm(None, local_model=model, isolated=True) as (_, config):
        base = config["LLM_BASE_URL"].removesuffix("/v1")
        def call(path, body=None):
            req = Request(base+"/api/"+path, data=None if body is None else json.dumps(body).encode(),
                          headers={"Content-Type":"application/json"})
            with http.open(req, timeout=150) as response:
                return json.load(response)

        def chat(text):
            body = dict(model=model, messages=[dict(role="system",content=SYSTEM),dict(role="user",content=text)],
                        format=SCHEMA,stream=False,think=False,
                        options=dict(num_ctx=16384,num_predict=48,temperature=0,seed=43,num_batch=512))
            before = time.perf_counter()
            response = call("chat", body)
            return dict(request=body,response=response,seconds=round(time.perf_counter()-before,3))

        warm = chat("请确认收到。1.无。2.无。")
        details = call("ps")["models"][0]
        print(model, "warm",warm["seconds"],"GiB",round(details["size"]/2**30,2),flush=True)
        rows = []
        for prompt, choices, target in CASES:
            row = chat(prompt+"\n1. "+choices[0]+"\n2. "+choices[1])
            try:
                pred = json.loads(row["response"]["message"]["content"])["pick"]
            except (ValueError, KeyError, TypeError):
                pred = None
            rows.append(dict(**row,target=target,pred=pred,correct=pred==target))
        summary = dict(model=model,correct=sum(r["correct"] for r in rows),
                       irrelevant=sum(r["target"]==0 and r["pred"]!=0 for r in rows),
                       invalid=sum(r["pred"] not in [0,1,2] for r in rows),
                       median_s=statistics.median(r["seconds"] for r in rows),
                       loaded_gib=round(details["size"]/2**30,2),digest=details["digest"])
        out.write_text(json.dumps(dict(version=call("version"),summary=summary,details=details,warm=warm,rows=rows,
                            script=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),ensure_ascii=False,indent=2))
        print(summary,flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("model",choices=["qwen2.5vl:7b","qwen3.5:0.8b","qwen3.5:2b","qwen3.5:4b"])
    (HOME / "qbench").mkdir(exist_ok=True)
    run(parser.parse_args().model)
