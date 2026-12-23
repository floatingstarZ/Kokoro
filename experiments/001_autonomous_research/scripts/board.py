"""Publish a self-contained design page in this lab, without embedding private inputs."""

import json
from html import escape
from pathlib import Path

root = Path(__file__).resolve().parents[1]
desk = root / "desk"
page = (root / "docs/DESIGN.html").read_text()
notes = []
for name in ("Master", "Steward", "common"):
    text = (root / "roles" / (name + ".md")).read_text()
    notes.append(f"<details><summary>{name} · 当前配置</summary><pre>{escape(text)}</pre></details>")
if (desk / "reading.json").exists():
    read = json.loads((desk / "reading.json").read_text())
    notes.append(f"<p>本轮读取结束 {escape(read['read'])}　首批派工 {escape(read['start'])}</p>")
if (desk / "context-sample.json").exists():
    usage = json.loads((desk / "context-sample.json").read_text())
    notes.append(f"<p>最近一次统计的 Master 上下文为 {int(usage['latest']):,} Token。</p>")
out = root / "room/.kokoro/shared/workspace/绘心/index.html"
out.parent.mkdir(exist_ok=True, parents=True)
temp = out.with_suffix(".tmp")
temp.write_text(page.replace("<!--LOCAL-->", "".join(notes)))
temp.replace(out)
