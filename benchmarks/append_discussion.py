"""Append one reviewed Markdown text to the local leaderboard. Requires pandoc."""
import argparse
import hashlib
import html
import re
import subprocess
from datetime import date
from pathlib import Path

INDEX = Path(__file__).with_name("leaderboard") / "index.html"
MARK = "<!-- append discussion here -->"


def append(page, source, label, day):
    versions = re.findall(r'<template data-discussion="(ver\d+)"', page)
    key = f"ver{len(versions) + 1}"
    if versions != [f"ver{i+1}" for i in range(len(versions))] or page.count(MARK) != 1:
        raise ValueError("Check discussion sequence or insertion marker")
    digest = hashlib.sha256(source.encode()).hexdigest()
    if not source.strip() or digest in page or not label.strip():
        raise ValueError("Empty or duplicate discussion")
    body = subprocess.run(
        ["pandoc", "-f", "markdown+tex_math_single_backslash-raw_html-raw_tex-smart-raw_attribute-native_divs-native_spans",
         "-t", "html5", "--mathml", "--wrap=none", "--shift-heading-level-by=1", "--id-prefix=" + key + "-"],
        input=source, capture_output=True, text=True, check=True
    ).stdout
    if re.search(r'<(?:img|script|iframe|object|embed|video|audio)\b|href="(?!https?://|#|\?)', body, re.I):
        raise ValueError("Use only text and web links in the discussion archive")
    entry = f'''<template data-discussion="{key}" data-label="{html.escape(label)}" data-date="{day}" data-sha256="{digest}">
<article>{body}</article>
<pre data-source>{html.escape(source, quote=False)}</pre>
</template>'''
    return page.replace(MARK, entry + "\n      " + MARK)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("label")
    parser.add_argument("date", type=date.fromisoformat)
    args = parser.parse_args()
    INDEX.write_text(append(INDEX.read_text(), args.source.read_text(), args.label, args.date))
