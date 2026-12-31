"""Read constant templates without importing the upstream model clients."""

from __future__ import annotations

import ast
import os
import re
from datetime import datetime
from functools import cache

from .data import LME, SOURCES, SUM, check, verified


def _tree(name):
    return ast.parse(verified("official", name).read_text(encoding="utf-8"))


def _fields(node):
    return {k.value: v for k, v in zip(node.keys, node.values, strict=True)}


@cache
def reader_templates():
    tree = _tree("utils/templates.py")
    base = next(
        n.value
        for n in tree.body
        if isinstance(n, ast.Assign) and n.targets[0].id == "BASE_TEMPLATES"
    )
    return {
        task: ast.literal_eval(_fields(node)["query"])["rag_agent"]
        for task, node in _fields(base).items()
    }


def reader_prompt(source, question):
    return reader_templates()[SOURCES[source][3]].format(question=question)


@cache
def _judge_templates():
    lm = _tree("llm_based_eval/longmem_qa_evaluate.py")
    summary = _tree("llm_based_eval/summarization_evaluate.py")
    # Line numbers refer to the checked-in hashes of these two exact upstream files.
    by_line = {
        n.lineno: ast.literal_eval(n.value)
        for n in ast.walk(lm)
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "template"
    }
    book = {
        n.targets[0].id: ast.literal_eval(n.value)
        for n in summary.body
        if isinstance(n, ast.Assign) and n.targets[0].id.endswith("_prompt_book")
    }
    check(set(by_line) == {23, 26, 29, 32, 37} and len(book) == 3, "judge template drift")
    return by_line, book


def judge_prompts(key, answer):
    lm, book = _judge_templates()
    if key["source"] == LME:
        branches = {
            "single-session-user": 23,
            "single-session-assistant": 23,
            "multi-session": 23,
            "temporal-reasoning": 26,
            "knowledge-update": 29,
            "single-session-preference": 32,
        }
        number = 37 if "_abs" in key["question_id"] else branches[key["question_type"]]
        # longmem_qa_evaluate.py passes the entire answer list to str.format.
        return {"correct": lm[number].format(key["question"], key["gold"], answer)}
    check(key["source"] == SUM, "unexpected judge task")
    summary = answer.strip()
    points = "\n".join(f"{i}. {item}" for i, item in enumerate(key["keypoints"], 1))
    return {
        "fluency": book["fluency_prompt_book"].format(text=summary),
        "recall": book["recall_prompt_book"].format(keypoints=points, summary=summary),
        "precision": book["precision_prompt_book"].format(
            expert_summary=key["gold"][0], summary=summary
        ),
    }


def time_key(text):
    matched = re.fullmatch(r"(\d{4}/\d{2}/\d{2}) \([A-Za-z]{3}\) (\d\d:\d\d)", text)
    check(matched, "bad S* date")
    return datetime.strptime(" ".join(matched.groups()), "%Y/%m/%d %H:%M").isoformat(
        timespec="minutes"
    )


def dated_turns(context):
    """Only role/content and the dates already printed in context, no haystack labels."""
    sequence = ast.literal_eval(context)
    check(isinstance(sequence, list) and sequence and len(sequence) % 2 == 0, "S* shape")
    last = ""
    for marker, session in zip(sequence[::2], sequence[1::2], strict=True):
        check(
            marker.startswith("Chat Time: ") and isinstance(session, list) and session, "S* header"
        )
        stamp = time_key(marker.removeprefix("Chat Time: "))
        check(stamp >= last, "unsorted S* context")
        last = stamp
        for turn in session:
            check(
                set(turn) == {"role", "content"}
                and turn["role"] in {"user", "assistant"}
                and turn["content"].strip(),
                "S* turn",
            )
            yield stamp, turn["role"], turn["content"]


@cache
def tokenizer():
    import tiktoken
    from nltk.tokenize.punkt import PunktSentenceTokenizer, load_punkt_params

    # The cache filename is tiktoken's URL key. Check bytes before invoking its loader.
    bpe = verified("tokenizers", "fb374d419588a4632f3f557e76b4b70aebbca790")
    old = os.environ.get("TIKTOKEN_CACHE_DIR")
    os.environ["TIKTOKEN_CACHE_DIR"] = str(bpe.parent)
    try:
        encoding = tiktoken.get_encoding("o200k_base")
    finally:
        if old is None:
            del os.environ["TIKTOKEN_CACHE_DIR"]
        else:
            os.environ["TIKTOKEN_CACHE_DIR"] = old
    for name in ("abbrev_types.txt", "collocations.tab", "ortho_context.tab", "sent_starters.txt"):
        verified("tokenizers", f"english/{name}")
    splitter = PunktSentenceTokenizer(load_punkt_params(bpe.parent / "english"))
    return splitter, encoding


def token_count(text):
    return len(tokenizer()[1].encode(text, allowed_special={"<|endoftext|>"}))


def chunks(context, limit=4096):
    """Reference sentence packing. Do not clip a sentence larger than the budget."""
    splitter, _ = tokenizer()
    sentences = []
    size = 0
    for text in splitter.tokenize(context):
        n = token_count(text)
        if sentences and n + size > limit:
            yield " ".join(sentences)
            sentences = []
            size = 0
        sentences.append(text)
        size += n
    if sentences:
        yield " ".join(sentences)
