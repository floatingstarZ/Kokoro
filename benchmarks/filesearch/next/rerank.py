"""Local passage ranking over one caller-supplied, visible archive prefix.

The inputs are borrowed, never changed. No I/O, index, cache or model. The
ordered addresses are candidates, not a decision to disclose or use a fact.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from math import log
import re
import sqlite3


_STOP = frozenset("""
a an am are as at be been being but by can could did do does doing for from had has
have how i if in into is it its me my of on or our should that the their them there
these they this to was we were what when where which who why will with would you
your and about s t ll m d re ve some any also like just really tell give mentioned
information answer question now based he she him her his hers someone something
during regarding after before while many much please name
""".split())
_THREAD = re.compile(r"(.+\d)[#_./-](\d{1,4})\Z")
_HAN = re.compile(r"[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+")
_REPLY = re.compile(
    r"\b(?:you|assistant)\s+(?:(?:previously|ever|first|initially|originally)\s+)?"
    r"(?:recommend|suggest|tell|say|said|advise|mention|explain|write|wrote|provide|give|gave|list|creat|generat|compos)\w*"
    r"|\byour\s+(?:earlier|last|advice|suggestion|recommendation|response|reply)\b", re.I)
_REQUEST = re.compile(r"\b(?:can|could|would|will)\s+you\s+(?:recommend|suggest|give|explain|tell|provide|write)\w*", re.I)
_MONTH = {w: i for i, w in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
_MONTH.update({w[:3]: i for w, i in _MONTH.items()})
_DATE = re.compile(
    r"\b(?:(\d{1,2})(?:st|nd|rd|th)?\s+)?(" + "|".join(_MONTH) +
    r")\b(?:\s+(\d{1,2})(?:st|nd|rd|th)?\b)?(?:,?\s+((?:19|20)\d\d))?\b", re.I)
_ISO = re.compile(r"\b((?:19|20)\d{2})[-/年](\d{1,2})(?:[-/月](\d{1,2}))?")
_PROPER = re.compile(r"\b[A-Z][a-zA-Z0-9-]{2,}(?:[ \t]+[A-Z][a-zA-Z0-9-]{1,}){0,2}\b")


def _dates(text):
    dates = set()
    for a, month, b, year in _DATE.findall(text):
        if month == "may" and not (a or b or year):
            continue
        d = int(a or b or 0)
        if d <= 31:
            dates.add((int(year or 0), _MONTH[month.lower()], d))
    for y, m, d in _ISO.findall(text):
        if 1 <= int(m) <= 12 and int(d or 0) <= 31:
            dates.add((int(y), int(m), int(d or 0)))
    return dates


def _in_range(date, spans):
    if not spans or not date:
        return False
    v = _ISO.match(date)
    if not v:
        return False
    y, m, d = (int(a or 0) for a in v.groups())
    return any((not year or y == year) and m == month and (not day or d == day)
               for year, month, day in spans)


def _stem(w):
    """Conservative English number/tense variants, only for ranking."""
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    if len(w) > 5 and w.endswith(("ed", "ing")):
        w = w[:-2] if w.endswith("ed") else w[:-3]
        if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "ls":
            w = w[:-1]
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def _terms(text):
    for w in _HAN.findall(text.casefold()):
        if w in _STOP:
            continue
        if "\u3400" <= w[0] <= "\u9fff" and len(w) > 1:
            for j in range(len(w) - 1):
                yield w[j:j + 2]
        else:
            yield _stem(w)


def _thread(r):
    # Recognize a numbered sub-record, but never merge dates or all lines
    # of a file. Only a short sequence sharing the same parent is promoted.
    ref = r["ref"] or ""
    match = _THREAD.fullmatch(ref)
    if match and not _ISO.fullmatch(ref):
        return (r["f"], r["dt"], match[1])
    return None


def _lexical(lower, terms, scope):
    """Count distinct term and ordered pair hits within a query-local pool."""
    hits, counts, phrase = {}, Counter(), {}
    pairs = set(zip(terms, terms[1:]))
    needles = set(terms)
    fragments = [w[:-1] if w.endswith("y") and len(w) >= 4 else w for w in terms]
    stems = {}
    for k in scope:
        folded = lower[k]
        if not any(w in folded for w in fragments):
            continue
        if folded.isascii():
            seq = []
            for token in re.findall(r"[a-z0-9]+", folded):
                if token not in stems:
                    stems[token] = None if token in _STOP else _stem(token)
                if stems[token]:
                    seq.append(stems[token])
        else:
            seq = list(_terms(folded))
        found = needles.intersection(seq)
        if found:
            hits[k] = found
            counts.update(found)
            phrase[k] = len(pairs.intersection(zip(seq, seq[1:]))) if pairs else 0
    idf = {w: 1 + log((len(scope) + 1) / (counts[w] + 1)) for w in terms}
    return hits, idf, phrase


def _bridges(top, bodies, lower, speakers, query):
    """One hop via rare names from the strongest quotes. Ignore singleton hits."""
    entities = {}
    for k in top:
        for m in _PROPER.finditer(bodies[k][:900]):
            name = m[0].casefold()
            if (name in query or name in speakers or name in _STOP or
                    (not m.start() and " " not in name) or len(name) < 4):
                continue
            entities.setdefault(name, k)
            if len(entities) >= 8:
                break
        if len(entities) >= 8:
            break
    if not entities:
        return {}
    via = {}
    ceiling = min(18, max(3, len(lower) // 80))
    for name, parent in entities.items():
        ids = []
        pat = re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)")
        for k, text in lower.items():
            if name in text and pat.search(text):
                ids.append(k)
                if len(ids) > ceiling:
                    break
        if 2 <= len(ids) <= ceiling:
            for k in ids:
                if k != parent:
                    via.setdefault(k, parent)
    return via


def _expand(rows, bodies, top, score, evidence, reply, speakers):
    """Score split turns, short numbered threads and adjacent responses."""
    turns = defaultdict(list)
    threads = defaultdict(list)
    files_of_interest = {rows[k]["f"] for k in top}
    for j, r in rows.items():
        if r["f"] not in files_of_interest:
            continue
        turns[r["f"], r["dt"], r["t"]].append(j)
        if group := _thread(r):
            threads[group].append(j)
    for k in top:
        a = rows[k]
        for j in turns[a["f"], a["dt"], a["t"]]:
            if j != k:
                evidence[j] = max(evidence.get(j, 0), .83 * score[k])
        group = _thread(a)
        if group and 1 < len(threads[group]) <= 16:
            for j in threads[group]:
                if j != k:
                    evidence[j] = max(evidence.get(j, 0), .75 * score[k] + .18 * score.get(j, 0))
        for delta in (1, -1, 2, -2):
            j = k + delta
            if j not in rows:
                continue
            b = rows[j]
            if (a["f"], a["dt"]) != (b["f"], b["dt"]):
                continue
            if group and _thread(b) not in (group, None):
                continue
            factor = .24 if abs(delta) == 2 else .40
            if a["t"] == b["t"]:
                factor = .74
            elif b["role"] == "user" and not reply:
                factor += .19
            elif b["role"] == "assistant" and not reply:
                factor *= .32
            elif b["role"] == "speaker" and (b["who"] or "").casefold() in speakers:
                factor += .15
            if delta == 1 and "?" in bodies[k][-100:]:
                factor += .26
            if reply and b["role"] == "assistant" and a["role"] == "user" and delta == 1:
                factor = .94
            evidence[j] = max(evidence.get(j, 0), factor * score[k] + .38 * score.get(j, 0))


def _diversify(bodies, evidence, prior):
    """Demote only exact wording repeats. Distinct updates keep their score."""
    repeated = Counter()
    weighted = {}
    for k in sorted(evidence, key=lambda i: (-evidence[i], -prior.get(i, 0), i)):
        sig = " ".join(bodies[k].casefold().split())
        weighted[k] = evidence[k] / (1 + 2 * repeated[sig])
        repeated[sig] += 1
    return sorted(weighted, key=lambda i: (-weighted[i], -prior.get(i, 0), i))


def rank(query: str, rows: dict[int, sqlite3.Row], initial: list[int],
         limit: int = 128) -> list[int]:
    """Reorder and expand first-pass line IDs, returning at most limit.

    Only the supplied row keys may appear. Empty queries and queries without
    content terms or dates preserve valid unique seeds. Use a new row
    mapping for each as-of snapshot. No rankings persist between calls.
    """
    if limit <= 0 or not rows:
        return []
    seed = list(dict.fromkeys(k for k in initial if k in rows))
    target = min(limit, len(rows))
    q = query.casefold()
    if not q.strip():
        return seed[:target]
    names = {r["who"].casefold() for r in rows.values()
             if r["role"] == "speaker" and r["who"]}
    speakers = {s for s in names if re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", q)}
    spans = _dates(q)
    omit = {w for s in speakers for w in _terms(s)}
    if spans:
        omit.update(_stem(w) for w in _MONTH)
        omit.update(s for span in spans for n in span if n for s in (str(n), f"{n:02d}"))
    terms = list(dict.fromkeys(w for w in _terms(q) if w not in omit))[:36]
    if not terms and not spans:
        return seed[:target]
    reply = bool(_REPLY.search(q) and not _REQUEST.search(q))
    owners = bool(re.search(r"\b(?:my|me|i|our|we)\b", q))
    prior = {k: 1 / (1 + j / 10) for j, k in enumerate(seed)}
    bodies = {k: r["body"] or "" for k, r in rows.items()}
    dates = {r["dt"] for r in rows.values()} if spans else set()
    valid = {d for d in dates if _in_range(d, spans)}
    if valid and not terms:
        dated = [i for i, r in rows.items() if r["dt"] in valid]
        dated.sort(key=lambda i: (-prior.get(i, 0), i))
        return list(dict.fromkeys([*dated, *seed]))[:target]
    # For an explicit date in a large archive, retain the unfiltered first
    # pass as a fallback for retrospective reports and look up unseeded
    # mentions inside the requested interval.
    lower = {i: body.casefold() for i, body in bodies.items()
             if not valid or len(rows) <= 2000 or i in prior or rows[i]["dt"] in valid}
    # With a broad undated search over a large archive, trust the FTS
    # pool for direct matches. Also score nearby context. Rare entity lookup
    # can still reach the rest of the archive in a single step.
    scope = lower.keys()
    if len(lower) > 2000 and seed and not valid:
        scope = {k + off for k in seed for off in (-1, 0, 1) if k + off in lower}
    hits, idf, phrase = _lexical(lower, terms, scope)
    if not hits and not seed and not valid:
        return []
    score = {}
    prior_weight = min(3.5, .28 * len(rows))
    for k in dict.fromkeys([*seed, *hits]):
        r = rows[k]
        matched = hits.get(k, ())
        weight = sum(idf[w] for w in sorted(matched))
        boost = 1 + min(.70, .30 * phrase.get(k, 0))
        weight *= boost / (1 + .12 * log(1 + len(bodies[k]) / 220))
        value = weight + prior_weight * prior.get(k, 0)
        if r["role"] == "user" and not reply:
            value *= 1.8 if owners else 1.35
        if r["role"] == "assistant":
            value *= 1.65 if reply else (.68 if owners else .90)
        if speakers and r["role"] == "speaker" and (r["who"] or "").casefold() in speakers:
            value *= 1.25
        if valid:
            value *= 2.10 if r["dt"] in valid else .6
        score[k] = value

    def order(i):
        return (-score[i], -prior.get(i, 0), i)

    top = sorted(score, key=order)[:64]
    # A direct phrase, a nearby reply and another mention of a name carry
    # different evidence. Expand one step from direct hits only.
    via = _bridges(top[:4], bodies, lower, names, q) if top and hits else {}
    evidence = dict(score)
    for k, parent in via.items():
        value = .37 * score[parent]
        if valid and rows[k]["dt"] not in valid:
            value *= .42
        evidence[k] = max(value, evidence.get(k, 0) + .24 * value)
    _expand(rows, bodies, top, score, evidence, reply, speakers)
    if valid:
        for k, r in rows.items():
            if r["dt"] in valid:
                evidence.setdefault(k, .05)
    return _diversify(bodies, evidence, prior)[:target]
