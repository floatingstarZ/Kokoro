"""Pinned inputs and byte-stable, local-only artifacts. Never import upstream code."""

import ast
import hashlib
import json
import os
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE.parents[2] / ".kokoro/benchmarks/expansion/meme"
LOCK_BYTES = (HERE / "sources.lock.json").read_bytes()
LOCK = json.loads(LOCK_BYTES)
SUITE = LOCK["default"]["revision"]
VARIANT = LOCK["default"]["variant"]
TASKS = ("ER", "Agg", "Tr", "Del", "Cas", "Abs")
GATED = ("Del", "Cas", "Abs")
PHASES = ("before", "after")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    # Source order matters for Agg. Never alphabetize entity keys.
    return (
        json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        + "\n"
    ).encode()


def decode(data):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate JSON key")
        return result

    return json.loads(data, object_pairs_hook=unique)


def assets():
    for name, spec in LOCK["sources"].items():
        for path, info in spec["files"].items():
            yield name, path, info["sha256"], spec["url"] + path


def source(name, path):
    info = LOCK["sources"][name]["files"][path]
    data = (CACHE / "sources" / name / path).read_bytes()
    require(
        len(data) == info["bytes"] and sha(data) == info["sha256"],
        f"source drift: {name}/{path}",
    )
    return data


def episodes(version=SUITE, variant=VARIANT):
    return decode(source(version, f"meme_{variant}.json"))


def audit_items():
    return decode(source("MEME-public", "results/judge_audit_144.json"))["items"]


def templates():
    """Read only string constants from SHA-checked files. No imports or eval."""
    result = {}
    for path in ("code/agents/base.py", "code/eval/judge.py"):
        tree = ast.parse(source("MEME-public", path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name.endswith("_PROMPT") and isinstance(node.value, ast.Constant):
                    require(
                        name not in result and isinstance(node.value.value, str),
                        "ambiguous prompt",
                    )
                    result[name] = node.value.value
    return result


def save(path, data, *, verify=False):
    """Reject drift, including partial writes. Never overwrite a previous batch."""
    require(path.resolve().is_relative_to(CACHE.resolve()), "outside local cache")
    if verify or path.exists():
        require(path.read_bytes() == data, f"artifact drift: {path.name}")
        return
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.link(tmp, path)
        finally:
            tmp.unlink()
