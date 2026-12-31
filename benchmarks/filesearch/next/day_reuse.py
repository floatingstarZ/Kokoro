"""Local prototype: split neighborhoods.rank_days at its data dependency.

Only the date/term statistics are reusable. A query-bound cache lives on the
Q8 stack and is discarded at return. The three ordered merges are independent.
No files are written and no imported module or function is patched.
"""
from collections import defaultdict
from dataclasses import dataclass
from math import log
from types import FunctionType, SimpleNamespace

import bounded
import fastgate
import flex
import neighborhoods as nh
import onehop


@dataclass(frozen=True)
class DayStats:
    spans: tuple
    subset: frozenset
    raw: tuple
    coverage: tuple
    exact: tuple
    days: tuple


def compute(rows, query):
    # Same eligibility, local term caps and deterministic floating-point order
    # as v1. In particular, an empty date range must still scan the whole input.
    spans = nh.intervals(query)
    dates = {dt:nh.in_interval(dt,spans) for dt in {r["dt"] for r in rows.values()}}
    ids = [i for i,r in rows.items() if dates[r["dt"]]]
    dates_by_term, terms_by_day, overlap = defaultdict(set), defaultdict(set), {}
    target = set(nh.terms(query,55))
    for i in ids or rows:
        r = rows[i]
        hit = target.intersection(nh.terms(r["body"],140))
        if not hit:
            continue
        overlap[i] = hit
        for w in hit:
            dates_by_term[w].add(r["dt"])
        terms_by_day[r["dt"]].update(hit)
    n = max(1,len(terms_by_day))
    idf = {w:1+log((n+1)/(len(days)+1)) for w,days in dates_by_term.items()}

    def weight(words):
        return sum(idf[w] for w in sorted(words))

    byday = {d:weight(words) for d,words in terms_by_day.items()}
    raw = sorted(overlap, key=lambda i:(-weight(overlap[i])-.10*byday[rows[i]["dt"]],i))
    days = sorted(byday, key=lambda d:(-byday[d],d))[:12]
    coverage = nh.mix(*[[i for i in raw if rows[i]["dt"]==d][:6] for d in days]) if days else []
    exact = ids if any(x[2] for x in spans) else []
    return DayStats(tuple(spans),frozenset(ids),tuple(raw[:160]),tuple(coverage),tuple(exact),tuple(days))


def merge(stats, ranking, routes):
    within = [i for i in ranking if i in stats.subset]
    channels = nh.mix(*[[i for i in hits if i in stats.subset]
                        for _,_,hits in routes]) if routes else []
    order = nh.mix(within, channels, stats.raw, stats.coverage, ranking, stats.exact)
    return order, dict(spans=[list(t) for t in stats.spans], eligible=len(stats.subset),
                       ranked=list(stats.days), scoped=within[:70])


class RequestDays:
    """One slot per Q8 call. Reuse across re-opened, independently checked rows."""
    def __init__(self, audit=None):
        self.key = None
        self.stats = None
        self.audit = audit

    def combine(self, archive_key, rows, ranking, routes, query):
        key = (archive_key, len(rows), query)
        hit = self.key == key
        if not hit:
            self.stats = compute(rows,query)
            self.key = key
        result = merge(self.stats,ranking,routes)
        if self.audit is not None:
            self.audit(result,hit,len(self.stats.subset) or len(rows))
        return result


def clone(fn, **bindings):
    """An independent globals mapping for this diagnostic process only."""
    return FunctionType(fn.__code__, {**fn.__globals__,**bindings},
                        fn.__name__, fn.__defaults__, fn.__closure__)


def candidate(audit=None):
    def q8(request, mode, live):
        assert not live
        days = RequestDays(audit)

        def initial(row, mode, live, db, meta, rows, kind):
            # Both open operations are unchanged. Each verifies prefix and db
            # hash; table() orders the same snapshot by line on both reads.
            assert row["prefix"] == meta["prefix"] and len(rows)==meta["rows"]
            source = (row["bank"], row["view"], row["prefix"], meta["db"], meta["table"])

            def rank(current, ranking, routes, query):
                if current is not rows:
                    return nh.rank_days(current,ranking,routes,query)
                return days.combine(source,current,ranking,routes,query)

            expand = clone(nh.expand,rank_days=rank)
            select = clone(bounded.initial,rank_days=rank,expand=expand)
            return select(row,mode,live,db,meta,rows,kind)

        fixed = SimpleNamespace(select_view=clone(bounded.select_view,initial=initial))
        select = clone(onehop.select_view,initial=initial,bounded=fixed)
        return select(request,mode,live)

    assert flex.PATHS["Q8"] == (onehop,"active")
    paths = {**flex.PATHS, "Q8":(SimpleNamespace(select_view=q8),"active")}
    # Unchanged routing, W2 and GF2. The stock answer path sees the same trace.
    policy = SimpleNamespace(choose=flex.choose,PATHS=paths,answer=flex.answer)
    return clone(fastgate.prepare,flex=policy)
