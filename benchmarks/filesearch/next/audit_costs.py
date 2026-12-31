"""Independent read-only review of a closed fs-search V2 study. No project imports.

Example from benchmarks/filesearch:
    ./run /path/to/review_v2.py Read45 Read --base W2
Reads the requested arms, immutable source hashes and referenced RPC call ledgers.
Never scans studies or RPC stores. Outputs aggregate JSON only. No raw frames.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from statistics import fmean
import sys

CORE = ("long", "locomo", "replay", "beam", "life")
SUITES = CORE + ("meme", "mab")
STAGES = ("search", "reader", "judge")
TOKENS = ("inputTokens", "outputTokens", "totalTokens", "cachedInputTokens",
          "cacheWriteInputTokens", "reasoningOutputTokens")
TASKS = {"Agg", "Cas", "Abs", "Del", "ER", "Tr"}
MAB = {
    "Accurate_Retrieval": ("ruler_qa1_197K", "ruler_qa2_421K", "eventqa_full", "longmemeval_s*"),
    "Conflict_Resolution": ("factconsolidation_sh_262k", "factconsolidation_mh_262k"),
    "Long_Range_Understanding": ("infbench_sum_eng_shots2", "detective_qa"),
    "Test_Time_Learning": ("recsys_redial_full", "icl_banking77_5900shot_balance",
                           "icl_clinic150_7050shot_balance", "icl_nlu_8296shot_balance",
                           "icl_trec_coarse_6600shot_balance", "icl_trec_fine_6400shot_balance"),
}


class AuditError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise AuditError(message)


def valid_name(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,54}", value),
            "invalid study or arm name")
    return value


def is_hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def sha(data):
    return sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                          separators=(",", ":")).encode())


def unique_pairs(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON field")
    return obj


def parse(data):
    return json.loads(data, object_pairs_hook=unique_pairs)


def stamp(value):
    t = datetime.fromisoformat(value)
    require(t.tzinfo is not None, "timezone missing")
    return t


def matches(actual, expected, label):
    """Check a sealed report recursively, including complete key sets."""
    if isinstance(expected, dict):
        require(isinstance(actual, dict) and actual.keys() == expected.keys(), label)
        for k, x in expected.items():
            matches(actual[k], x, label)
    elif isinstance(expected, (tuple, list)):
        require(isinstance(actual, list) and len(actual) == len(expected), label)
        for x, y in zip(actual, expected):
            matches(x, y, label)
    elif type(expected) is float:
        require(type(actual) in (int, float) and math.isclose(actual, expected, rel_tol=1e-12,
                                                              abs_tol=1e-9), label)
    else:
        require(actual == expected and type(actual) is type(expected), label)


def stats(values):
    """Nearest rank; calculate P95 on per-question sums, never on individual calls."""
    x = sorted(values)
    n = len(x)
    require(n, "empty distribution")
    total = sum(x) if all(type(v) is int for v in x) else round(math.fsum(x), 5)
    return dict(sum=total, mean=round(fmean(x), 6), min=x[0],
                p50=x[(n-1)//2], p95=x[(95*n+99)//100-1], max=x[-1])


def add(counters):
    acc = Counter()
    for c in counters:
        acc.update(c)
    return acc


def charge(attempt):
    status = attempt["status"]
    require(status in ("ok", "failed"), "invalid attempt state")
    wall = attempt["wall"]
    ms = Decimal(str(wall)) * 1000
    require(type(wall) in (int, float) and ms.is_finite() and ms >= 0 and
            ms == ms.to_integral_value(), "invalid wall duration")
    c = Counter(attempts=1, failures=int(status == "failed"), ms=int(ms))
    usage = attempt.get("usage")
    if usage is None or usage == {}:
        require(status == "failed", "successful attempt missing usage")
        c["missing_usage"] = 1
        return c
    require(set(TOKENS) <= usage.keys() and all(type(usage[f]) is int and usage[f] >= 0
                                                for f in TOKENS), "usage schema")
    require(usage["inputTokens"] + usage["outputTokens"] == usage["totalTokens"]
            and usage["cachedInputTokens"] <= usage["inputTokens"]
            and usage["cacheWriteInputTokens"] <= usage["inputTokens"]
            and usage["reasoningOutputTokens"] <= usage["outputTokens"], "token identity")
    c.update({f:usage[f] for f in TOKENS})
    return c


def stage_summary(c):
    return dict(calls=c["calls"], attempts=c["attempts"], failures=c["failures"],
                missing_usage=c["missing_usage"], input_tokens=c["inputTokens"],
                output_tokens=c["outputTokens"], total_tokens=c["totalTokens"],
                cached_input_tokens=c["cachedInputTokens"], cache_write_tokens=c["cacheWriteInputTokens"],
                reasoning_tokens=c["reasoningOutputTokens"], serial_s=c["ms"]/1000)


def compare_stage(saved, c):
    require(saved.keys() <= {"calls", "attempts", "failures", "wall", *TOKENS}, "unknown cost field")
    # Top-level counters in the original summary can omit zero-valued fields.
    for field in ("calls", "attempts", "failures", *TOKENS):
        matches(saved.get(field, 0), int(c[field]), "cost stage mismatch: " + field)
    matches(saved.get("wall", 0), c["ms"]/1000, "cost stage wall mismatch")


def score_report(rows):
    """Rebuild macros from immutable row marks. No external labels or new judgments."""
    scored = defaultdict(list)
    tasks, sources = defaultdict(list), defaultdict(list)
    for z in rows.values():
        s, x = z["suite"], z["score"]
        require(s in SUITES, "unknown suite")
        if x is None:
            continue
        require(type(x) in (bool,int,float) and 0 <= x <= 1, "invalid grade")
        scored[s].append(float(x))
        if s == "meme":
            require(z["task"] in TASKS, "unknown MEME task")
            tasks[z["task"]].append(float(x))
        if s == "mab":
            sources[z["source"]].append(float(x))
    macro = {s:fmean(scored[s]) for s in CORE if scored.get(s)}
    if len(macro) == len(CORE):
        macro["core"] = fmean(macro.values())
    if set(tasks) == TASKS:
        macro["meme"] = fmean(fmean(tasks[k]) for k in sorted(tasks))
    abilities = {}
    required = {s for group in MAB.values() for s in group}
    require(sources.keys() <= required, "unknown MAB source")
    if set(sources) == required:
        for group, members in MAB.items():
            means = [fmean(sources[k]) for k in members]
            if group == "Test_Time_Learning":
                means = [means[0], fmean(means[1:])]
            abilities[group] = fmean(means)
        macro["mab"] = fmean(abilities.values())
    return dict(scores=macro, denominators={k:len(v) for k,v in scored.items()},
                meme={k:[int(sum(v)),len(v)] for k,v in tasks.items()}, mab=abilities)


def marks_summary(rows, rebuilt):
    n = Counter(x["suite"] for x in rows.values())
    zeros = Counter(x["suite"] for x in rows.values() if x["score"] == 0)
    valid = rebuilt["denominators"]
    groups = {"core":CORE, **{s:(s,) for s in SUITES}, "all":SUITES}
    def counts(members):
        total = sum(n[s] for s in members)
        scored = sum(valid.get(s,0) for s in members)
        return dict(n=total, scored=scored, zero=sum(zeros[s] for s in members), null=total-scored)
    replay = [r["literal"] for r in rows.values() if r["suite"] == "replay" and "literal" in r]
    return dict(replay_literal_pct=round(100*fmean(replay), 8) if replay else None,
                scores_pct={s:round(100*rebuilt["scores"][s],8) if s in rebuilt["scores"] else None
                            for s in ("core",*SUITES)},
                counts={s:counts(m) for s,m in groups.items()},
                meme_correct_and_n=rebuilt["meme"],
                mab_abilities_pct={k:round(100*x,8) for k,x in rebuilt["mab"].items()})


def paired(left, right):
    """Positive means requested arm beats --base. Null is not a tie or a zero."""
    require(left.keys() == right.keys(), "paired case mismatch")
    groups = {s:Counter() for s in ("all","core",*SUITES)}
    for k, a in left.items():
        b = right[k]
        require(all(a.get(j)==b.get(j) for j in ("id","bank","view","suite","split",
                                                   "task","phase","source")), "paired identity mismatch")
        x, y = a["score"], b["score"]
        if x is None or y is None:
            key = "both_null" if x is y else "arm_null" if x is None else "base_null"
        else:
            key = "wins" if x>y else "losses" if x<y else "ties"
        for s in ("all",a["suite"]) + (("core",) if a["suite"] in CORE else ()):
            groups[s][key] += 1
    out = {}
    for s,c in groups.items():
        out[s] = dict(n=sum(c.values()), comparable=c["wins"]+c["losses"]+c["ties"],
                      wins=c["wins"], ties=c["ties"], losses=c["losses"],
                      both_null=c["both_null"], arm_null=c["arm_null"], base_null=c["base_null"])
    return out


def read_bytes(root, relative):
    p = root / relative
    require(p.is_relative_to(root) and p == p.resolve(), "unsafe path")
    try:
        return p.read_bytes()
    except FileNotFoundError as exc:
        # Never put a question ID or RPC key in an error message.
        label = p.parent.name if p.parent.name in (
            "evidence", "first_time", "inference", "judgments", "calls") else p.name
        raise AuditError("missing " + label) from exc


def read(root, relative):
    return parse(read_bytes(root, relative))


def v2_root():
    # Discover only the fixed storage root, never enumerate any studies.
    for origin in (Path(__file__).resolve().parent, Path.cwd().resolve()):
        for parent in (origin, *origin.parents):
            here = parent / ".kokoro" / "benchmarks" / "fs-search" / "v2"
            if here.is_dir():
                require(here == here.resolve(), "storage root is a symlink")
                return here
    raise AuditError("v2 store not found")


@dataclass
class Call:
    spec: dict
    total: Counter
    posted: Counter
    output: dict
    origin: str
    end: datetime
    ledger_sha: str
    window: Counter


class Study:
    def __init__(self, root, name, requested):
        self.root = root
        self.folder = root / "studies" / valid_name(name)
        done = read(self.folder, "done.json")
        frozen = read(self.folder, "frozen.json")
        lock = read(self.folder, "lock.json")
        self.lock = lock
        self.seal = digest(lock)
        self.receipts = done["receipts"]
        self.begin, self.end = stamp(frozen["at"]), stamp(done["at"])
        require(self.seal == frozen["digest"] == done["lock"] and self.begin <= self.end
                and name == lock["name"], "inconsistent study seal")
        require(self.receipts.keys() == lock["arms"].keys() and
                all(is_hash(k) for k in self.receipts.values()), "incomplete receipts")
        require(all(valid_name(a) in lock["arms"] for a in requested), "arm not in lock")
        self.split = lock["split"]
        require(self.split in ("dev", "probe", "p85", "extra", "quick", "edge", "p2", "p3", "k", "y", "z"),
                "unsupported split")
        self.n = lock["inputs"]["count"]
        require(type(self.n) is int and self.n > 0 and is_hash(lock["inputs"]["items"]), "panel seal")
        self.runtime = lock["runtime"]["runtime"]
        self.linked = {}
        self.used = defaultdict(set)
        sources = 0
        for sub, files in (("source", lock["code"]), ("source/external", lock["runtime"]["external"])):
            for rel, want in files.items():
                require(not Path(rel).is_absolute() and ".." not in Path(rel).parts, "unsafe source")
                require(sha(read_bytes(self.folder / sub, rel)) == want, "source seal mismatch")
                sources += 1
        self.info = dict(study=name, split=self.split, n=self.n, lock_sha256=self.seal,
                         frozen_at=frozen["at"], done_at=done["at"], sources_checked=sources,
                         frozen_weekly_stop_pct=lock["weekly"], arms_checked=requested)

    def call(self, arm, stage, key, case, part, cutoff):
        """Charge one business reference. Track unique keys separately across arms."""
        require(is_hash(key), "invalid RPC key")
        pair = (stage, key)
        if pair not in self.linked:
            raw = read_bytes(self.root, Path("rpc") / stage / "calls" / (key + ".json"))
            entry = parse(raw)
            spec, tries = entry["spec"], entry["attempts"]
            require(digest(spec) == key and digest(tries) == entry["digest"], "RPC digest mismatch")
            require(spec["stage"] == stage and is_hash(spec["input"]) and spec["effort"] == "high" and
                    spec["model"] == self.runtime["models"][int(stage == "judge")] and
                    all(spec[k] == self.runtime[k] for k in ("amb", "cli", "profile")),
                    "RPC runtime mismatch")
            require(1 <= len(tries) <= 2 and all(t["status"] == "failed" for t in tries[:-1]) and
                    tries[-1]["status"] == "ok", "RPC lacks a unique terminal success")
            final = tries[-1]
            meta = final["meta"]
            require(all(meta[k] == spec[k] for k in ("model", "effort")) and
                    not any(meta[f] for f in ("skills", "mcp", "memory")) and
                    meta["ephemeral"] and meta["isolated"], "RPC execution metadata")
            prev = None
            counters = []
            window = Counter()
            for t in tries:
                require(type(t["slot"]) is int and 0 <= t["slot"] < 8, "invalid RPC slot")
                start, end = stamp(t["start"]), stamp(t["end"])
                require((prev is None or prev <= start) and start <= end <= self.end,
                        "RPC timestamps inconsistent")
                prev = end
                counters.append(charge(t))
                if start >= self.begin:
                    window.update(counters[-1])
            total = add(counters)
            total["calls"] = 1
            # V1-compatible receipts include failed latency but only successful usage.
            posted = total.copy()
            for field in TOKENS:
                posted[field] = counters[-1][field]
            tag = self.root / "imports" / stage / (key + ".json")
            if tag.is_symlink() or tag.exists():
                require(read(tag.parent, tag.name) == dict(key=key, source=sha(raw)),
                        "import receipt mismatch")
                origin = "v1_import"
                window.clear()
            elif stamp(final["start"]) < self.begin:
                origin = "prior_v2"
            else:
                origin = "in_window"
            self.linked[pair] = Call(spec, total, posted, final["output"], origin, prev, sha(raw), window)
        rpc = self.linked[pair]
        spec = rpc.spec
        require(rpc.end <= cutoff and (spec["benchmark"], spec["id"], spec["prefix"]) ==
                (case["suite"], case["id"], case["prefix"]), "RPC case or time mismatch")
        if part is not None:
            require(spec["part"] == part, "RPC part mismatch")
        self.used[arm].add(pair)
        return rpc.total, rpc.posted, rpc.output

    def unique(self, keys):
        """Count each linked (stage, key) once, regardless of how many arms reference it."""
        def totals(selected):
            c = add(self.linked[p].total for p in selected)
            return dict(by_stage={s:sum(p[0] == s for p in selected) for s in STAGES},
                        calls=c["calls"], attempts=c["attempts"], total_tokens=c["totalTokens"],
                        missing_usage=c["missing_usage"])
        # A retry can straddle the freeze. Count timed attempts independently of key provenance.
        during = add(self.linked[p].window for p in keys)
        return dict(total=totals(keys),
                    ledger_sha256=digest([[s,k,self.linked[s,k].ledger_sha] for s,k in sorted(keys)]),
                    attempts_in_window=dict(attempts=during["attempts"], failures=during["failures"],
                                            total_tokens=during["totalTokens"],
                                            missing_usage=during["missing_usage"]), **{
            src:totals([p for p in keys if self.linked[p].origin == src])
            for src in ("v1_import", "prior_v2", "in_window")})


def check_grade(row, answer, judgments, meme, mab, marks):
    """Tie scores to available local evidence, without rebuilding gold-dependent tasks."""
    s, qid = row["suite"], row["id"]
    if s == "meme":
        require(row["phase"] in ("before", "after") and row["task"] in TASKS, "MEME metadata")
        if row["phase"] == "before":
            require(row["score"] is None and qid not in meme, "MEME pretest must be unscored")
            return
        rec = meme[qid]
        require(rec["task"] == row["task"], "MEME task mismatch")
        need = rec["before_id"]
        if need is not None:
            before = marks["meme__" + need]
            require(before["phase"] == "before" and before["score"] is None and
                    type(rec["before_pass"]) is bool, "MEME gating link")
        expected = rec["after_pass"] and (need is None or rec["before_pass"])
        matches(rec["correct"], expected, "MEME gated grade")
    elif s == "mab":
        expected = mab[qid]["value"]
        require(expected is not None, "empty MAB grade")
    elif s == "replay":
        require(not judgments and row["score"] is not None and row["literal"] in (0, 1),
                "replay receipt")
        # Literal choice equality is a diagnostic, not the official MCQ score.
        expected = row.get("without_empty_penalty", row["score"])
    elif s == "beam":
        require(judgments, "missing BEAM judgments")
        expected = fmean(part["score"] for part in judgments.values())
    else:
        require(s in CORE and set(judgments) == {"0"}, "core judgment parts")
        expected = judgments["0"]["correct"]
    if s in CORE and not answer["memory"]:
        matches(row["without_empty_penalty"], expected, "empty-memory pre-penalty grade")
        expected = 0
    matches(row["score"], expected, "grade receipt mismatch")


def verify_cost_summary(summary, posted, measures):
    for stage in STAGES:
        compare_stage(summary[stage], add(q[stage] for q in posted))
    online = [add((x["search"], x["reader"])) for x in posted]
    series = {**measures, "answer_totalTokens":[v["totalTokens"] for v in online],
              "answer_calls":[v["calls"] for v in online], "answer_wall":[v["ms"]/1000 for v in online]}
    require(summary.keys() == set(STAGES) | series.keys(), "unknown cost summary fields")
    for field, seq in series.items():
        exp = stats(seq)
        exp.update(sum=round(sum(seq), 3), mean=round(fmean(seq), 3))
        matches(summary[field], exp, "cost distribution mismatch: " + field)


def metric(rows, stages):
    per_q = [add(q[s] for s in stages) for q in rows]
    return dict(**stage_summary(add(per_q)),
                per_question=dict(tokens=stats(v["totalTokens"] for v in per_q),
                                  calls=stats(v["calls"] for v in per_q),
                                  serial_s=stats(v["ms"]/1000 for v in per_q)))


@dataclass
class Arm:
    summary: dict
    marks: dict
    histories: dict
    evidence: dict
    macro: dict


def audit_arm(study, arm):
    d = study.folder / "arms" / arm
    start, end = read(d, "start.json"), read(d, "end.json")
    t0, t1 = stamp(start["at"]), stamp(end["at"])
    require(study.begin <= t0 <= t1 <= study.end, "arm interval not sealed")
    manifest = read(d, "manifest.json")
    style, mode = study.lock["arms"][arm]
    expected = dict(lock=study.seal, rows=study.lock["inputs"]["items"],
                    trial=dict(name=arm, style=style, mode=mode, split=study.split, only="all"))
    require(manifest == expected and digest(manifest) == start["sha"], "manifest mismatch")
    costs = read(d, "costs.json")
    require(digest(costs) == study.receipts[arm], "arm receipt mismatch")
    raw_a, raw_s = read_bytes(d, "answers.json"), read_bytes(d, "scores.json")
    require((sha(raw_a), sha(raw_s)) == (costs["answers"], costs["scores"]), "arm file hash")
    answers, scores = parse(raw_a), parse(raw_s)
    require(answers["experiment"] == start["sha"] and digest(answers) == end["sha"]
            and scores["answers"] == answers["digest"], "answer seal mismatch")
    for f in (answers, scores, costs):
        require(digest(f["rows"]) == f["digest"], "row digest mismatch")
    cases, marks, receipts = answers["rows"], scores["rows"], costs["rows"]
    require(len(cases) == study.n and cases.keys() == marks.keys() == receipts.keys(),
            "missing, extra or unpaired rows")
    extensions = {}
    for s, field in (("meme", "rows"), ("mab", "items")):
        ids = {x["id"] for x in marks.values() if x["suite"] == s and x.get("phase") != "before"}
        extensions[s] = read(d, s + ".json")[field] if ids else {}
        require(extensions[s].keys() == ids, "extension sidecar mismatch")
    data, posted, times = [], [], []
    measures = {f:[] for f in ("memory", "preview", "n")}
    identity, fingerprints, timings = {}, {}, {}
    for k, a in cases.items():
        z, receipt = marks[k], receipts[k]
        require(k == a["suite"] + "__" + a["id"] and a["suite"] in SUITES and
                "/" not in k and "\\" not in k, "unsafe or mismatched case")
        require(all(a[f] == z[f] for f in ("suite", "id", "view", "bank")) and
                a["key"] == z["reader"], "score case mismatch")
        row_split = study.split if study.split in ("k", "y", "z") else "dev"
        require(z["split"] == row_split, "row split mismatch")
        identity[k] = (a["prefix"], a["bank"], a["view"])
        path = k + ".json"
        require(read(d / "inference", path) == a, "inference sidecar mismatch")
        evidence = read(d / "evidence", path)
        trace = evidence["trace"]
        require(digest(evidence) == a["context"] and evidence["prefix"] == a["prefix"]
                and evidence["memory_tokens"] == a["memory"] and trace["preview"] == a["preview"]
                and trace["calls"] == a["calls"], "evidence link mismatch")
        fingerprints[k] = dict(body=digest(evidence["body"]), context=a["context"],
                               search_keys=digest(a["calls"]), reader_key=a["key"],
                               answer=digest(a["answer"]))
        for f in ("ids", "calls"):
            require(isinstance(trace[f], list) and len(set(trace[f])) == len(trace[f]),
                    "duplicate or invalid trace entries")
        require(all(receipt[f] == a[f] for f in ("id", "bank", "suite", "prefix", "memory", "preview"))
                and receipt["n"] == len(trace["ids"]), "cost row context mismatch")
        for field in measures:
            measures[field].append(receipt[field])
        ft = read(d / "first_time", path)
        at = stamp(ft["at"])
        require(ft["answer"] == digest(a) and t0 <= at <= t1 and
                math.isfinite(ft["seconds"]) and 0 <= ft["seconds"] <= (at-t0).total_seconds()+1,
                "first-time receipt mismatch")
        times.append(ft["seconds"])
        timings[k] = digest(ft)
        j = read(d / "judgments", path)
        require(j["answer"] == a["key"] and j["calls"] == z["judge"] and
                j["calls"].keys() == j["out"].keys(), "judgment link mismatch")
        refs = {"search":[(None, key) for key in trace["calls"]],
                "reader":[("answer", a["key"])], "judge":list(j["calls"].items())}
        actual_row, report_row = {}, {}
        for stage, links in refs.items():
            actual_row[stage], report_row[stage] = Counter(), Counter()
            for part, key in links:
                actual, booked, out = study.call(arm, stage, key, a, part,
                                                study.end if stage == "judge" else at)
                actual_row[stage].update(actual)
                report_row[stage].update(booked)
                if stage == "reader":
                    text = out["choice"].lower().strip("(). ") if "choice" in out else out["answer"]
                    require(text.strip() and text == a["answer"], "reader output mismatch")
                if stage == "judge":
                    require(digest(j["out"][part]) == digest(out), "judge output mismatch")
            compare_stage(receipt[stage], report_row[stage])
        check_grade(z, a, j["out"], extensions["meme"], extensions["mab"], marks)
        data.append(actual_row)
        posted.append(report_row)
    rebuilt = score_report(marks)
    matches(scores["report"], rebuilt, "score report mismatch")
    verify_cost_summary(costs["costs"], posted, measures)
    summary = dict(arm=arm, n=study.n, receipt_sha256=study.receipts[arm],
                   row_split=row_split, **marks_summary(marks, rebuilt),
                   by_stage={s:stage_summary(add(q[s] for q in data)) for s in STAGES},
                   inference=metric(data, STAGES[:2]), with_judge=metric(data, STAGES),
                   first_time_s=stats(times), first_time_sha256=digest(timings),
                   inference_batch_s=(t1-t0).total_seconds(),
                   unique=study.unique(study.used[arm]),
                   report_checks=dict(score_report=True, cost_rows=True, cost_summary=True),
                   posted_tokens=dict(inference=sum(r[s]["totalTokens"] for r in posted for s in STAGES[:2]),
                                      with_judge=sum(r[s]["totalTokens"] for r in posted for s in STAGES)))
    return Arm(summary, marks, identity, fingerprints, rebuilt["scores"])


def audit(name, arm, base=None):
    requested = [arm] if base is None else list(dict.fromkeys((arm, base)))
    study = Study(v2_root(), name, requested)
    left = audit_arm(study, arm)
    result, macro = left.summary, left.macro
    output = dict(ok=True, **study.info, p95_rank=(95*study.n + 99)//100,
                  arm=result, base=None, comparison=None)
    if base is not None:
        right = left if base == arm else audit_arm(study, base)
        ref, other_macro = right.summary, right.macro
        require(left.histories == right.histories, "different input histories")
        same = Counter()
        for k, fields in left.evidence.items():
            for field, value in fields.items():
                same[field] += int(value == right.evidence[k][field])
        delta = {s:round(100*(macro[s]-other_macro[s]), 8)
                 if s in macro and s in other_macro else None for s in ("core", *SUITES)}
        costs = {}
        for f in ("inference", "with_judge"):
            x, y = result[f], ref[f]
            costs[f] = dict(total_tokens=x["total_tokens"]-y["total_tokens"],
                            mean_tokens=round((x["total_tokens"]-y["total_tokens"])/study.n, 6),
                            calls=x["calls"]-y["calls"],
                            p95_s=round(x["per_question"]["serial_s"]["p95"] -
                                        y["per_question"]["serial_s"]["p95"], 3))
        u, v = study.used[arm], study.used[base]
        output["base"] = ref
        output["comparison"] = dict(direction="arm - base", score_delta_pp=delta,
                                    paired=paired(left.marks, right.marks), same_questions=dict(same),
                                    cost_delta=costs,
                                    shared=study.unique(u & v), union=study.unique(u | v))
    return output


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise AuditError("expected STUDY ARM [--base ARM]")


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("study")
    parser.add_argument("arm")
    parser.add_argument("--base")
    try:
        args = parser.parse_args()
        result = audit(args.study, args.arm, args.base)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
        return 0
    except (AuditError, OSError, ValueError, TypeError, LookupError, ArithmeticError, AttributeError) as exc:
        reason = str(exc) if isinstance(exc, AuditError) else type(exc).__name__
        print(json.dumps({"ok":False, "error":reason}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
