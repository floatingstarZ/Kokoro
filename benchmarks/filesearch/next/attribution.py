"""Offline same-prompt checks and per-branch attribution using sealed request frames only."""
from ledger2 import *
from fscall import verify
from differences import delta_stats

def frame(facts,k):
    a=facts['answers'][k]
    key=a['key'];folder=V/'rpc/reader'
    ctx=read(facts['folder']/'evidence'/(k+'.json'))
    assert digest(ctx)==a['context']
    spec=read(folder/'calls'/(key+'.json'))['spec']
    n=len(verify(folder,key,spec))
    r=read(folder/'raw'/key/str(n)/'request.json')['params']
    msg=r['input'][0]['text'];body=ctx['body']
    assert body and msg.count(body)==1 and spec['input']==sha(msg.encode())
    stub=msg.replace(body,'<evidence>')
    if ctx['trace'].get('prompt_sha'):
        marker='<archive>' if facts['study']=='Unread45' else '<evidence>'
        assert ctx['trace']['prompt_sha']==sha(msg.replace(body,marker).encode())
    return dict(input=key,template=digest([stub,spec['schema']]),body=sha(body.encode()),
                address=digest(sorted(ctx['trace']['ids'])),size=a['memory'],answer=digest(a['answer']),
                calls=len(a['calls']),route=ctx['trace'].get('gate',{}).get('path') or ctx['trace'].get('routing',{}).get('action'))
def collect(study,left,right,control='any'):
    a=entry(study,left);b=entry(study,right)
    hits=defaultdict(Counter);diff={}
    for k,x in sorted(a['rows'].items()):
        y=b['rows'][k];assert (x['suite'],x['bank'],x['id'])==(y['suite'],y['bank'],y['id'])
        u,v=frame(a,k),frame(b,k)
        if control=='text':assert u['body']==v['body']
        if control=='prompt':assert u['template']==v['template'],(k,'prompts differ')
        if control=='active':
            assert u['template']==v['template'] and v['calls']==0 and u['calls']<=1
            assert u['calls'] or u['input']==v['input']
        if u['input']==v['input']:assert u['answer']==v['answer']
        if x['score'] is None:assert y['score'] is None
        effect=None if x['score'] is None else x['score']-y['score']
        eq={key:int(u[key]==v[key]) for key in ('input','template','body','address','answer')}
        charge=a['costs'][k]['search'].get('totalTokens',0)
        for label in ['all',x['suite']]+(['core'] if x['suite'] in CORE else []):
            for group in [label,label+('/on' if u['calls'] else '/off')]:
                h=hits[group];h.update(eq);h.update(n=1,planned=u['calls'],search_tokens=charge)
                if effect is not None:
                    h.update(scored=1,net=float(effect),win=int(effect>0),loss=int(effect<0),tie=int(effect==0))
        diff[k]=dict(s=x['suite'],a=u,b=v,delta=effect)
    result=dict(study=study,first=left,second=right,check=control,counts=hits,trace=digest(diff))
    save(V/'proof/attribution'/study/(left+'-'+right+'.json'),dict(summary=result,rows=diff))
    print(study,left,right,dict(hits['all']),'core/',dict(hits['core/on']),flush=True)
    return result
def run(s):
    if s=='dev':
        for x in [('Read189','Read','W2','text'),('Links45','Links','Local','prompt'),
                  ('Days189','Ask','Index','active'),('Days189','Gate','Index','active'),
                  ('Unread45','Open','FlexF','prompt'),('Unread45','Append','FlexF','prompt')]:collect(*x)
    else:
        assert s in ('K100','Y528')
        arms=read(V/'studies'/s/'done.json')['receipts']
        for a,b in [('Ask','Index'),('Flex','FlexF'),('Auto','AutoF')]:
            if {a,b}<=set(arms):collect(s,a,b,'active')
        for a in arms:
            if a!='W2':collect(s,a,'W2')
if __name__=='__main__':
    for name in sys.argv[1:]:run(name)
