"""Create a versioned local report recipe, without model calls or modifying a live site."""
import argparse
from datetime import date
import re
from fsdata import OUT,W,read,save
from campaign import PRIMARY,COMPARE,DIAGNOSTICS
from progress import progress
from delta_view import ROWS


MAIN=('Lite8','F8','Flex','FlexF','Spec','P8','Q8')
PREVIOUS=('public','upstream','mem0','rawrag','dense15','workspace','none')
EXPLORED=('A8','R8','S1','F1','S2','S3','S4state','S4plain','S4read','S5','S6','S7','S8',
          'G1','GF1','G2','G2R','GF2','G4','GF4','O1','OF1')
assert set(MAIN)==set(PRIMARY)
COMPARISONS=(
    ('Lite8','F8'),('Lite8','FlexF'),('Flex','FlexF'),('Spec','FlexF'),
    ('Spec','Flex'),('Spec','Lite8'),('OLite8','native'),('OF8','native'),('OFlex','native'),
    ('Lite8','native'),('Flex','native'),('Spec','native'),
    ('Q8','P8'),('Q8','F8'),('Lite8','Q8'),('FlexF','F8'),('Lite8','P8'),
    ('AM8','RM8'),('AM8','F8'),('RM8','F8'),('Lite8','W2'),('Gate8','Lite8'),
    ('Scout8','Lite8'),('Gate8','F8'),('OLite8','OF8'),('OFlex','OF8'),('OFlex','OLite8'),
    ('Lite8','OLite8'),('F8','OF8'),('Flex','OFlex'),('Spec','upstream'),('Spec','mem0'),
    ('Spec','public'),('Flex','public'),('Lite8','public'),('native','public'),
    ('Archive','Flex'),('G4','GF4'),('G2','GF2'),('G1','GF1'),('G1','O1'),
    ('O1','OF1'),('A8','F8'),('R8','F8'),('A8','R8'))
# Supplemental paired estimates chosen after holdout W2 was available.
# Do not mix these into the preregistered primary hypothesis.
EXPLORATORY=(('AM8','W2'),('Spec','W2'),('Flex','W2'),('AM8','FlexF'),('W2','FlexF'))
assert len(set(COMPARISONS+EXPLORATORY))==len(COMPARISONS)+len(EXPLORATORY)
assert all((left,right) in COMPARISONS for left,right,_ in ROWS)


def group(split, *, native=False, templates=False, mechanism=False):
    if split=='dev':
        main=[*MAIN,'W2','Gate8','Scout8','AM8','RM8',*COMPARE,'Archive']
    else:
        main=list(MAIN)
        if templates:
            main.extend(COMPARE)
        if mechanism:
            main.extend(DIAGNOSTICS)
    if native and split!='confirm':
        main.insert(5,'native')
    others=list(PREVIOUS) if split!='confirm' else ['public']
    extra=list(EXPLORED) if split=='dev' else []
    names=set(main+others+extra)
    assert len(names)==len(main+others+extra)
    pairs=[[x,y] for x,y in COMPARISONS+EXPLORATORY if {x,y}<=names]
    return dict(main=main,others=others,dev=extra,pairs=pairs,decision=True,option_audit=True)


def assemble(tag,day,*,native=False,preview=False,dev_only=False,through='all'):
    assert re.fullmatch('[A-Za-z0-9_-]+',tag)
    date.fromisoformat(day)
    snapshot=progress()
    arms={(s['split'],s['arm']) for s in snapshot['stages'] if s['stage']=='checked'}
    order=['dev'] if dev_only else ['test','all','confirm','dev']
    if through=='holdout' and 'confirm' in order:
        order.remove('confirm')
    cfg=dict(tag=tag,date=day,order=order,samples={},scope_evidence=True,external_references=True)
    if preview:
        cfg['preview']=True
    for sp in order:
        locked_split='test' if sp=='all' else sp
        def verified(label,items):
            path=OUT/'analysis'/f'crosscheck-{locked_split}-{label}.json'
            if not path.is_file():
                return False
            info=read(path)
            assert info['split']==locked_split and info['stage']==label
            return set(items)<=set(info['arms']) and (sp=='dev' or all((locked_split,m) in arms for m in items))
        assert verified('primary',PRIMARY), 'unverified primary '+sp
        controls=verified('templates',COMPARE)
        diag=verified('mechanism',DIAGNOSTICS)
        if through=='all':
            assert controls and diag, 'missing controls '+sp
        if native and sp!='confirm':
            assert (OUT/'peer/native.json').is_file()
            if controls:
                assert (OUT/'analysis'/f'native-same-prompt-{sp}.json').is_file()
        cfg['samples'][sp]=group(sp,native=native,templates=controls,mechanism=diag)
    if 'test' in cfg['samples']:
        from usage_view import choose
        cfg['usage']=choose(cfg['samples'])
    return cfg


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('tag')
    p.add_argument('day')
    p.add_argument('--through',choices=['holdout','primary','all'],default='all')
    p.add_argument('--native',action='store_true')
    p.add_argument('--preview',action='store_true')
    p.add_argument('--dev-only',action='store_true')
    args=p.parse_args()
    cfg=assemble(**vars(args))
    target=W/(args.tag+'.json')
    save(target,cfg,update=args.preview and (not target.exists() or read(target).get('preview',False)))
    print(target)
    for k,row in cfg['samples'].items():
        print(k,len(row['main']),'arms',len(row['pairs']),'pairs')


if __name__=='__main__':
    main()
