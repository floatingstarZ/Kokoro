"""One statement per line. No dataset, question ID, score file or external I/O."""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import dataclass

import tiktoken

ARMS = ('lexical', 'latest', 'rare', 'bridge')
COUNT, LIMIT = 12, 512
WIDTH, MAX_SEEDS, CANDIDATES = 4, 4, 64
# Verb / preposition boundaries for short English declarative statements.
# The prefix is a version key. Statements without a boundary get no rewrite.
SPLIT = re.compile(
    r"\s+(?:(?:(?:is|was|are|were|has been|have been)\s+)?"
    r"(?:(?:\w+\s+){0,2}(?:in|with|by|for|to|as|at)\s+)?"
    r"(?:a|an|the)\s+\w+\s+of|"
    r"(?:is|are|was|were|has been|have been)\s+\w+\s+(?:in|by|for|to|as|at|with)|"
    r"(?:is|are|was|were|has been|have been))\s+"
)
WORD = re.compile(r"[^\W_]+")
STOP = frozenset("""a an the i me you he she it his her our their they them to of for as or and
with do does did was were been are is am what when how who whom whose where which why in that those
by this on can at from have has had will be we my s""".split())


def words(t):
    return WORD.findall(unicodedata.normalize('NFKC', t).casefold())


def parse(line):
    m = SPLIT.search(line)
    if not m:
        return tuple(words(line)), ''
    return tuple(words(line[:m.end()])), line[m.end():].removesuffix('.').strip()


def unique(seq):
    return list(dict.fromkeys(seq))


def question_terms(question):
    # Give text quoted by the user a phrase bonus in the same FTS query.
    # A single quoted identifier also receives one extra vote. Avoid bare
    # possessive apostrophes. The same initial ranking is used by all arms.
    literals = re.findall(r'(?<!\w)["“‘«「\']([^"”’»」\'\n]{1,90})["”’»」\'](?!\w)', question)
    anchors = unique(' '.join(words(t)) for t in literals if words(t))[:5]
    return anchors + unique(w for w in words(question) if w not in STOP)[:60]


def quoted(terms):
    return ' OR '.join('"' + phrase + '"' for phrase in terms)


@dataclass(frozen=True)
class Fact:
    text: str
    key: tuple[str, ...]
    entity: str


class Book:
    def __init__(self, raw):
        self.enc = tiktoken.get_encoding('cl100k_base')
        self.db = sqlite3.connect(':memory:')
        self.db.execute("CREATE VIRTUAL TABLE idx USING fts5(body, tokenize='porter unicode61')")
        self.facts, self.last, self.df = [], {}, Counter()
        _, *lines = raw.splitlines()
        for i, line in enumerate(lines):
            k, sep, text = line.partition('. ')
            if not sep or str(i) != k or not text:
                raise ValueError('require zero-based ordered statements')
            key, entity = parse(text)
            self.facts.append(Fact(line, key, entity))
            self.df.update(set(words(text)))
            self.last[key] = i
            self.db.execute('INSERT INTO idx(rowid, body) VALUES (?,?)', (i + 1, text))
        self.db.commit()

    def close(self):
        self.db.close()

    def match(self, phrases, versioned, trace):
        expr = quoted(phrases)
        # SQLite reserves syntax inside MATCH. Only tokens built with WORD
        # reach it, quoted as literals. The item's serial number is not indexed.
        raw = list(self.db.execute(
            'SELECT rowid-1,rank FROM idx WHERE idx MATCH ? ORDER BY rank,rowid DESC LIMIT ?',
            (expr, CANDIDATES)
        )) if expr else []
        ids = [i for i, _ in raw]
        if versioned:
            ids = unique(self.last[self.facts[i].key] for i in ids)
        trace.append(dict(match=expr, hits=[[i, score] for i, score in raw], ranked=ids))
        return ids

    def expand(self, arm, seeds, seen):
        terms = []
        for i in seeds:
            fact = self.facts[i]
            if arm == 'bridge':
                key = ' '.join(words(fact.entity))
                if key and key not in seen:
                    terms.append(key)
            else:
                # Pseudo-relevance feedback. One novel high-IDF token per
                # result, preferring terms that can occur in a second fact.
                tokens = [s for s in unique(words(fact.text.partition('. ')[2]))
                          if s not in STOP and s not in seen and s not in terms]
                if tokens:
                    terms.append(min(tokens, key=lambda s: (self.df[s] == 1, self.df[s])))
        return unique(terms)[:MAX_SEEDS]

    def search(self, question, arm):
        if arm not in ARMS:
            raise ValueError('unknown arm')
        q = question_terms(question)
        trace = []
        initial = self.match(q, arm != 'lexical', trace)
        seen = set(q)
        groups = [initial]
        if arm in ('rare', 'bridge'):
            for _ in range(2):
                terms = self.expand(arm, groups[-1][:WIDTH], seen)
                if not terms:
                    break
                seen.update(terms)
                candidates = self.match(terms, True, trace)
                used = {i for g in groups for i in g[:WIDTH]}
                # Prefer the new token / phrase on the subject side. Both
                # controls use this same order and the same book of versions.
                def order(i):
                    left = ' ' + ' '.join(self.facts[i].key) + ' '
                    return not any(' ' + t + ' ' in left for t in terms)
                groups.append(sorted([i for i in candidates if i not in used], key=order))
        pool = unique([i for g in groups for i in g[:WIDTH]] +
                      [i for g in groups for i in g[WIDTH:]])
        output, text, tokens = [], '', 0
        for i in pool:
            candidate = (text + '\n' if text else '') + self.facts[i].text
            n = len(self.enc.encode_ordinary(candidate))
            if n <= LIMIT:
                output.append(i)
                text, tokens = candidate, n
            if len(output) == COUNT:
                break
        return dict(output=output, trace=trace, groups=groups, tokens=tokens, text=text,
                    searches=sum(bool(t['match']) for t in trace))
