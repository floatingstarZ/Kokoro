"""Pinned input files and the distinction between the release and Table 6."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HOME = ROOT / ".kokoro/benchmarks/expansion/mab"
BASE_GROUPS = ("dataset", "official", "tokenizers")
EXTRA_GROUPS = ("papers", "comparison", "mquake")
LME = "longmemeval_s*"
SUM = "infbench_sum_eng_shots2"
REC = "recsys_redial_full"
EVENT = "eventqa_full"
DET = "detective_qa"
# Each tuple is (split, number of source rows, number of questions, template).
SOURCES = {
    "ruler_qa1_197K": ("Accurate_Retrieval", 1, 100, "ruler_qa"),
    "ruler_qa2_421K": ("Accurate_Retrieval", 1, 100, "ruler_qa"),
    EVENT: ("Accurate_Retrieval", 5, 500, "eventqa"),
    LME: ("Accurate_Retrieval", 5, 300, "longmemeval"),
    **{
        f"icl_{name}shot_balance": ("Test_Time_Learning", 1, 100, "in_context_learning")
        for name in (
            "banking77_5900",
            "clinic150_7050",
            "nlu_8296",
            "trec_coarse_6600",
            "trec_fine_6400",
        )
    },
    REC: ("Test_Time_Learning", 1, 200, "recsys_redial"),
    SUM: ("Long_Range_Understanding", 100, 100, "infbench_sum"),
    DET: ("Long_Range_Understanding", 10, 71, "detective_qa"),
    **{
        f"factconsolidation_{hop}_{size}k": ("Conflict_Resolution", 1, 100, "factconsolidation")
        for hop in ("sh", "mh")
        for size in (262, 6, 32, 64)
    },
    **{f"eventqa_{size}": ("Accurate_Retrieval", 5, 500, "eventqa") for size in (65536, 131072)},
}
PAPER = tuple(
    s
    for s, (*_, task) in SOURCES.items()
    if (task != "eventqa" or s == EVENT) and (task != "factconsolidation" or s.endswith("_262k"))
)
SPLITS = tuple(dict.fromkeys(spec[0] for spec in SOURCES.values()))


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "duplicate JSON key")
    return result


def _invalid(value):
    raise ValueError(f"nonfinite JSON number: {value}")


def parse(text):
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid)


def read(path):
    return parse(path.read_bytes())


def encode(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def digest(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


LOCK = read(HERE / "sources.lock.json")
REVISION = LOCK["dataset"]["revision"]


def local(path):
    """All generated files must stay in the private MAB tree."""
    check(
        HOME.resolve() == HOME and path.resolve().is_relative_to(HOME) and path.resolve() == path,
        "invalid or symlinked MAB path",
    )
    return path


def save(path, value):
    local(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    content = encode(value) + b"\n"
    if path.exists():
        check(path.read_bytes() == content, f"refusing to replace {path.name}")
        return
    with path.open("xb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(content)


def source_file(group, name):
    return local(HOME / LOCK[group]["dir"] / name)


def verified(group, name):
    spec = LOCK[group]["files"][name]
    path = source_file(group, name)
    check(
        path.is_file()
        and path.stat().st_size == spec["bytes"]
        and file_sha(path) == spec["sha256"],
        f"missing or changed {group}/{name}",
    )
    return path


def verify_files(groups=BASE_GROUPS):
    for group in groups:
        for name in LOCK[group]["files"]:
            verified(group, name)


def rows(columns=None):
    """Yield stable split, physical row and projected record in file order."""
    import pyarrow.parquet as pq

    for split in SPLITS:
        path = verified("dataset", f"data/{split}-00000-of-00001.parquet")
        with pq.ParquetFile(path) as table:
            batches = table.iter_batches(batch_size=1, columns=columns, use_threads=False)
            for index, batch in enumerate(batches):
                (record,) = batch.to_pylist()
                source = record["metadata"]["source"]
                check(source in SOURCES and SOURCES[source][0] == split, "unknown source")
                yield split, index, record


def project_file(relative):
    path = ROOT / relative
    check(
        path.is_file() and path.resolve() == path and file_sha(path) == LOCK["project"][relative],
        f"missing or changed project reference: {relative}",
    )
    return path
