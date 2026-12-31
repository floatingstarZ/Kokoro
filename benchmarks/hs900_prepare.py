"""Bind locked, public blind histories to native documents. No models, no gold in outputs."""
import itertools
import json
import math
import os
import re
from collections import defaultdict, Counter
from datetime import datetime

from hs900_common import B, D, CORE, HERE, PLAN, LOCK, TOTAL, digest, filehash, read, save, owner
from codex_amb import blob, SHA
from bad_cases import persona, HASHES, REV
from benchmarks.expansion.mab import replay as mab
from benchmarks.expansion.meme import adapter as meme


def content(turns):
    return json.dumps(turns, ensure_ascii=False)


def doc(text, date=None):
    assert isinstance(text, str) and text.strip()
    if date:
        datetime.fromisoformat(date)
    return {"content": text, "event_date": date}


class History:
    def __init__(self, suite, user):
        self.suite = suite
        self.user = user
        self.bank = "h9-" + digest([suite, user])[:24]
        self.docs = []
        self.snapshots = []

    def add(self, new, queries, through):
        assert queries
        for d in new:
            self.docs.append(dict(d, document_id=f"S{len(self.docs)+1:05d}"))
        assert self.docs
        if not new:
            assert self.snapshots[-1]["through"] == through
            self.snapshots[-1]["queries"].extend(queries)
            return
        self.snapshots.append(dict(n=len(self.docs), through=through, queries=queries, prefix=digest(self.docs)))

    def freeze(self):
        path = D / "inputs" / (self.bank + ".json")
        save(path, vars(self))
        qs = [q["id"] for s in self.snapshots for q in s["queries"]]
        for snap in self.snapshots:
            for q in snap["queries"]:
                date = q["meta"].get("query_timestamp")
                if date:
                    assert all(not d["event_date"] or d["event_date"] <= date for d in self.docs[:snap["n"]])
                assert set(q) <= {"id", "user", "query", "retrieval", "meta"}
                assert re.fullmatch(r"[\w.-]+", q["id"])
        return dict(bank=self.bank, suite=self.suite, n=len(self.docs),
                    calls_floor=sum(math.ceil(len(d["content"])/24000) for d in self.docs),
                    chars=sum(len(d["content"]) for d in self.docs),
                    snapshots=len(self.snapshots), ids=qs, sha=filehash(path))


def core(s, panel, boundaries):
    base = B / "mini700" / s
    blind, hist = read(base/"blind.json"), read(base/"history.json")
    assert list(blind) == panel["ids"] and len(blind) == 140
    assert digest({k: {a: b for a,b in x.items() if a!="trace"} for k,x in blind.items()}) == panel["blind"]
    refs = panel["refs"]
    docs, ref = blob(refs[1]["path"])
    assert ref == refs[1]
    store = defaultdict(list)
    for d in docs:
        if d["user_id"] in hist:
            store[d["user_id"]].append(d)
    query = defaultdict(list)
    for k,x in blind.items():
        user = x["user"]
        assert digest(hist[user]) == x["trace"]["history"]
        query[user].append(dict(id=k, **{a:x[a] for a in ("user","query","retrieval","meta")}))
    assert query.keys() == hist.keys() == store.keys()
    if s == "replay":
        original, index = persona()
    if s in ("life", "beam"):
        from matrix_long import histories
        formatted, _ = histories(s, docs)
    for user, qs in query.items():
        ds = store[user]
        h = History(s, user)
        turns = hist[user]
        if s == "replay":
            assert original[user] == [x[0] for x in turns]
            ends = set()
            n = 0
            for d in sorted(ds, key=lambda d:int(d["id"].rsplit("_",1)[1])):
                t = re.split(r"\n\n(?=\[(?:SYSTEM|USER|ASSISTANT)\] )", d["content"])
                assert original[user][n:n+len(t)] == t
                n += len(t)
                ends.add(n)
            assert n == len(turns)
            by = defaultdict(list)
            for q in qs:
                refq = index[q["id"]]
                end = int(refq["end_index_in_shared_context"])
                assert refq["shared_context_id"] == user and 0 < end < len(turns)
                by[end].append(q)
                boundaries[s][q["id"]] = [user,end,len(turns)]
            start = 0
            for end in sorted(by):
                batch = []
                for j in sorted({v for v in ends if start < v < end} | {end}):
                    batch.append(doc("\n\n".join(original[user][start:j])))
                    start = j
                h.add(batch,by[end],end)
        else:
            if s == "long":
                ds.sort(key=lambda x:datetime.fromisoformat(x["timestamp"]))
                assert [[t["content"],t["role"],d["timestamp"]] for d in ds for t in json.loads(d["content"])] == turns
            if s == "locomo":
                num = lambda d:int(d["id"].split("_")[-1])
                ds.sort(key=num)
                assert [num(d) for d in ds] == list(range(1,len(ds)+1))
                latest = ds[-1]["timestamp"]
                assert max(x[2] for x in turns) == latest == max(d["timestamp"] for d in ds)
                for q in qs:
                    old = q["meta"]["query_timestamp"]
                    assert old == ds[8]["timestamp"] < latest
                    q["meta"]["query_timestamp"] = latest
                    boundaries[s][q["id"]] = [user,old,latest,len(ds)]
                for d in ds:
                    d["content"] = content([{k:v for k,v in t.items() if k in ("speaker","dia_id","text","blip_caption")}
                                            for t in json.loads(d["content"])])
            if s in ("life","beam"):
                assert formatted[user] == [t[0] for t in turns]
            h.add([doc(d["content"],d.get("timestamp")) for d in ds], qs, len(turns))
        yield h.freeze()


def memes(lock):
    driver = meme.load_driver(B/"expansion/meme/mini900-v1/driver",expected=lock["driver"])
    stores, turns, pending, questions = [], [], [], []
    store = None
    for e in driver.events:
        op = e["op"]
        if op in ("write","reset") and questions:
            store.add(pending,questions,len(turns))
            pending, questions = [], []
        if op == "reset":
            turns, store = [], None
        elif op == "write":
            d = e["session"]
            dt = meme.timestamp(d["timestamp"])
            turns.extend([[v["content"],v["role"],dt] for v in d["conversation"]])
            pending.append(doc(content(d["conversation"]),dt))
        elif op == "finalize":
            uid = e["user"]
            assert driver.history[uid] == turns
            if store is None:
                store = History("meme",uid)
                stores.append(store)
        else:
            assert op == "query"
            q = driver.blind[e["id"]]
            assert q["user"] == uid
            questions.append(dict(id=e["id"], **{k:q[k] for k in ("query","retrieval","user","meta")}))
    store.add(pending,questions,len(turns))
    assert len(stores) == 12 and all(len(h.snapshots) == 2 for h in stores)
    assert [sum(len(h.snapshots[i]["queries"]) for h in stores) for i in (0,1)] == [60,84]
    for h in stores:
        yield h.freeze()


def mabs(lock):
    for is_reset, group in itertools.groupby(mab.replay(mab.panel_path("mini900-v1")/"blind",lock["driver"]),
                                             key=lambda e:e["op"]=="reset"):
        if is_reset:
            (e,) = group
            h = History("mab", e["user_id"])
            n, pending = 0,[]
            continue
        for mode, items in itertools.groupby(group,key=lambda e:e["op"]):
            if mode == "write":
                for date, run in itertools.groupby(items, key=lambda e:e["timestamp"]):
                    events = list(run)
                    n += len(events)
                    assert n == events[-1]["seq"]
                    if date:
                        pending.append(doc(content([dict(role=e["role"],content=e["content"]) for e in events]),date))
                    else:
                        pending.extend(doc(e["content"]) for e in events)
            else:
                assert mode == "query"
                qs = []
                for e in items:
                    assert e["through"] == n
                    qs.append(dict(id=e["id"],user=h.user,query=e["query"],retrieval=e["retrieval"],
                                   meta={"query_timestamp":e["timestamp"]} if e["timestamp"] else {}))
                h.add(pending,qs,n)
                pending = []
        assert not pending and n
        yield h.freeze()


def prepare():
    os.environ["GIT_NO_LAZY_FETCH"]="1"
    lock = read(LOCK)
    assert filehash(HERE/"mini700.lock.json") == lock["core"] and lock == read(D/"logs/mini900-check.log")
    panels = read(HERE/"mini700.lock.json")["panels"]
    boundaries = {"replay":{},"locomo":{}}
    rows = []
    for s in TOTAL:
        group = list(core(s,panels[s],boundaries) if s in CORE else
                     memes(lock[s]) if s=="meme" else mabs(lock[s]))
        ids = [q for r in group for q in r["ids"]]
        assert len(ids) == len(set(ids)) == TOTAL[s]
        if s in CORE:
            assert set(ids) == set(panels[s]["ids"])
        print(s, len(group),len(ids),{k:sum(r[k] for r in group) for k in ("n","snapshots","chars","calls_floor")},flush=True)
        rows.extend(group)
    assert len({r["bank"] for r in rows}) == len(rows)
    assert all(len(v)==140 for v in boundaries.values())
    save(D/"inputs/boundaries.json",boundaries)
    save(D/"inputs/manifest.json",dict(lock=filehash(LOCK),plan=filehash(PLAN),amb=SHA,persona=[REV,HASHES],
          projection=filehash(HERE/"hs900_prepare.py"),boundaries=digest(boundaries),banks=rows,total=TOTAL,
          summary=digest(rows)))


if __name__ == "__main__":
    with owner():
        prepare()
