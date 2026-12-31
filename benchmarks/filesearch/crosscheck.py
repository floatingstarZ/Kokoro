"""Audit exact path identities, template controls and same-evidence official variants across a split."""
import argparse
from fsdata import *
from grade import outputs,read_answers
from compare import sealed
from check_match import verify as matched
from check_onehop import inspect
from intervene import measure
from check_archive import check as archive_check
from campaign import PRIMARY,DIAGNOSTICS,COMPARE
from value import compare
from route_stats import describe

class Panel:
    def __init__(self,sp):
        assert sp in ('dev','test','confirm')
        self.sp=sp
        self.trace={};self.data={};self.scores={}
    def load(self,arms):
        for name in arms:
            f=outputs(name,self.sp)
            checks=read(f/'audit.json')
            a,m=read_answers(f)
            for path,expected in checks['sha'].items():assert filehash(f/path)==expected
            assert len(a)==dict(dev=189,test=711,confirm=300)[self.sp] and m['trial']==checks['trial']
            self.data[name]=a
            self.scores[name]=sealed(f/'scores.json')
            if name!='Spec':
                rec=read(f/'boundary.json')
                assert rec['answers']==digest(a) and rec['counts']['invariance']==len(a)
            if name in COMPARE:
                assert read(f/'official-templates.json')['n']==len(a)
            if self.sp!='dev':assert read(f/'timing.json')['answers']==digest(a)
    def same(self,left,right):
        a,b=self.data[left],self.data[right]
        assert a.keys()==b.keys()
        assert all(a[k]['context']==b[k]['context'] and a[k]['calls']==b[k]['calls'] for k in a)
        self.trace[left+'__'+right]=dict(n=len(a),same_context=len(a),same_reader=sum(a[k]['key']==b[k]['key'] for k in a))
    def controls(self,*names):
        result=matched(self.sp,*names)
        assert not result['diff']
        self.trace['control_'+'_'.join(names)]=result['digest']
    def routing(self,left,right):
        r=describe(self.sp,left,right)
        self.trace[left+'__'+right]=r
    def save(self,stage):
        refs={n:dict(answers=digest(vals),scores=digest(self.scores[n])) for n,vals in self.data.items()}
        obj=dict(arms=refs,items=self.trace,split=self.sp,stage=stage)
        save(OUT/'analysis'/('crosscheck-'+self.sp+'-'+stage+'.json'),obj)
        print('crosscheck',self.sp,stage,tuple(refs),digest(obj),flush=True)
    def primary(self):
        self.load(PRIMARY)
        self.controls('F8','Q8','P8','Lite8')
        self.controls('Flex','FlexF')
        inspect(self.sp)
        self.routing('Lite8','F8');self.routing('Flex','FlexF')
        hits=Counter()
        for k in self.data['Lite8']:
            def a(n):return self.data[n][k]
            if a('Q8')['calls']:
                assert a('Lite8')['key']==a('Q8')['key']==a('Flex')['key']
                assert a('FlexF')['key']==a('F8')['key']
                assert a('Lite8')['calls']==a('Q8')['calls']==a('Flex')['calls']
                hits['shared_activation']+=1
            else:
                assert a('Q8')['key']==a('F8')['key']==a('P8')['key']
                assert a('Flex')['key']==a('FlexF')['key']
            # MEME scoring gates can couple prior and later answers. Compare only uncoupled outcomes.
            if a('F8')['suite'] in CORE:
                score=lambda n:float(self.scores[n][k]['score'])
                assert abs(score('Flex')-score('FlexF')-score('Q8')+score('F8'))<1e-9
                hits['core_identity']+=1
        self.trace['identity']=hits
        for u,v in [('Lite8','F8'),('Q8','P8'),('Q8','F8'),('Flex','FlexF'),('Lite8','Q8'),('Spec','Lite8')]:
            compare(self.sp,u,v)
        self.save('primary')

    def mechanism(self):
        self.load((*DIAGNOSTICS,'F8','Q8','Lite8','P8'))
        self.controls('F8','AM8','RM8','Gate8','Lite8','Scout8','Q8','P8')
        self.trace['intervention']=measure(self.sp,'AM8','RM8','F8')['digest']
        self.routing('Gate8','F8');self.routing('Scout8','Lite8')
        stats=Counter()
        for k,l in self.data['Lite8'].items():
            g=self.data['Gate8'][k];q=self.data['Q8'][k]
            if q['calls']:
                assert len(q['calls'])==1 and g['calls'][:1]==l['calls']==q['calls']
                stats['shortened']+=int(len(g['calls'])>1)
                stats['removed_calls']+=len(g['calls'])-len(l['calls'])
            else:
                assert l['key']==g['key'] and l['calls']==g['calls']
                stats['unchanged']+=1
        self.trace['saved']=stats
        self.save('mechanism')
    def templates(self):
        self.load((*COMPARE,'Lite8','F8','Flex'))
        self.controls('OLite8','OF8','OFlex')
        self.same('Lite8','OLite8');self.same('Flex','OFlex');self.same('F8','OF8')
        self.save('templates')

    def archive(self):
        self.load(('Archive','Flex'))
        archive_check(self.sp)
        self.save('archive')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('split',choices=('dev','test','confirm'))
    p.add_argument('stages',nargs='+',choices=('primary','templates','mechanism','archive'))
    a=p.parse_args()
    for stage in a.stages:getattr(Panel(a.split),stage)()
