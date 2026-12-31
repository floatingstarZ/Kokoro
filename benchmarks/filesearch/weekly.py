"""Read the current Codex weekly allowance. No model call, token, account or project data persisted."""
import json,os,shutil,subprocess,sys,time,select
from datetime import datetime,timezone,timedelta

STOP_PERCENT = 20

def at(t):
    return datetime.fromtimestamp(t,timezone(timedelta(hours=8))).isoformat(timespec='seconds')
def lookup():
    proc=subprocess.Popen([shutil.which('codex'),'app-server','--listen','stdio://'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
    try:
        def do(method,args,seq=None):
            msg={'jsonrpc':'2.0','method':method,'params':args}
            if seq is not None:msg['id']=seq
            proc.stdin.write((json.dumps(msg)+'\n').encode());proc.stdin.flush()
            if seq is None:return
            until=time.monotonic()+18
            while time.monotonic()<until:
                if not select.select([proc.stdout],[],[],1)[0]:continue
                line=proc.stdout.readline()
                if not line:raise ValueError('app-server closed')
                obj=json.loads(line)
                if obj.get('id')!=seq:continue
                if 'error' in obj:raise ValueError('RPC '+str(obj['error'].get('code')))
                return obj['result']
            raise TimeoutError('Weekly read timeout')
        do('initialize',dict(clientInfo=dict(name='local_experiment_budget',title='Local experiment budget',version='0.1.0')),1)
        do('initialized',{})
        data=do('account/rateLimits/read',{},2)
        rl=data.get('rateLimitsByLimitId') or {}
        lim=rl.get('codex') or data['rateLimits']
        windows={}
        for k in ('primary','secondary'):
            d=lim.get(k)
            if not d:continue
            fields={'minutes':d.get('windowDurationMins'),'remaining':100-d['usedPercent'],'reset':at(d['resetsAt']) if d.get('resetsAt') else None}
            windows[k]=fields
        out={'at':at(time.time()),'source':'account/rateLimits/read','windows':windows}
        weekly=[v['remaining'] for v in windows.values() if v['minutes']==7*24*60]
        out['weekly']=min(weekly) if weekly else None
        return out
    finally:
        proc.terminate()
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=='__main__':
    r=lookup()
    print(json.dumps(r),flush=True)
    if r['weekly'] is None:sys.exit(3)
    if r['weekly']<=STOP_PERCENT:sys.exit(10)  # Keep the existing stop exit code.
