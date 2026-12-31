"""Only the archive-closure arm changes its returned body. All search actions remain identical."""
import sys,math
from collections import Counter
from fsdata import *
from grade import outputs,read_answers
from check_boundary import masked
from confirm_panel import confirm
from fscall import make_spec
import archive_read,flex
from unittest.mock import patch
import evidence,openfiles
from library import nt

def check(split='dev',dry=False):
    data=cases(split) if split!='confirm' else confirm()['items']
    metrics=Counter()
    if not dry:
        a,b=[read_answers(outputs(n,split))[0] for n in ['Archive','Flex']]
    for row in data:
        k=ident(row)
        if dry:
            x,p,s=archive_read.prepare(row,'active',False)
            y,q,t=flex.prepare(row,'active',False)
            keys=list(x['trace']['calls']);z=masked(row)
            def prior(stage,message,schema,r,part,live=False):
                assert r is z and not live and stage=='search'
                key=keys.pop(0)
                obj=read(OUT/'rpc/search/calls'/(key+'.json'))
                assert obj['spec']==make_spec(stage,message,schema,row,part)
                return key,obj['attempts'][-1]['output'],True
            with patch.object(evidence,'call',prior),patch.object(openfiles,'call',prior):
                assert archive_read.select_view(z,'active',False)==x and not keys
        else:
            x,y=[read(outputs(n,split)/'evidence'/(k+'.json')) for n in ['Archive','Flex']]
            for ctx,item in ((x,a[k]),(y,b[k])):assert digest(ctx)==item['context']
            _,p,s=archive_read.answer(row,x)
            _,q,t=flex.answer(row,y)
            for text,schema,item in ((p,s,a[k]),(q,t,b[k])):
                assert digest(make_spec('reader',text,schema,row,'answer'))==item['key']
        assert s==t and x['trace']['calls']==y['trace']['calls']
        assert x['trace']['gate']==y['trace']['gate']
        if x['trace']['gate']['path']=='Q8':
            assert set(y['trace']['ids'])<=set(x['trace']['ids']) and nt(x['body'])<=22000
            assert p.replace(x['body'],'#')==q.replace(y['body'],'#')
            assert y['trace']['ids']==x['trace']['episode']['prior']
            metrics['expanded']+=1
            metrics['more_passages']+=len(x['trace']['ids'])-len(y['trace']['ids'])
        else:
            assert x==y
            metrics['same_prompt' if p==q else 'reading_guidance']+=1
    if not dry:save(OUT/'analysis'/('archive-'+split+'.json'),dict(stats=metrics,answers=[digest(a),digest(b)]))
    print(split,'dry',dry,metrics)

if __name__=='__main__':check(sys.argv[1],'--dry' in sys.argv)
