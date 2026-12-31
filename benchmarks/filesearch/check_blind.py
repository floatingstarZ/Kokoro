"""Offline tests for the boundary between search policy and task adapter."""
import copy,ast,importlib,sys,inspect,random
from fsdata import *
from general import select_view,prepare
from fsplan import plan
from fscall import make_spec
from evidence import plan2,connect,table
from openfiles import request

def run(module='general'):
    pkg=importlib.import_module(module)
    seq=cases('dev')
    checks=Counter()
    largest=0
    for i,r in enumerate(seq):
        z=copy.deepcopy(r);z['suite']='HIDDEN';z['q']['query']='SECRET_CANDIDATES';z['q']['id']='SECRET_ID';z['q']['user']='SECRET_USER'
        db,m=connect(r)
        try:
            assert plan(r,'general','data')==plan(z,'general','data')
            assert plan2(r,m)==plan2(z,m)
            assert request(r,'visible')==request(z,'visible')
        finally:db.close()
        x=pkg.select_view(r,'fixed',False)
        if r['split']=='dev':
            y=pkg.select_view(z,'fixed',False)
            assert x==y
            checks['invariance']+=1
        assert x['body'] and not x['trace']['calls']
        largest=max(largest,len(x['trace']['ids']))
        if 'open' in x['trace']:raise AssertionError('model call on fixed path')
        checks['build']+=1
        if r['suite']=='replay':
            assert r['q']['query']!=r['q']['retrieval']
            assert r['q']['query'] not in x['body'] and r['q']['query'] in pkg.answer(r,x)[1]
            checks['response_only']+=1
    print(module,checks,'largest excerpt lines',largest)
if __name__=='__main__':run(*sys.argv[1:])
