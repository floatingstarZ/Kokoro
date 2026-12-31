"""Run all native banks in one locked engine, recording the visible prefix before each query."""
import argparse
import asyncio
from collections import Counter, deque
from contextlib import contextmanager
from datetime import datetime, timezone
import gzip
from importlib import metadata
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hindsight_case as case
from hs900_common import (D, B, HERE, ROOT, PLAN, LOCK, TOTAL, stamp, filehash, save, read, encode,
                          digest, load_inputs, owner, log)
from hs900_capture import Wire, CAP, SLOTS, SCOPE, error, safe

DATA = D / "data"


def setup(cap, manifest, run):
    cli = subprocess.check_output(["codex","--version"],text=True).strip()
    assert cli == "codex-cli 0.180.0"
    version = metadata.version("hindsight-api-slim")
    assert version == "1.4.1"
    git = subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    hs = Path(metadata.distribution("hindsight-api-slim").locate_file("hindsight_api"))
    tools = ["hindsight_case.py","hindsight_case_bank.py","hindsight_case_qa.py","mini700_data.py",
             "mini700_run.py","mini700_capture.py","mini700_transport.py","alignment_amb.py",
             "expansion/meme/adapter.py","expansion/meme/scoring.py","expansion/mab/scoring.py",
             "expansion/mab/replay.py","expansion/mab/protocol.py","mini700.lock.json"]
    assert manifest["projection"] == filehash(HERE/"hs900_prepare.py")
    source = [PLAN,LOCK,*(HERE/k for k in tools),*HERE.glob("hs900_*.py"),
              *(ROOT/"scripts/hindsight"/k for k in ("runtime.py","m3.py")),
              *(D/"ops/pin").rglob("*.py"),*(B/"alignment/src/memory_bench").rglob("*.py")]
    hashes = {str(p.relative_to(ROOT)):filehash(p) for p in source}
    engine = {str(p.relative_to(hs)):filehash(p) for p in hs.rglob("*.py")}
    assets = {str(p.relative_to(case.HOME)):filehash(p) for item in ("bge-m3","reranker")
              for p in (case.HOME/item).iterdir() if p.suffix in (".onnx",".json")}
    case.LAB = D
    case.save = lambda name,data: save(D/"ops"/("reference-"+name), data)
    case.configure()
    reference = read(D/"ops/reference-config.json")
    assert reference == read(B/"hs-case/config.json")
    os.environ.update(HINDSIGHT_API_LLM_MAX_CONCURRENT=str(cap), OMP_NUM_THREADS=str(SLOTS),
                      OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",NUMEXPR_NUM_THREADS="1",TZ="UTC")
    time.tzset()
    config = dict(reference,LLM_MAX_CONCURRENT=cap)
    pg = subprocess.check_output([case.HOME/"pg/bin/postgres","--version"],text=True).strip()
    spec = dict(hindsight=version,assets=assets,engine=digest(engine),postgres=pg,reader=cli,
                recall=dict(budget="MID",max_tokens=4096,enable_trace=True,prefer_observations=None,
                            include_chunks=False,include_source_facts=False,observations_at_recall=0),
                config=reference,onnx_threads=SLOTS,onnx_exclusive=True,inputs=manifest["summary"],
                profile="b91a4514bbb0670a7db93305ed19a6cedb060b01464355e41ba81c20fde4cf48",
                reader_commit="57bbd57f61acaeb336baa2340c31dc1344676dc7",
                reader_model="gpt-6-luna high",judge_model="gpt-6.1-sol high",
                packages={d.metadata["Name"]:d.version for d in metadata.distributions()})
    save(D/"ops/protocol.json",spec)
    save(D/"ops/engine-sources.json",engine)
    save(run/"start.json",dict(pid=os.getpid(),at=stamp(),python=sys.version,git=git,
                               hashes=hashes,protocol=digest(spec),effective=config))
    for src in HERE.glob("hs900_*.py"):
        shutil.copyfile(src,run/src.name)
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("hindsight_api").setLevel(logging.WARNING)


@contextmanager
def postgres():
    import psycopg2
    if not DATA.exists():
        case.pg("initdb","-D",DATA,"--encoding=UTF8","--locale=C","-U","kokoro",
                "--auth-local=trust","--auth-host=reject")
    ctl = ["-D",DATA,"-w"]
    if (DATA/"postmaster.pid").exists():
        raise RuntimeError("Independent PG may already be running. Check postmaster.pid before restart.")
    case.pg("pg_ctl",*ctl,"-l",D/"pg.log","-o",
            f"-h '' -k '{D}' -c unix_socket_permissions=0700 -c shared_buffers=512MB -c timezone=UTC","start")
    try:
        conn = psycopg2.connect(host=str(D),dbname="postgres",user="kokoro")
        conn.set_session(autocommit=True,readonly=True)
        try:
            with conn.cursor() as c:
                c.execute("show data_directory")
                assert Path(c.fetchone()[0]).resolve()==DATA.resolve()
                yield c
        finally:
            conn.close()
    finally:
        case.pg("pg_ctl",*ctl,"-m","fast","stop")


def rows(c,bank,sql):
    c.execute(sql,(bank,))
    return c.fetchall()


def doccheck(c,bank,docs):
    stored = dict(rows(c,bank,"select id,original_text from documents where bank_id=%s"))
    expected = {x["document_id"]:x["content"] for x in docs}
    if stored!=expected:
        raise ValueError(f"DB prefix mismatch {len(stored)}/{len(expected)} "
                         f"extra={len(stored.keys()-expected.keys())} changed="
                         f"{sum(stored[x]!=expected[x] for x in stored.keys() & expected.keys())}")
    return digest(stored)


def state(c,bank):
    units = rows(c,bank,"select id::text,document_id,chunk_id,text,fact_type,mentioned_at,"
                 "occurred_start,occurred_end,vector_dims(embedding) from memory_units where bank_id=%s order by id")
    assert all(r[4] in ("world","experience") and r[-1]==1024 for r in units)
    entities = rows(c,bank,"select id::text,canonical_name from entities where bank_id=%s order by id")
    members = rows(c,bank,"select unit_id::text,entity_id::text from unit_entities u join entities e "
                   "on e.id=u.entity_id where e.bank_id=%s order by 1,2")
    links = rows(c,bank,"select from_unit_id::text,to_unit_id::text,link_type,weight "
                 "from memory_links where bank_id=%s order by 1,2,3")
    chunks = rows(c,bank,"select document_id,chunk_id,length(chunk_text) from chunks where bank_id=%s order by 1,2")
    return dict(units=units,entities=entities,members=members,edges=links,chunks=chunks)


def freeze_state(c,bank,folder,docs):
    doc_hash = doccheck(c,bank,docs)
    db = state(c,bank)
    summary = dict(observations=0,documents=len(docs),doc_hash=doc_hash,objects={k:len(v) for k,v in db.items()},
                   facts=dict(Counter(r[4] for r in db["units"])),state=digest(db))
    file = folder/"tables.json.gz"
    if not file.exists():
        tmp=file.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(encode(db),compresslevel=2,mtime=0))
        tmp.replace(file)
    else:
        import json
        assert digest(json.loads(gzip.decompress(file.read_bytes()))) == summary["state"]
    summary["file"] = filehash(file)
    save(folder/"state.json",summary)
    return summary


def dt(value):
    if value is None:
        return None
    date = datetime.fromisoformat(value)
    return date if date.tzinfo else date.replace(tzinfo=timezone.utc)


def ranges(docs,start,n):
    while start<n:
        end = start+1
        size = len(docs[start]["content"])
        while end<min(start+8,n) and size+len(docs[end]["content"])<=160000:
            size += len(docs[end]["content"])
            end += 1
        yield start,end
        start=end


class Runner:
    def __init__(self,c,manifest,run,cap):
        self.c,self.run,self.manifest = c,run,manifest
        self.wire = Wire(cap)
        self.started = time.time()
        self.recalled = Counter()
        self.written = Counter()
        self.blocked = {}
        self.live = {}
        self.count = self.reports = 0
        self.total = sum(r["n"] for r in manifest["banks"])
        self.streak = 0
        self.initial = 0

    def progress(self, force=False):
        n, k = sum(self.written.values()),sum(self.recalled.values())
        now = time.time()
        live = dict(pid=os.getpid(),at=stamp(),live=self.live,documents=self.written,recall=self.recalled,
                    blocked=self.blocked,counts=self.wire.counts,peak=self.wire.peak,elapsed=now-self.started,
                    pause=self.wire.halt,initial=self.initial)
        save(D/"ops/status.json",live,update=True)
        if force or (n>0 and self.reports==0) or n>=self.reports*500 or k//50>self.count:
            self.count=k//50
            self.reports=n//500+1
            est = (now-self.started)*(self.total-n)/(n-self.initial)/3600 if n>self.initial else 0
            eta = f"。按当前文档速度尚余约 {est:.1f} 小时，未含问答" if n-self.initial>=100 else ""
            log(f"Retain 已核对 {n}/{self.total} 文档，Recall {k}/900，"
                f"按套件 {dict(self.recalled)}，本进程 HTTP {dict(self.wire.counts)}，"
                f"峰值 {self.wire.peak}，待排查历史 {len(self.blocked)}{eta}。")

    def may_run(self):
        if (D/"ops/STOP").exists():
            self.wire.halt = "operator pause"
        if shutil.disk_usage(D).free < 12*1024**3:
            self.wire.halt = "low disk space"
        if self.wire.halt:
            raise RuntimeError("circuit open "+self.wire.halt)

    async def write(self,bank,folder,docs,a,b):
        self.may_run()
        batch = docs[a:b]
        key = f"{a:05}-{b:05}"
        file = folder/"retain"/(key+".json")
        assert not file.exists()
        attempt = uuid.uuid4().hex
        scope = f"{bank}/{key}/{attempt}"
        token = SCOPE.set(scope)
        start = time.time()
        req = dict(bank=bank,start=a,end=b,documents=digest(batch),scope=scope,started=start)
        aux = folder/"attempts"/attempt
        save(aux/"request.json",req)
        try:
            payload = [dict(d,event_date=dt(d["event_date"])) for d in batch]
            ids,usage = await self.engine.retain_batch_async(bank,payload,return_usage=True,
                                                              request_context=self.ctx)
            receipt = dict(req,ids=ids,usage=usage.model_dump() if hasattr(usage,"model_dump") else vars(usage),
                           elapsed=time.time()-start)
            save(aux/"response.json",receipt)
            save(file,receipt)
            print(stamp(),"retained",bank,key,len(ids),receipt["usage"],round(receipt["elapsed"],2),flush=True)
        except BaseException as exc:
            save(aux/"error.json",dict(**error(exc),elapsed=time.time()-start))
            raise
        finally:
            SCOPE.reset(token)

    async def recall(self,bank,snap,folder,q):
        from hindsight_api.engine.response_models import Budget
        target = folder/"recall"/(q["id"]+".json")
        req = dict(bank=bank,query=q["retrieval"],question_date=q["meta"].get("query_timestamp"),
                   prefix=snap["prefix"],enable_trace=True,max_tokens=4096,budget="MID",
                   prefer_observations=None,include_chunks=False)
        if target.exists():
            assert read(target)["request"]==req
            return
        self.may_run()
        begin=time.time()
        token = SCOPE.set(f"{bank}/recall/{q['id']}")
        attempt = folder/"attempts"/uuid.uuid4().hex
        save(attempt/"request.json",req)
        try:
            r = await self.engine.recall_async(bank,req["query"],budget=Budget.MID,max_tokens=4096,
                    question_date=dt(req["question_date"]),prefer_observations=None,
                    enable_trace=True,include_chunks=False,request_context=self.ctx)
            data = r.model_dump(mode="json")
            save(target,dict(data=data,request=req,started=begin,elapsed=time.time()-begin))
            save(attempt/"response.json",dict(file=filehash(target),path=str(target.relative_to(D))))
            assert data["trace"] and not data.get("chunks") and not data.get("documents")
            assert all(t["fact_type"] in ("world","experience") for t in data["results"])
        except BaseException as exc:
            save(attempt/"error.json",dict(**error(exc),elapsed=time.time()-begin))
            raise
        finally:
            SCOPE.reset(token)

    async def history(self,row):
        bank,suite = row["bank"],row["suite"]
        root = D/"banks"/bank
        h = read(D/"inputs"/(bank+".json"))
        docs = h["docs"]
        start = 0
        for i,snap in enumerate(h["snapshots"]):
            stop = snap["n"]
            base = root/f"view-{i:03}"
            if (base/"complete.json").exists():
                assert read(base/"complete.json")["prefix"] == snap["prefix"]
                start=stop
                continue
            self.live[bank] = [suite,start,stop]
            base.mkdir(parents=True,exist_ok=True)
            batches = list(ranges(docs,start,stop))
            for a,b in batches:
                file = root/"retain"/f"{a:05}-{b:05}.json"
                if file.exists():
                    assert read(file)["documents"] == digest(docs[a:b])
                    start=b
                else:
                    break
            doccheck(self.c,bank,docs[:start])
            for a,b in batches:
                if b<=start:
                    continue
                self.live[bank] = [suite,a,b]
                await self.write(bank,root,docs,a,b)
                self.written[suite] += b-a
                self.streak=0
                self.progress()
            prior = freeze_state(self.c,bank,base,docs[:stop])
            save(base/"queries.json",dict(n=stop,through=snap["through"],prefix=snap["prefix"],
                                          ids=[q["id"] for q in snap["queries"]]))
            for q in snap["queries"]:
                existed=(base/"recall"/(q["id"]+".json")).exists()
                await self.recall(bank,snap,base,q)
                if not existed:
                    self.recalled[suite]+=1
                    self.progress()
            assert freeze_state(self.c,bank,base,docs[:stop]) == prior
            calls = rows(self.c,bank,"select operation,scope,provider,model,status,duration_ms,input_tokens,output_tokens "
                         "from llm_requests where bank_id=%s order by started_at")
            save(base/"llm.json",calls)
            save(base/"complete.json",dict(prefix=snap["prefix"],state=prior["state"],at=stamp(),
                 recall={q["id"]:filehash(base/"recall"/(q["id"]+".json")) for q in snap["queries"]}))
            start=stop
            print(stamp(),"view",suite,bank,i,stop,prior["objects"],len(snap["queries"]),flush=True)
        assert start==len(docs)
        save(root/"complete.json",dict(input=row["sha"],views=len(h["snapshots"]),ids=row["ids"]))
        self.live.pop(bank,None)
        self.progress()

    def pending(self):
        groups = {k:deque() for k in TOTAL}
        for row in self.manifest["banks"]:
            bank,s = row["bank"],row["suite"]
            root = D/"banks"/bank
            self.written[s] += sum(int(f.stem[6:])-int(f.stem[:5]) for f in (root/"retain").glob("*.json"))
            self.recalled[s] += len(list(root.glob("view-*/recall/*.json")))
            if (root/"complete.json").exists():
                assert read(root/"complete.json")["input"] == row["sha"]
            else:
                groups[s].append(row)
        self.initial=sum(self.written.values())
        return groups

    async def worker(self,groups,preferred):
        while any(groups.values()) and not self.wire.halt:
            chosen = preferred if groups[preferred] else max(groups,key=lambda s:sum(r["calls_floor"] for r in groups[s]))
            row=groups[chosen].popleft()
            bank=row["bank"]
            try:
                await self.history(row)
            except Exception as exc:
                self.live.pop(bank,None)
                self.blocked[bank]=dict(suite=chosen,**error(exc))
                self.streak+=1
                save(self.run/"errors"/(bank+".json"),dict(self.blocked[bank],at=stamp(),
                     trace=[(Path(f.filename).name,f.lineno,f.name) for f in traceback.extract_tb(exc.__traceback__)]))
                print(stamp(),"BLOCK",bank,chosen,self.blocked[bank],flush=True)
                if self.streak>=4:
                    self.wire.halt = "4 consecutive history failures"
                self.progress()

    async def start(self):
        self.wire.install()
        from hindsight_api.engine.memory_engine import MemoryEngine
        from hindsight_api.models import RequestContext
        self.engine = MemoryEngine()
        self.ctx = RequestContext()
        groups = self.pending()
        try:
            await self.engine.initialize()
            self.may_run()
            self.progress(force=True)
            await asyncio.gather(*(self.worker(groups,s) for s in TOTAL))
        finally:
            await self.engine.close()
        self.progress(force=True)
        total = sum(self.recalled.values())
        done = len(list((D/"banks").glob("*/complete.json")))
        save(self.run/"finish.json",dict(read(D/"ops/status.json"),done=done))
        if self.wire.halt or done!=len(self.manifest["banks"]) or total!=900:
            raise RuntimeError(f"Retain/Recall remaining, completed histories {done}. {self.wire.halt}")
        save(D/"ops/native-complete.json",dict(manifest=self.manifest["summary"],recall=self.recalled,
                                               documents=self.written,histories=done))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--run",action="store_true",required=True)
    parser.add_argument("--cap",type=int,choices=range(1,CAP+1),default=CAP)
    args=parser.parse_args()
    with owner():
        if (D/"ops/native-complete.json").exists():
            print("Already sealed. Use the offline verifier.")
            return
        assert not (D/"ops/STOP").exists()
        run=D/"ops"/f"engine-{int(time.time())}-{os.getpid()}"
        manifest=load_inputs()
        setup(args.cap,manifest,run)
        log(f"原生引擎启动，记录 {run.name}，Retain HTTP 上限 {args.cap}，ONNX 互斥至多 {SLOTS} 线程。"
            "独占项目锁，恢复命令为 `.kokoro/hindsight/env/bin/python -I -u -B benchmarks/hs900_engine.py --run`。")
        try:
            with postgres() as c:
                asyncio.run(Runner(c,manifest,run,args.cap).start())
        except BaseException as exc:
            save(run/"exit-error.json",dict(**error(exc),at=stamp()))
            log(f"引擎已退出，{type(exc).__name__}，保留断点 {run.name}。")
            raise


if __name__=="__main__":
    main()
