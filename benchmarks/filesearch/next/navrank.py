"""Blind literal and neighborhood features. No evaluator, dataset adapters, or persistent state."""
from collections import Counter,defaultdict
from dataclasses import dataclass
from math import log,log1p
import re
from typing import Mapping

import eventdates
import rerank


RANK = ('lex_top','lex_body','hand_top','hand_body')
LINE = ('date','date_hit','terms','idf','rare','phrase','speaker','question','first_person',
        'author','assistant','requested_role','mentions_person','short','length','affirmative',
        'number','time','update','answer_like','author_lexical','date_lexical','person_lexical')
GRAPH = ('prev','next','prev_terms','next_terms','near','cohort','same_turn','both_turn',
         'other_voice','reply','pairs','local_terms','new_terms','neighbor_role','neighbor_time',
         'date_neighbor','local_weight','votes')
WIDTH = {'Ranks':len(RANK),'Single':len(RANK+LINE),'Context':len(RANK+LINE+GRAPH)}
FEATURES = RANK+LINE+GRAPH
OWNER = re.compile(r"\b(my|i|i'm|we|us|mine|our)\b",re.I)
REPLIES = re.compile(r"\byou (?:\w+ )?(?:suggest|recommen|give|gave|list|advise|help|compos|reply|replied|tell|told|wrote|write|show|suggest|call|say|said|creat)|\byour (?:reply|advice|answer|response)",re.I)
CHANGE = re.compile(r"\b(now|changed?|updates?|updated|reschedul\w*|cancel\w*|instead|finally|actually|has been|no longer|again)\b",re.I)
TIME = re.compile(r"\b(today|tomorrow|yesterday|since|last|ago|earlier|next|recently|\d\d?:\d\d)\b",re.I)
NUM = re.compile(r"\d")
ANSWER = re.compile(r"\b(yes|no|yeah|okay|sure|thank|thanks|ok|great|definitely)\b",re.I)


@dataclass(frozen=True)
class Pool:
    orders: dict
    vectors: dict


def unique(items):
    return list(dict.fromkeys(items))


def scoremap(ids,offset):
    return {k:offset/(offset+i) for i,k in enumerate(ids)}


def features(query: str, rows: Mapping, initial: list[int]) -> Pool:
    """Compute a fixed-size query-dependent pool without any question or history key."""
    if not rows:
        raise ValueError('archive is empty')
    lex = unique(i for i in initial if i in rows)[:240]
    links = rerank.rank(query,rows,lex,limit=240)
    dates,_ = eventdates.expand_dates(query,rows,limit=48)
    byturn = defaultdict(list)
    def turn(r):
        return r['f'],r['t']
    for i,r in rows.items():
        byturn[turn(r)].append(i)
    def adjacent(i,offsets):
        return [j for d in offsets if (j:=i+d) in rows and rows[i]['f']==rows[j]['f']]
    ordered = unique(j for i in links for j in [i,*adjacent(i,(-1,1))])
    anchors = unique([*lex[:140],*links[:140],*dates])
    expand = unique(j for i in anchors for j in [*byturn[turn(rows[i])],*adjacent(i,(-2,-1,1,2))])
    ids = unique([*lex,*links,*dates,*ordered,*expand])
    if not ids:
        ids = list(rows)[:240]
    orders = {method:unique([*ranking,*ids]) for method,ranking in
              [('BM25',lex),('Links',links),('Adjacent',ordered)]}
    q = list(rerank._terms(query))[:50]
    target = set(q)
    phrases = set(zip(q,q[1:]))
    qcount = max(len(target),1)
    tokens = {i:list(rerank._terms(rows[i]['body']))[:200] for i in ids}
    overlap = {i:set(words)&target for i,words in tokens.items()}
    df = Counter(w for z in overlap.values() for w in z)
    idf = {w:1+log((1+len(ids))/(1+df[w])) for w in sorted(target)}
    total = max(1.,sum(idf.values()))
    def value(words):
        return sum(idf[w] for w in sorted(words))/total
    lex_top,lex_mass = scoremap(lex,2),scoremap(lex,24)
    hand_top,hand_mass = scoremap(links,2),scoremap(links,24)
    calendar = scoremap(dates,7)
    reply = bool(REPLIES.search(query))
    words_in_query = set(re.findall(r'\w+',query.casefold()))
    voice = {i:bool(rows[i]['who'] and rows[i]['who'].casefold() in words_in_query) for i in ids}
    has_speaker = any(voice.values())
    focus = {}
    direct = {}
    for i in ids:
        r = rows[i]
        body = r['body']
        words = tokens[i]
        hits = overlap[i]
        u = r['role']=='user'
        a = r['role']=='assistant'
        first = bool(OWNER.search(body))
        phrase = bool(phrases.intersection(zip(words,words[1:])))
        rate = value(hits)
        priority = float((a and reply) or (u and not reply) or voice[i])
        strength = max(lex_top.get(i,0),hand_top.get(i,0),rate,calendar.get(i,0))
        focus[i] = strength
        direct[i] = [lex_top.get(i,0),lex_mass.get(i,0),hand_top.get(i,0),hand_mass.get(i,0),
                     calendar.get(i,0),i in calendar,len(hits)/qcount,rate,
                     max((idf[w] for w in hits),default=0)/total,phrase,voice[i],
                     '?' in body,first,u,a,priority,has_speaker and not voice[i],
                     len(words)<9,min(log1p(r['nt'])/6,1.5),bool(ANSWER.search(body)),
                     bool(NUM.search(body)),bool(TIME.search(body)),bool(CHANGE.search(body)),
                     '?' not in body and first,priority*strength,rate*(i in calendar),rate*first]
    def best(group):
        return max((focus.get(v,0.) for v in group),default=0.)
    vectors = {}
    for i in ids:
        r = rows[i]
        peers = [j for j in adjacent(i,(-2,-1,1,2)) if j in focus]
        before = [j for j in peers if j==i-1]
        after = [j for j in peers if j==i+1]
        other = [j for j in byturn[turn(r)] if i!=j and j in focus]
        vicinity = peers+other
        around = set().union(*(overlap[j] for j in vicinity))
        both = overlap[i]|around
        spread = best(vicinity)
        previous = best(before)
        voice_change = best(j for j in peers if rows[j]['who']!=r['who'])
        graph = [previous,best(after),max([value(overlap[j]) for j in before] or [0]),
                 max([value(overlap[j]) for j in after] or [0]),best(peers),
                 min(1,sum(focus[j] for j in peers)/2),best(other),focus[i]*best(other),
                 voice_change,previous*('?' not in r['body']),focus[i]*spread,
                 len(both)/qcount,value(both-overlap[i]),spread*direct[i][15],
                 best(j for j in peers if TIME.search(rows[j]['body'])),
                 max([calendar.get(j,0) for j in vicinity] or [0]),
                 value(both),sum(j in hand_mass for j in peers)/4]
        vectors[i] = tuple(map(float,direct[i]+graph))
        assert len(vectors[i])==WIDTH['Context']
    return Pool(orders,vectors)


def ranked(pool, weights):
    """Numerically stable tie breaks. No dependence on global state or caller IDs."""
    if len(weights) not in WIDTH.values():
        raise ValueError('unknown feature layout')
    def score(k):
        return sum(x*y for x,y in zip(pool.vectors[k],weights))
    return sorted(pool.vectors,key=lambda i:-score(i))
