"""Check that answers differ only in the evidence slot. Old variants are diagnostic."""
import sys,importlib
from collections import Counter
from fsdata import *
from grade import outputs,read_answers
from confirm_panel import confirm

def verify(split,*names):
    folders={k:outputs(k,split) for k in names}
    tables={n:read_answers(f) for n,f in folders.items()}
    schemas={n:importlib.import_module(m['trial']['style']) for n,(a,m) in tables.items()}
    rows=confirm()['items'] if split=='confirm' else cases(split)
    records={};counts=Counter()
    for row in rows:
        k=ident(row)
        mapped={}
        for n,f in folders.items():
            ctx=read(f/'evidence'/(k+'.json'))
            key=tables[n][0][k]['key']
            obj=read(OUT/'rpc/reader/calls'/(key+'.json'))
            _,msg,contract=schemas[n].answer(row,ctx)
            assert obj['spec']['input']==sha(msg.encode()) and obj['spec']['schema']==contract
            assert ctx['body'] and msg.count(ctx['body'])==1
            mapped[n]=digest([msg.replace(ctx['body'],'<EVIDENCE>'),contract])
        records[k]=mapped
        for n in names[1:]:
            if mapped[n]!=mapped[names[0]]:
                counts[n]+=1;counts[n+'_'+row['suite']]+=1
    print(split,names,'differing template',counts,flush=True)
    result=dict(rows=records,digest=digest(records),diff=counts,n=len(rows))
    save(OUT/'analysis'/('template-'+split+'-'+'-'.join(names)+'.json'),result)
    if set(names)<=set(('AM8','RM8','F8','Gate8','P8','Q8','Lite8','Scout8')):assert not counts
    if set(names) in ({'Flex','FlexF'},{'OLite8','OF8'},{'OFlex','OFlexF'}):assert not counts
    return result
if __name__=='__main__':verify(*sys.argv[1:])
