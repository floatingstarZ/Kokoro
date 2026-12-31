"""Content-addressed Codex model evaluation. No model has direct file or shell access."""
import os,sys,json,fcntl,subprocess,threading,time,traceback
from contextlib import contextmanager
from pathlib import Path
from fsdata import *
import mini700_run as m, mini700_io, mini700_transport as tr
BASE_CHECK=tr.check_output
PROFILE=digest(m.profile("C"))
assert PROFILE=="b91a4514bbb0670a7db93305ed19a6cedb060b01464355e41ba81c20fde4cf48"
assert (m.READER,m.JUDGE)==("gpt-6-luna","gpt-6.1-sol")
def validate(schema,out):
    if not isinstance(out,dict) or set(out)!=set(schema["required"]):raise ValueError("invalid fields")
    for key,val in out.items():
        prop=schema["properties"][key]
        ok={'string':type(val)==str,'integer':type(val)==int,'number':type(val) in (float,int),'boolean':type(val)==bool,'array':type(val)==list,'object':type(val)==dict}
        if not ok.get(prop.get("type"),False) or ("enum" in prop and val not in prop["enum"]):
            raise ValueError('bad schema '+key)
    if "correct" in out or "results" in out or "sentence_count" in out or "fluency" in out or "recall" in out or "mode" in out:return
    BASE_CHECK(schema,out)
tr.check_output=validate
m.wire.install(m.experiment)
@contextmanager
def lease():
    # Eight slots shared even across test drivers in this worktree.
    root=OUT/'slots';root.mkdir(exist_ok=True,parents=True)
    while True:
        for i in range(8):
            with (root/str(i)).open('a') as f:
                try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:continue
                yield i
                return
        time.sleep(.2)
def check_env():
    assert __debug__ and subprocess.check_output(["codex","--version"],text=True).strip()==m.a.m.CLI
    m.a.check_source()
def make_spec(stage,prompt,schema,row,part):
    return dict(stage=stage,model=m.JUDGE if stage=='judge' else m.READER,effort='high',cli=m.a.m.CLI,profile=PROFILE,
                amb=m.a.upstream.SHA,prefix=row['prefix'],benchmark=row['suite'],id=row['q']['id'],part=part,
                input=sha(prompt.encode()),schema=schema)
def verify(cache,key,spec):
    target=cache/'calls'/(key+'.json')
    obj=read(target)
    assert digest(obj['spec'])==key and obj['spec']==spec and obj['digest']==digest(obj['attempts'])
    for i,a in enumerate(obj['attempts'],1):
        raw=cache/'raw'/key/str(i)
        mini700_io.verify_frames(raw,a,spec)
        if a['status']=='ok':
            assert i==len(obj['attempts'])
            validate(spec['schema'],a['output'])
            assert a['meta']['model']==spec['model'] and a['meta']['effort']==spec['effort']
            assert not any(a['meta'][k] for k in ['skills','memory','mcp'])
            assert a['meta']['ephemeral'] and a['meta']['isolated']
    return obj['attempts']
def call(stage,prompt,schema,row,part,live=False,extra=None):
    spec=make_spec(stage,prompt,schema,row,part)
    key=digest(spec)
    cache=OUT/'rpc'/stage
    dest=cache/'calls'/(key+'.json')
    attempts=verify(cache,key,spec) if dest.exists() else []
    if attempts and attempts[-1]['status']=='ok':
        if extra:extra(attempts[-1]['output'])
        return key,attempts[-1]['output'],True
    if not live:raise ValueError('missing sealed response '+key)
    while len(attempts)<2:
        with lease() as lane:
            with m.wire.capture(cache,key,len(attempts)+1) as raw:
                start=stamp();tick=time.monotonic()
                try:
                    z=tr.invoke(prompt,schema,spec["model"])
                    if extra:extra(z['output'])
                except Exception as e:
                    z={'status':'failed','error':type(e).__name__,'code':str(e)[:80] if type(e)==ValueError else "transport"}
                    print(stamp(),stage,key[:8],z['error'],z['code'],flush=True)
                z.update(frames=m.wire.hashes(raw),wall=round(time.monotonic()-tick,3),slot=lane,start=start,end=stamp())
                if "failure" in z["frames"]:z["code"]=read(raw/"failure.json")["code"]
                attempts.append(z)
                save(dest,dict(spec=spec,attempts=attempts,digest=digest(attempts)),update=True)
                verify(cache,key,spec)
        if z['status']=='ok':return key,z['output'],False
        if z.get('code') in ('quota','usage limit','unauthorized','invalid schema') or not z['frames']:
            raise RuntimeError(z['error']+' '+z['code']+' '+key)
        time.sleep(2)
    raise RuntimeError("both technical attempts exhausted "+key)
