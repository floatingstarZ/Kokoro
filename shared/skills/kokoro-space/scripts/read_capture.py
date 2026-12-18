#!/usr/bin/env python3
"""Reconstruct one model request or print its full response, even from an offline copy."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys


def requests(path):
    """Reconstitute a capture in order. Each service start begins with a full request."""
    prior_id, prior = None, ""
    with path.open() as f:
        for line in f:
            item = json.loads(line)
            if item["base"] and item["base"] != prior_id:
                raise ValueError("请求链缺失")
            n = item["suffix"]
            body = prior[: item["prefix"]] + item["body"] + (prior[-n:] if n else "")
            if hashlib.sha256(body.encode()).hexdigest() != item["sha256"]:
                raise ValueError("请求校验失败")
            yield item["id"], body, item["encoding"]
            prior_id, prior = item["id"], body


def read(folder, key, response=False):
    if response:
        with (folder / "responses.jsonl").open() as f:
            for line in f:
                record = json.loads(line)
                if record["id"] == key:
                    return (
                        record["body"].encode()
                        if record["encoding"] == "utf-8"
                        else base64.b64decode(record["body"])
                    )
    else:
        for uid, body, encoding in requests(folder / "requests.jsonl"):
            if uid == key:
                return body.encode() if encoding == "utf-8" else base64.b64decode(body)
    raise ValueError("未找到请求 ID")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Agent 的 capture 目录")
    parser.add_argument("id", help="index.jsonl 中的 id")
    parser.add_argument("--response", action="store_true")
    try:
        args = parser.parse_args()
        sys.stdout.buffer.write(read(args.folder, args.id, args.response))
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc))
