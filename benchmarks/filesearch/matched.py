"""Precommit conditional-update guidance before learned selection; no Reader instruction depends on OPEN."""
import bounded, g2
from taskio import user_task

MODES=('active','rank','fixed')
SOURCES=(*bounded.SOURCES,'bounded.py')
def select_view(row,mode,live):
    obj=bounded.select_view(row,mode,live)
    tr=obj['trace']
    if tr['calls']:
        fixed=bounded.select_view(row,'fixed',False)
        assert tr['format']==fixed['trace']['format'] and tr['scoped']==fixed['trace']['scoped']
        tr['fixed_rule']=bool(g2.CHANGE.search(fixed['body']))
    return obj

def answer(row,info):
    info,msg,schema=bounded.answer(row,info)
    tr=info['trace'];body=info['body']
    if 'fixed_rule' not in tr or tr['format'] in bounded.PLAIN or tr['format']=='articles':return info,msg,schema
    if 'choice' in schema['properties'] or user_task(row,body)[2]=='numeric':return info,msg,schema
    if g2.CHANGE.search(body):
        assert msg.endswith('\n'+g2.CONDITION)
        msg=msg.removesuffix('\n'+g2.CONDITION)
    if tr['fixed_rule']:msg+='\n'+g2.CONDITION
    return info,msg,schema

def prepare(row,mode,live):
    return answer(row,select_view(row,mode,live))
