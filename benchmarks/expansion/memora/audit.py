"""Offline provenance and input checks. Only the data passes require ijson."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tarfile

if __package__:
    from .adapter import BLOCK, amb_sessions, cleaned_sessions
else:
    from adapter import BLOCK, amb_sessions, cleaned_sessions

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2] / ".kokoro/benchmarks"
REFS = LAB / "expansion/memora/refs"
LOCK = json.loads((HERE / "sources.lock.json").read_bytes())


def offline(event, args):
    if event.startswith(("socket.", "subprocess.")) or event == "os.system":
        raise PermissionError("offline checks only")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def checked(path, sha):
    require(path.resolve() == path and path.is_relative_to(LAB), "unexpected input path")
    with path.open("rb") as f:
        actual = hashlib.file_digest(f, "sha256").hexdigest()
    require(actual == sha, f"SHA-256 mismatch: {path.name}")
    return path


def sources(name):
    """Read only the files pinned inside the matching GitHub commit archive."""
    pin = LOCK[name]
    path = checked(REFS / f"{name}.tar.gz", pin["archive_sha256"])
    files = {}
    with tarfile.open(path, "r:gz") as tar:
        rev = pin["revision"]
        require(tar.pax_headers.get("comment") == rev, "archive revision mismatch")
        prefix = pin["repo"].split("/")[1] + "-" + rev + "/"
        for rel, expected in pin["files"].items():
            member = tar.getmember(prefix + rel)
            require(member.isfile(), "non-file archive member")
            data = tar.extractfile(member).read()
            require(hashlib.sha256(data).hexdigest() == expected, f"file mismatch: {rel}")
            files[rel] = data
    return files


def verify_sources():
    memora, raw = sources("memora"), sources("rawrag")
    config = raw["methods/EverCore/evaluation/config/systems/memora.yaml"]
    require(LOCK["memora"]["revision"].encode() in config, "different Memora revision")
    for paper, expected in LOCK["papers"].items():
        checked(REFS / f"{paper}.pdf", expected)
    evaluator = LOCK["official_evaluator"]["files"]
    checked(REFS / "evaluate_qa.py", evaluator["src/evaluation/evaluate_qa.py"])
    checked(REFS / "longmemeval.md", evaluator["README.md"])
    return {
        "memora_files": len(memora),
        "rawrag_files": len(raw),
        "papers": list(LOCK["papers"]),
        "evaluator_files": len(evaluator),
    }


def inventory(sessions, stats):
    sizes = [len(session.turns) for session in sessions]
    stats["histories"] += 1
    stats["sessions"] += len(sizes)
    stats["turns"] += sum(sizes)
    stats["long_sessions"] += sum(n > BLOCK for n in sizes)
    stats["histories_with_long_sessions"] += max(sizes) > BLOCK
    stats["omitted_by_first_block"] += sum(max(0, n - BLOCK) for n in sizes)
    stats["all_blocks"] += sum((n + BLOCK - 1) // BLOCK for n in sizes)
    stats["empty_turns"] += sum(not text.strip() for s in sessions for _, text in s.turns)


def check_cleaned():
    import ijson

    folder = LAB / "data/2026-12/longmemeval-s"
    pins = LOCK["cleaned"]["files"]
    checked(folder / "README.md", pins["README.md"])
    name = "longmemeval_s_cleaned.json"
    stats, types, abstentions, seen = Counter(), Counter(), Counter(), set()
    with checked(folder / name, pins[name]).open("rb") as f:
        for row in ijson.items(f, "item"):
            key = row["question_id"]
            require(key not in seen, "duplicate question")
            seen.add(key)
            types[row["question_type"]] += 1
            if key.endswith("_abs"):
                stats["abstentions"] += 1
                abstentions[row["question_type"]] += 1
            sessions = cleaned_sessions(row)
            inventory(sessions, stats)
            ids = row["haystack_session_ids"]
            stats["repeated_session_ids"] += len(ids) - len(set(ids))
            stats["answer_prefixed_ids"] += sum(x.startswith("answer") for x in ids)
            dates = [s.at for s in sessions]
            end = datetime.strptime(row["question_date"], "%Y/%m/%d (%a) %H:%M")
            stats["out_of_order_histories"] += dates != sorted(dates)
            stats["same_day_later_sessions"] += sum(
                d > end and d.date() == end.date() for d in dates
            )
            stats["later_day_sessions"] += sum(d.date() > end.date() for d in dates)
            stats["histories_after_cutoff"] += max(dates) > end
            stats["histories_entirely_after_cutoff"] += min(dates) > end
    require(len(seen) == 500 and stats["abstentions"] == 30, "unexpected S denominator")
    return {"by_type": types, "abstentions_by_type": abstentions, **stats}


def mini_inputs():
    """Yield (key, sessions, retrieval query, date). Key is for joining outputs only."""
    import ijson

    pins = LOCK["mini700"]["files"]
    panel = LAB / "mini700/long"
    blind = checked(panel / "blind.json", pins["long/blind.json"])
    history = checked(panel / "history.json", pins["long/history.json"])
    docs = checked(REFS / "amb-documents.json.gz", pins["data/longmemeval/s/documents.json.gz"])
    wanted = {"user", "retrieval", "meta.query_timestamp"}
    rows = defaultdict(dict)
    with blind.open("rb") as f:
        for path, event, value in ijson.parse(f):
            key, _, field = path.partition(".")
            if field in wanted:
                require(
                    event == "string" and value.strip() and field not in rows[key],
                    "bad blind field",
                )
                rows[key][field] = value
    require(len(rows) == 140 and all(r.keys() == wanted for r in rows.values()), "bad blind panel")
    by_user = {r["user"]: key for key, r in rows.items()}
    require(len(by_user) == 140, "expected independent histories")
    banks = defaultdict(list)
    with gzip.open(docs, "rb") as f:
        for doc in ijson.items(f, "item"):
            uid = doc["user_id"]
            if uid in by_user:
                banks[uid].append({"timestamp": doc["timestamp"], "content": doc["content"]})
    with history.open("rb") as f:
        for uid, lines in ijson.kvitems(f, ""):
            require(uid in by_user, "unexpected or repeated history")
            key = by_user.pop(uid)
            r = rows[key]
            end = r["meta.query_timestamp"]
            yield key, amb_sessions(lines, banks.pop(uid), end), r["retrieval"], end
    require(not by_user and not banks, "missing AMB history")


def check_mini():
    stats = Counter()
    for _, sessions, _, _ in mini_inputs():
        inventory(sessions, stats)
        stamps = Counter(s.at for s in sessions)
        stats["distinct_history_times"] += len(stamps)
        stats["tied_time_groups"] += sum(n > 1 for n in stamps.values())
        stats["midnight_utc"] += sum(s.at.isoformat().endswith("T00:00:00+00:00") for s in sessions)
    require(stats["histories"] == 140, "incomplete panel")
    return stats


def packages():
    """Distribution metadata only. Avoid importing any upstream SDK or model."""
    from importlib.metadata import PackageNotFoundError, version

    names = ("ijson openai azure-identity hydra-core omegaconf chromadb rank-bm25 "
             "torch transformers peft markdownify importlib-metadata jinja2 nltk "
             "pandas bert-score rouge-score sentence-transformers tiktoken").split()
    found = {}
    for name in names:
        try:
            found[name] = version(name)
        except PackageNotFoundError:
            found[name] = None
    return {"python": sys.version.split()[0], "distributions": found}


def main():
    sys.addaudithook(offline)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cleaned", action="store_true", help="check S-500 input metadata")
    parser.add_argument("--mini", action="store_true", help="match public AMB documents to Mini700")
    parser.add_argument("--packages", action="store_true", help="inspect package metadata only")
    args = parser.parse_args()
    report = {
        "mode": "input_audit_only",
        "sources": verify_sources(),
        "lock_sha256": hashlib.sha256((HERE / "sources.lock.json").read_bytes()).hexdigest(),
    }
    if args.packages:
        report["environment"] = packages()
    if args.cleaned:
        report["cleaned"] = check_cleaned()
    if args.mini:
        report["mini"] = check_mini()
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
