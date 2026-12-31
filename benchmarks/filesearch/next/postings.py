"""Content-bound literal postings for temporal statistics. Offline experiment only."""
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from math import log
from pathlib import Path
import sqlite3
from struct import iter_unpack, pack
import sys

from ledger2 import digest,filehash
from retrieve import connect,table,STOP
import neighborhoods as nh
import day_reuse as reference


def token_signature():
    return digest([sys.version,sorted(STOP),filehash(Path(sys.modules[nh.terms.__module__].__file__)),140])


@dataclass(frozen=True)
class Index:
    path: Path
    sha: str
    source: tuple
    size: int
    count: int
    entries: int


def write(path, source, rows):
    if path.exists():
        raise FileExistsError(path.name)
    if not rows or len(source)!=5:
        raise ValueError("incomplete source")
    terms = defaultdict(bytearray)
    for k,r in rows.items():
        encoded = pack('<I',k)
        for word in nh.terms(r['body'],140):
            terms[word].extend(encoded)
    identity = digest([source,len(rows),token_signature()])
    with closing(sqlite3.connect(path)) as db:
        db.execute("create table info(identity text)")
        db.execute("insert into info values (?)",(identity,))
        db.execute("create table words(term text primary key, lines blob not null) without rowid")
        db.executemany("insert into words values(?,?)",sorted(terms.items()))
        db.commit()
    return Index(path,filehash(path),source,path.stat().st_size,len(terms),sum(map(len,terms.values()))//4)


def key(row, m):
    return (row['bank'],row['view'],row['prefix'],m['db'],m['table'])


def build(folder,row):
    db, meta = connect(row)
    with closing(db):
        source = key(row,meta)
        records = table(db)
        assert len(records)==meta['rows']
        return write(folder/(digest(source)+'.db'),source,records)


def items(index,source,record_count,words):
    if index.source!=source or filehash(index.path)!=index.sha:
        raise ValueError("different snapshot or damaged index")
    link = index.path.as_uri()+'?mode=ro&immutable=1'
    with closing(sqlite3.connect(link,uri=True)) as db:
        if db.execute('select identity from info').fetchall()!=[(digest([source,record_count,token_signature()]),)]:
            raise ValueError("changed tokenizer or row map")
        for word in words:
            hit = db.execute('select lines from words where term=?',(word,)).fetchone()
            if hit:
                for (pos,) in iter_unpack('<I',hit[0]):
                    yield word,pos


def statistics(index,source,rows,q):
    intervals = nh.intervals(q)
    allowed = {r['dt'] for r in rows.values()}
    valid = {dt for dt in allowed if nh.in_interval(dt,intervals)}
    selected = [k for k,r in rows.items() if r['dt'] in valid]
    days,terms,common = defaultdict(set),defaultdict(set),defaultdict(set)
    for term,k in items(index,source,len(rows),nh.terms(q,55)):
        dt = rows[k]['dt']
        if valid and dt not in valid:
            continue
        common[k].add(term)
        days[term].add(dt)
        terms[dt].add(term)
    n = max(1,len(terms))
    idf = {w:1+log((n+1)/(len(ds)+1)) for w,ds in days.items()}
    def weight(present):
        return sum(idf[t] for t in sorted(present))
    support = {dt:weight(words) for dt,words in terms.items()}
    ids = sorted(common,key=lambda i:(-weight(common[i])-.1*support[rows[i]['dt']],i))
    groups = sorted(support,key=lambda dt:(-support[dt],dt))[:12]
    per_day = defaultdict(list)
    for i in ids:
        dt = rows[i]['dt']
        if len(per_day[dt])<6:
            per_day[dt].append(i)
    coverage = nh.mix(*(per_day[dt] for dt in groups)) if groups else []
    exact = selected if any(s[2] for s in intervals) else []
    return reference.DayStats(tuple(intervals),frozenset(selected),tuple(ids[:160]),
                              tuple(coverage),tuple(exact),tuple(groups))


def prepare(index, audit=None):
    class Local:
        def __init__(self,unused=None):
            self.bound = None

        def combine(self,source,rows,ranking,routes,query):
            current = (source,len(rows),query)
            fresh = current!=self.bound
            if fresh:
                self.stats = statistics(index,source,rows,query)
                self.bound = current
            result = reference.merge(self.stats,ranking,routes)
            if audit:
                baseline = nh.rank_days(rows,ranking,routes,query)
                if result!=baseline:
                    raise ValueError('different ranking')
                audit(result,fresh)
            return result
    return reference.clone(reference.candidate,RequestDays=Local)()
