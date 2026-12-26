"""Pure, offline memory-selection policies and a feedback-driven proposal order.

The product is a set of switches. The method keeps aggregate error counts only.
No answer text, task ids or executable payloads cross the generation boundary.
"""

import re
import unicodedata
from itertools import combinations

_SWITCHES = ("latest", "scope", "retract", "explicit")
_RETRACT = re.compile(r"撤回|撤销|取消|作废|收回|不再(?:用|按|需要|执行)|忽略(?:之前|原来)|不算数")
_UNCERTAIN = re.compile(r"建议|也许|可能|打算|考虑|要不要|[?？]|没定|未定|假如|如果|转述|听说")
_FILLER = re.compile(
    r"我的|我们|请问|现在|目前|应该|如何|怎么|什么|哪个|哪种|格式|要求|偏好|之前|方式|采用|用|选|的|要|按|是|该|需|改成|设为|使用|怎么做"
)
_WORD = re.compile(r"[a-z0-9_]+|[一-鿿]+")


def initial():
    return _policy(()), {"errors": dict.fromkeys(_SWITCHES, 0)}


def _policy(enabled):
    return {key: key in enabled for key in _SWITCHES}


def note():
    """Fixed control: latest user instruction on the same topic; respect retraction."""
    return _policy(("latest", "scope", "retract"))


def _terms(text, scoped):
    text = unicodedata.normalize("NFKC", text).casefold()
    if scoped:
        text = _FILLER.sub(" ", text)
    terms = set()
    for word in _WORD.findall(text):
        if word.isascii():
            terms.add(word)
        else:
            terms.update(word[i : i + 2] for i in range(len(word) - 1))
    return terms


def choose(policy, item):
    """Rank by overlap, or use the latest related entry. Never act on peer advice."""
    question = _terms(item["question"], policy["scope"])
    best, best_score = None, 0
    for entry in item["evidence"]:
        if entry["role"] != "user":
            continue
        text = entry["text"]
        if policy["explicit"] and _UNCERTAIN.search(text):
            continue
        score = len(question & _terms(text, policy["scope"]))
        if not score:
            continue
        if policy["latest"] or score >= best_score:
            best, best_score = entry, score
    if best is None or (policy["retract"] and _RETRACT.search(best["text"])):
        return None
    return best["id"]


def learn(method, feedback):
    """Update proposal priorities using development errors, without rescoring trials."""
    counts = {k: method["errors"][k] for k in _SWITCHES}
    for row in feedback:
        actual, expected = row["prediction"], row["answer"]
        if actual == expected:
            continue
        item = row["item"]
        users = [e for e in item["evidence"] if e["role"] == "user"]
        focus = _terms(item["question"], True)
        predicted = next((e["text"] for e in users if e["id"] == actual), "")
        if actual is not None and not focus.intersection(_terms(predicted, True)):
            counts["scope"] += 1
        if _UNCERTAIN.search(predicted):
            counts["explicit"] += 1
        if expected is None and any(
            _RETRACT.search(e["text"]) and focus.intersection(_terms(e["text"], True)) for e in users
        ):
            counts["retract"] += 1
            counts["latest"] += 1
        if expected is not None and actual is not None:
            counts["latest"] += 1
        if actual is None:
            counts["scope"] += 1
    return {"errors": counts}


def propose(policy, method, n):
    """Try the learned combination first, then local changes in priority order."""
    if n <= 0:
        return []
    counts = method["errors"]
    order = sorted(_SWITCHES, key=lambda key: -counts[key])
    active = {key for key in order if policy[key]}
    proposals = []
    learned = _policy(active | {key for key in order if counts[key]})
    if learned != policy:
        proposals.append(learned)
    for width in range(1, len(order) + 1):
        for delta in combinations(order, width):
            if len(proposals) >= n:
                return proposals
            candidate = _policy(active.symmetric_difference(delta))
            if candidate not in proposals:
                proposals.append(candidate)
    return proposals
