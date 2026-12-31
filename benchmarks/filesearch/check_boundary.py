"""Counterfactual test of observable behavior at the search boundary.

The masked row cannot contain the full question, any option, user or suite. With a
sealed experiment, independently replay both policy paths from the stored actions.
"""
from fsdata import *
from trial import outputs
from unittest.mock import patch
import copy,contextlib,importlib
import evidence,openfiles
from fscall import verify
from choiceview import layout
from fsplan import plan
from openfiles import request
from grade import read_answers
def masked(r):
    z=copy.deepcopy(r)
    z['suite']='HIDDEN'
    z['q']={k:v for k,v in r['q'].items() if k in ('retrieval','meta')}
    z['q'].update(id='MASKED_ID',user='MASKED_USER',query='MASKED_CHOICES')
    return z
def replay(folder,r,keys,pkg,mode):
    z=masked(r);seq=list(keys)
    def reply(stage,message,schema,row,part,live=False):
        assert stage=='search' and not live and row is z
        assert not any(x in message for x in ('HIDDEN','MASKED_ID','MASKED_USER','MASKED_CHOICES'))
        if r['suite']=='replay':assert r['q']['query'] not in message
        key=seq.pop(0);base=OUT/'rpc/search';spec=read(base/'calls'/(key+'.json'))['spec']
        assert spec['input']==sha(message.encode()) and spec['schema']==schema and spec['part']==part
        assert spec['id']==r['q']['id'] and spec['prefix']==r['prefix']
        return key,verify(base,key,spec)[-1]['output'],True
    with patch.object(evidence,'call',reply),patch.object(openfiles,'call',reply):
        obj=pkg.select_view(z,mode,False)
    prev=read(folder/'evidence'/(ident(r)+'.json'))
    assert prev['body']==obj['body'] and prev['trace']==obj['trace'] and not seq
    return obj
def run(method,split='dev',name=None):
    from confirm_panel import confirm
    pkg=importlib.import_module(method)
    rows=confirm()['items'] if split=='confirm' else cases(split)
    counts=Counter()
    if name:
        folder=outputs(name,split)
        answers,m=read_answers(folder)
        assert method==m['trial']['style'] and digest(rows)==m['rows']
    for r in rows:
        z=masked(r)
        assert plan(r,'general','preview')==plan(z,'general','preview')
        assert request(r,'preview')==request(z,'preview')
        if name:
            ans=answers[ident(r)]
            obj=replay(folder,r,ans['calls'],pkg,m['trial']['mode'])
            counts['search_prompts']+=len(ans['calls'])
        else:
            obj=pkg.select_view(r,'fixed',False)
            assert not obj['trace']['calls'] and obj==pkg.select_view(z,'fixed',False)
        counts['invariance']+=1
        counts['opens']+=int('open' in obj['trace'])
        counts['files']+=len(obj['trace'].get('file_reads',{}))
        if r['suite']=='replay':
            msg=pkg.answer(r,obj)[1]
            q=r['q']['query'];retrieval=r['q']['retrieval']
            assert q!=retrieval and q not in obj['body']
            if (method in ('g2','wide2','g3','recover_span') or
                (method in ('flex','flexfixed','archive_read') and obj['trace']['gate']['path'] in ('W2','GF2'))):
                assert layout(q) in msg and retrieval in msg
                if layout(q)!=q:counts['formatted']+=1
            else:assert q in msg
            counts['choice_only_at_answer']+=1
    if name:save(folder/'boundary.json',dict(counts=counts,answers=digest(answers)))
    print(method,split,name,counts)
if __name__=='__main__':run(*sys.argv[1:])
