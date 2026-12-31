"""Optional pure checks for an authorized, pre-projected evidence pair.

No file, model or benchmark access. Running this module only checks synthetic cases.
The caller must independently establish archive provenance. A file-arm prefix copied
onto the archive record, a self-issued hash or a label scan cannot establish it.
A rejection blocks the corresponding claim, not a license to silently replace a case.
"""
import hashlib
import json
import re

AMB = "9905feb48f7f0a820629ac06a88b75ecfef77b7f"
MARKER = "<EVIDENCE_SLOT>"
# Triage suspicious metadata, not answer-string matching. Review flags blind.
FLAGS = re.compile(
    r"_answer_|_abs\b|·\s*chunk:|longmemeval-s-u|conv-\d+_(?:q|session_)|"
    r"\b(?:gold_(?:answers?|ids?)|judge_(?:score|reason)|has_answer|query_id|"
    r"question_(?:category|type)|why_unanswerable|rubric_scores?|raw_response)\b", re.I)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def check_projection(row, *, qid, query_sha, clean_sha):
    """Only the sanitized projection, after blind, reversible chunk-ID removal."""
    require(set(row) == {"query_id", "query_sha", "context"}, "projection fields")
    require(isinstance(qid, str) and qid and row["query_id"] == qid
            and isinstance(query_sha, str) and re.fullmatch("[0-9a-f]{64}", query_sha)
            and row["query_sha"] == query_sha, "wrong question")
    require(isinstance(row["context"], str) and sha(row["context"]) == clean_sha, "context drift")
    require(not FLAGS.search(row["context"]), "label review")
    require(not re.search(r"(?<!\w)" + re.escape(qid) + r"(?!\w)", row["context"], re.I),
            "ID review")
    return row["context"]


def check_scope(expected, archive, files):
    """Each is an independent SHA-256 over the SAME canonical scope manifest.

    Include user, ordered original visible turns, exclusive cutoff, as-of date,
    actual retrieval query and accessible fields. Supply None for unproven scope.
    Use original turns, not retrieval results or locally generated chunk IDs.
    """
    require(isinstance(expected, str) and re.fullmatch("[0-9a-f]{64}", expected)
            and expected == archive == files, "unproven or unequal retrieval scope")


def check_readers(template, spec, archive, files):
    """Compare logged Reader requests to a separately frozen context-free control.

    template = standard Reader text rendered with MARKER as the context.
    spec = frozen fscall Reader spec omitting input. Each arm is a triple of
    (independently sealed evidence body, actual raw request text, actual spec).
    The caller must first verify the raw frame binding and transport isolation.
    Empty retrievals are handled by the predeclared scoring rule outside this check.
    """
    require(template.count(MARKER) == 1, "ambiguous template")
    require(set(spec) == {"stage","model","effort","cli","profile","amb","prefix",
                         "benchmark","id","part","schema"}, "spec fields")
    require(spec["stage"] == "reader" and spec["part"] == "answer" and spec["amb"] == AMB
            and spec["id"] and spec["effort"] == "high",
            "wrong reader protocol")
    for body, text, observed in (archive, files):
        require(body.strip() and MARKER not in body, "empty or ambiguous evidence")
        require(text == template.replace(MARKER, body) and text.count(body) == 1,
                "evidence slot or outside prompt changed")
        require(observed == dict(spec, input=sha(text)), "reader specification drift")
        require(not FLAGS.search(text), "label review")
        qid = re.escape(str(spec["id"]))
        require(not re.search(r"(?<!\w)" + qid + r"(?!\w)", text, re.I), "ID review")


def self_test():
    template = "History\n" + MARKER + "\nQuestion?"
    spec = dict(stage="reader", model="sample", effort="high", cli="sample", profile="C",
                amb=AMB, prefix=sha("prefix"), benchmark="long", id="synthetic-id",
                part="answer", schema={"type":"object"})
    def arm(body):
        text = template.replace(MARKER, body)
        return body, text, dict(spec, input=sha(text))
    a, b = arm("Synthetic A"), arm("Synthetic B")
    row = dict(query_id=spec["id"], query_sha=sha("Question?"), context=a[0])
    def project(r):
        return check_projection(r, qid=spec["id"], query_sha=sha("Question?"), clean_sha=sha(a[0]))
    project(row)
    check_scope(*([sha("scope")] * 3))
    check_readers(template, spec, a, b)
    rejected = [
        lambda: project(dict(row, score=0)),
        lambda: project(dict(row, gold_answers=[])),
        lambda: project(dict(row, answer="unused")),
        lambda: project(dict(row, query_sha=sha("other"))),
        lambda: project(dict(row, context="replaced")),
        lambda: check_scope(sha("scope"), None, sha("scope")),
        lambda: check_scope(sha("scope"), sha("future"), sha("scope")),
        lambda: check_readers(template, spec, a, arm("u7_answer_bin")),
        lambda: check_readers(template, spec, a, arm("synthetic-id")),
        lambda: check_readers(template, spec, a, arm("item_abs")),
        lambda: check_readers(template, spec, a, arm("")),
        lambda: check_readers(template, spec, a, arm(MARKER)),
        lambda: check_readers(template, spec, a, (b[0], b[1]+" extra advice", b[2])),
        lambda: check_readers(template, spec, a, (b[0], b[1], dict(b[2], schema={}))),
        lambda: check_readers(template, spec, a, (b[0], b[1], dict(b[2], input="wrong"))),
    ]
    for probe in rejected:
        try:
            probe()
        except ValueError:
            continue
        raise RuntimeError("synthetic guard failure")
    return {"synthetic_only": True, "accepted": 3, "rejected": len(rejected)}


if __name__ == "__main__":
    print(json.dumps(self_test()))
