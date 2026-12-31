"""Export a deterministic AMB PersonaMem 32K panel for blind context replay."""

import hashlib
import json
import re

from codex_amb import LAB, check, index, persona_data

OUT = LAB / "codex-lab/replay"
SALT = "amb20-v1/"


def stable_order(qid):
    return hashlib.sha256((SALT + qid).encode()).hexdigest()


def normalize(s):
    return " ".join(s.casefold().split())


def build():
    questions, docs, output, _ = persona_data()
    records = index(output["results"], "query_id")
    users = set()
    panel, key = {}, {}
    for qid in sorted(questions, key=stable_order):
        q = questions[qid]
        if q["user_id"] in users:
            continue
        users.add(q["user_id"])
        sessions = sorted(q["gold_ids"], key=lambda s: int(s.rsplit("_", 1)[-1]))
        history = []
        for i, doc_id in enumerate(sessions):
            check(doc_id == f"{q['user_id']}_{i}", "session order")
            turns = re.split(
                r"\n\n(?=\[(?:SYSTEM|USER|ASSISTANT)\] )", docs[doc_id]["content"]
            )
            check(
                turns[0].startswith("[SYSTEM] ")
                and all(re.match(r"^\[(SYSTEM|USER|ASSISTANT)\] ", t) for t in turns),
                "speaker boundary",
            )
            history.extend(turns)
        question = q["query"]
        query = q["meta"]["retrieval_query"]
        choices = question[len(query) + 2 :]
        check(re.findall(r"(?m)^\(([abcd])\)", choices) == list("abcd"), "four options")
        options = re.split(r"(?m)^\([abcd]\)\s*", choices)[1:]
        check(len(options) == 4 and all(map(normalize, options)), "empty choices")
        letter = q["gold_answers"][-1].upper()
        check(letter in list("ABCD"), "invalid answer")
        option = options["ABCD".index(letter)].strip()
        check(
            normalize(q["gold_answers"][0]) == normalize(f"({letter}) {option}"),
            "letter mismatch",
        )
        context = records[qid]["context"]
        corpus = normalize(context + "\n" + "\n".join(history))
        check(
            all(normalize(o) not in corpus for o in options),
            "verbatim option in record",
        )
        panel[qid] = {
            "question": question,
            "context": context,
            "history": history,
            "query": query,
        }
        key[qid] = letter
        if len(users) == 20:
            break
    check(len(panel) == len(key) == 20, "insufficient distinct users")
    return panel, key


def main():
    panel, key = build()
    OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, payload in [("key", key), ("blind", panel)]:
        path = OUT / (name + ".json")
        body = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()
        if path.exists():
            check(path.read_bytes() == body, "existing output differs")
        else:
            with path.open("xb") as f:
                path.chmod(0o600)
                f.write(body)
        print(name, len(payload), hashlib.sha256(body).hexdigest())


if __name__ == "__main__":
    main()
