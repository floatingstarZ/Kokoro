"""Render a local human-readable report and a score-only ledger from verified aggregates."""

import csv
from collections import defaultdict
from statistics import mean
from mini700_data import ARMS, OUT, HERE, SUITES, read, digest, require

NAMES = dict(
    none="No Memory",
    workspace="KoKoRo · Workspace 首包",
    upstream="Hindsight · 归档回放",
)
SETS = dict(
    zip(
        SUITES,
        ["LongMemEval-S", "LoCoMo 10", "PersonaMem 32K", "BEAM 100K", "LifeBench EN"],
        strict=True,
    )
)


def render():
    folder = OUT / "judge-v1"
    report = read(folder / "report.json")
    methods = report["methods"]
    notes = HERE.parent / "research/memory/Notes"
    notes.mkdir(exist_ok=True, parents=True)
    scores = read(folder / "scores.json")
    require(
        report["scores"] == scores["digest"] == digest(scores["rows"]), "score drift"
    )
    with (folder / "ledger.csv").open() as f:
        ledger = list(csv.DictReader(f))
    check = {(r["suite"], r["id"], r["arm"]): r for r in scores["rows"]}
    require(len(ledger) == len(check) == 2100, "rows")
    grouped = defaultdict(lambda: defaultdict(list))
    fields = [
        "suite",
        "qid",
        "group",
        "method",
        "score",
        "invalid",
        "memory",
        "seconds",
        "input",
        "output",
    ]
    with (notes / "Mini700-v1.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for x in ledger:
            record = check.pop((x["suite"], x["qid"], x["method"]))
            require(float(x["score"]) == record["score"], "score mismatch")
            require(
                all(not x[k].startswith(("=", "+", "@", "-")) for k in fields),
                "unsafe CSV",
            )
            grouped[x["suite"], x["group"]][x["method"]].append(float(x["score"]))
            writer.writerow(x)
    a = report["inference"]
    b = report["judge"]
    out = [
        "# Mini700 v1 · 同题作答与独立复算",
        "[主表](http://127.0.0.1:8792/leaderboard/) · [效率榜](http://127.0.0.1:8792/leaderboard/?view=efficiency) · [操作手册](http://127.0.0.1:8792/Notes/Mini700.md) · [逐题分数 CSV](http://127.0.0.1:8792/Notes/Mini700-v1.csv)",
        "## 主结果",
        "每列 140 题，分数满分 100。每组等权。所有数字由本机 Codex 作答后独立判分。Hindsight 提供归档检索文本，KoKoRo 使用本机前台首包。完整系统、后台复核、长期交互和反馈学习均未在此验证。",
    ]

    def table(headers, rows):
        lines = [headers, ["---"] * len(headers)] + rows
        out.append(
            "\n".join("| " + " | ".join(map(str, line)) + " |" for line in lines)
        )

    table(
        ["配置", "Index", *SETS.values(), "增益"],
        [
            [
                NAMES[k],
                f"{m['index']:.2f}",
                *[f"{m['cells'][s]:.2f}" for s in SUITES],
                f"{m['gain']:+.2f}",
            ]
            for k, m in methods.items()
        ],
    )
    out.append("## 配对差异与效率")
    table(
        [
            "配置",
            "增益 95% 区间",
            "提高 / 降低",
            "复权后 Index",
            "无效",
            "平均记忆 token",
            "Reader P50 / P95 秒",
            "作答 token",
        ],
        [
            [
                NAMES[k],
                f"{m['ci'][0]:+.2f} 至 {m['ci'][1]:+.2f}",
                f"{m['up']} / {m['down']}",
                f"{m['weighted']:.2f}",
                m["invalid"],
                f"{m['memory']:,.1f}",
                f"{m['p50']:.2f} / {m['p95']:.2f}",
                f"{m['tokens']:,}",
            ]
            for k, m in methods.items()
        ],
    )
    out.append(
        f"区间按每组历史成簇配对重采样 5,000 次。技术失败保留在分母。BEAM 的部分分变化也计入提高或降低。Hindsight 平均返回长度约为 KoKoRo 首包的 {methods['upstream']['memory'] / methods['workspace']['memory']:.1f} 倍，因此不能把分差归因于纯检索质量。时延受服务排队影响，未计建库、召回和判分。"
    )
    out.append("## 两阶段运行记录")
    table(
        [
            "阶段",
            "开始时间",
            "结束时间",
            "分钟",
            "唯一请求",
            "技术补试",
            "最大调度并发",
            "输入 token",
            "输出 token",
        ],
        [
            [
                name,
                o["started"][11:19],
                o["ended"][11:19],
                round(o["seconds"] / 60, 1),
                f"{o['unique']:,}",
                o["retries"],
                o["concurrency"],
                f"{o['inputTokens']:,}",
                f"{o['outputTokens']:,}",
            ]
            for name, o in [("作答", a), ("判分", b)]
        ],
    )
    out.append(
        f"{a['started'][:10]} 北京时间。有效回执合计 {a['totalTokens'] + b['totalTokens']:,} token。PersonaMem 自动评分 420 次。其余 {b['references']:,} 项模型判分按输入摘要复用 {b['references'] - b['unique']:,} 项。没有把技术失败中无法取得的 token、上游的建库和检索成本加入本次计数。"
    )
    out.append("## 抽样核对")
    table(
        [
            "切分",
            "全集题数",
            "历史数",
            "重用开发历史的题数",
            "归档全集",
            "归档样本",
            "差值",
        ],
        [
            [
                SETS[k],
                x["n"],
                x["histories"],
                x["shared"],
                f"{x['original']:.2f}",
                f"{x['subset']:.2f}",
                f"{x['delta']:+.2f}",
            ]
            for k, x in report["sample"].items()
        ],
    )
    out.append(
        "抽样前排除 68 道开发题。题型占比最大偏差低于 0.38 个百分点。394 道题与开发集共享历史。上表归档检查采用上游原分，只能验证抽样在该历史配置上的近似程度。LoCoMo 保留上游问题日期与完整对话，部分日期早于会话尾段。"
    )
    out.append("## 分题型结果")
    out.append("小题型仅作诊断。预先登记的主指标为五组等权分。")
    table(
        ["切分", "题型", "题数", *NAMES.values()],
        [
            [SETS[s], g, len(by["none"]), *[f"{mean(by[k]) * 100:.2f}" for k in ARMS]]
            for (s, g), by in sorted(grouped.items())
        ],
    )
    out.append("## 原始记录范围")
    if (folder / "exchange.json").exists():
        source = [
            read(f / "exchange.json")["totals"] for f in (OUT / "inference", folder)
        ]
        count = lambda field: sum(x.get(field, 0) for x in source)
        out.append(
            f"本机 App Server 原始请求 {count('request_original'):,} 条，原始最终回答 {count('response_original'):,} 条。此前按摘要核对并重建的输入 {count('request_reconstructed'):,} 条，保留解析字段的回答 {count('response_decoded'):,} 条，无可恢复原响应的失败尝试 {count('response_unavailable'):,} 条。历史峰值含上限调整前的运行。当前最大并发为 16 路。"
        )
    out.append("## 核验摘要")
    out.append(
        "\n".join(
            "- " + label + "　`" + sha + "`"
            for label, sha in [
                ("样本锁", report["panel"]),
                ("终答", report["answers"]),
                ("判分", report["scores"]),
                ("推理请求", a["evidence"]),
                ("裁判请求", b["evidence"]),
            ]
        )
    )
    out.append(
        "在工作树执行 `./benchmarks/mini700 verify` 可用本地原始收据完全离线重算。CSV 提供题号和数值，不含模型回答正文。"
    )
    text = "\n\n".join(out) + "\n"
    (notes / "Mini700Result.md").write_text(text)
    (folder / "report.md").write_text(text)


if __name__ == "__main__":
    render()
