"""Static, dependency-free Chinese report renderer for RSI research runs."""

from html import escape

LABELS = {
    "challenger": "挑战者",
    "winner": "开发胜者",
    "author": "自拟策略",
    "baseline": "基线",
    "note": "短笔记",
    "fixed": "固定搜索",
    "adaptive": "逐轮更新",
    "transfer": "迁移搜索",
    "team": "并行 Agent",
    "source": "来源任务",
}


def render(report) -> str:
    """Render a self-contained HTML page. All report-provided text is escaped."""

    def esc(value):
        return escape(str(value), quote=True)

    scores, tests, runs = report.get("scores", {}), report.get("test", []), report.get("runs", [])
    agents = report.get("agents", 0)
    arms = [
        k
        for k in ("baseline", "note", "fixed", "adaptive", "transfer", "team", "winner", "challenger")
        if k in scores
    ]
    title = "自主编写策略" if report.get("mode") == "methods" else "固定开关搜索"
    controls = sum(row["answer"] is None for row in tests)
    group_abstain = len(
        {row["group"] for row in tests} - {row["group"] for row in tests if row["answer"] is not None}
    )
    instructions = []
    for h in report.get("history", []):
        if "policy" in h["retained"]:
            policy = h["retained"]["policy"] or "沿用原版"
            instructions.append(
                f"<p>第 {esc(h['round'])} 轮保留 · {esc(policy)}<br>下一轮改进指引 · {esc(h['retained']['method'])}</p>"
            )
    if "calls" in report:
        corrected = sum(c.get("quoted_nulls", 0) for c in report["calls"])
        instructions.append(
            f"<p>原生会话共 {len(report['calls'])} 次。格式兼容将 {corrected} 处字符串 “null” 视为放弃。按严格接口，这些答卷无效。</p>"
        )
    if "challenger" in scores:
        instructions.append(
            f"<p>没有提案在开发集超过原版。另测最佳挑战者 · {esc(report['policies']['challenger'])}</p>"
        )
    if "note" in report.get("policies", {}) and isinstance(report["policies"]["note"], str):
        instructions.append(f"<p>固定短笔记 · {esc(report['policies']['note'])}</p>")
    scope = (
        "同一底模在独立会话中读取打乱顺序的整批无标签样本。每轮更新策略和改进指引，平局保留旧版。"
        if instructions
        else "四个开关控制检索。规则基线与真实模型直接答题的成绩不可横比。"
    )

    def outcome(arm, pred, baseline, answer):
        correct, was_correct = pred == answer, baseline == answer
        if arm == "baseline":
            return ("基线正确" if correct else "基线未解"), ("good" if correct else "open")
        if correct and not was_correct:
            return "修好", "good"
        if was_correct and not correct:
            return "退步", "bad"
        return ("保持" if correct else "未解"), ("good" if correct else "open")

    cards = []
    for arm in arms:
        score = scores.get(arm, {})
        nums = [score.get(k, "—") for k in ("correct", "total", "groups_correct", "groups_total")]
        cards.append(
            f'<div class="card"><b>{LABELS[arm]}</b><strong>{esc(nums[0])}/{esc(nums[1])}</strong><small>组 {esc(nums[2])}/{esc(nums[3])}</small></div>'
        )
    rows = []
    for row in tests:
        item = row.get("item", {})
        evidence = item.get("evidence", []) if isinstance(item, dict) else []
        prompt = item.get("question", "") if isinstance(item, dict) else ""
        ev = "；".join(
            str(x.get("id", "")) + " · " + str(x.get("role", "")) + "  " + str(x.get("text", ""))
            for x in evidence
            if isinstance(x, dict)
        )
        cells = []
        baseline = row.get("predictions", {}).get("baseline")
        for arm in arms:
            pred = row.get("predictions", {}).get(arm)
            label, cls = outcome(arm, pred, baseline, row.get("answer"))
            cells.append(
                f'<td><span class="{cls}">{label}</span><small>{esc(pred if pred is not None else "放弃")}</small></td>'
            )
        rows.append(
            f'<tr><th>{esc(row.get("group", "未分组"))}</th><td class="q">{esc(prompt)}<small>{esc(ev)}</small><b>应选 {esc(row["answer"] if row["answer"] is not None else "放弃")}</b></td>{"".join(cells)}</tr>'
        )
    attempts, failures = len(runs), sum(1 for run in runs if run.get("status") == "failed")
    run_rows = "".join(
        f"<li>{esc(LABELS.get(r.get('arm'), r.get('arm', '未知')))} · 第 {esc(r.get('round', '?'))} 轮：{esc(r.get('status', '未知'))}，{esc(r.get('correct', '—'))}/{esc(r.get('total', '—'))}</li>"
        for r in runs
    )
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>KoKoRo · 记忆依据选择 · {title}</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#f3f6f4;color:#18212f;font:15px/1.5 system-ui,-apple-system,"PingFang SC",sans-serif}}main{{max-width:1050px;margin:auto;padding:22px}}h1{{font-size:1.45rem;margin:0}}p{{color:#536173;margin:.35rem 0 1rem}}.cards{{display:grid;grid-template-columns:repeat({len(arms)},minmax(0,1fr));gap:8px}}.card,section{{background:white;border:1px solid #e0e5eb;border-radius:12px;padding:12px}}.card strong,.card small,td small{{display:block}}.card strong{{font-size:1.4rem;color:#00665e}}small{{font-size:.8rem;color:#687587;overflow-wrap:anywhere}}section{{margin-top:12px;overflow:auto}}table{{width:100%;border-collapse:collapse;min-width:760px}}th,td{{padding:9px;border-bottom:1px solid #edf0f3;text-align:left;vertical-align:top}}th{{white-space:nowrap}}.q{{min-width:200px;max-width:300px;overflow-wrap:anywhere}}.good{{color:#08784b}}.bad{{color:#b43a36}}.open{{color:#7b5a00}}ul{{margin:.5rem 0;padding-left:1.2rem}}@media(max-width:620px){{main{{padding:12px}}.cards{{grid-template-columns:repeat(2,1fr)}}h1{{font-size:1.25rem}}}}</style>
<main><h1>KoKoRo · {title}</h1><p>记忆依据选择实验　/　合成留出集　/　{esc(report.get("model") or "离线规则")}</p><p>{scope} 每组三个变体都正确才算通过。</p><div class="cards">{"".join(cards)}</div>
<p>若全部放弃可得 {controls}/{len(tests)}，整组 {group_abstain}/{len({t["group"] for t in tests})}。放弃在没有有效依据时算正确。</p>
{"".join(instructions)}
<section><h2>测试逐题结果</h2><p>修好和退步均相对基线。未解表示与答案不符。</p><table><thead><tr><th>组</th><th>题目与证据</th>{"".join(f"<th>{LABELS[a]}</th>" for a in arms)}</tr></thead><tbody>{"".join(rows)}</tbody></table></section>
<section><h2>开发尝试</h2><p>尝试 {attempts} 次 · 失败 {failures} 次 · 每轮请求 Codex 提案数 {esc(agents)}（0 表示仅本地规则）</p><ul>{run_rows}</ul></section></main></html>"""
