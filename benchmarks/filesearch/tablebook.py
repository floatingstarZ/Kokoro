"""Public summary tables from audited local ledgers. No examples or individual answers in these exports."""
import sys,re,json
from pathlib import Path
from fsdata import SRC,W,OUT,ROOT,filehash,digest,read,save,encode,CORE
from display import LABELS,SPLITS
from results import (detail,summary_csv,pair_csv,parts,compare_names,PREVIOUS,
                     profile,emit_csv,scaled,SEVEN)
from grade import outputs,read_answers
from collections import Counter
from statistics import fmean
from functools import cache
from itertools import chain

def unique(values):
    return list(dict.fromkeys(values))

def facts(names,split):
    data={k:detail(k,split) for k in names}
    for k,v in data.items():
        assert k in LABELS and v['rows']==sum(v['submitted'].values())
        if k not in PREVIOUS and k not in ('native','public'):
            assert all('audit' in m['hashes'] for m in v['receipts'].values())
        if k.startswith('O') and k not in ('O0',):
            assert all('templates' in m['hashes'] for m in v['receipts'].values())
    return data

def idea_panel(config,split):
    cfg=config['samples'][split]
    main=cfg['main'];others=cfg.get('others',[]);additional=cfg.get('dev',[])
    names=unique(main+others+additional)
    data=facts(names,split)
    assert all(data[n]['rows']==SPLITS[split][1] for n in main)
    assert len(main)>=2 and not set(others).intersection(main)
    assert all(set(data[n]['scores'])==set(SEVEN)|{'core'} for n in main)
    pairs={}
    for left,right in cfg['pairs']:
        assert left in data and right in data and left!=right
        key=left+'~'+right
        assert key not in pairs
        pairs[key]=compare_names(left,right,split)
    head=cfg['pairs'][0]
    assert head[0]==main[0] and head[1] in main
    t=dict(split=split,methods=data,pairs=pairs,groups=cfg)
    if cfg.get('decision'):
        from error_views import collect as diagnostic_data
        from technical_view import included
        t['diagnostics']=diagnostic_data(t)
        t['technical']=included(t)
    if cfg.get('option_audit'):
        from option_view import summary as choice_summary
        t['option_audit']=choice_summary(t)
    if set(('native','OF8','OLite8','OFlex'))<=set(names):
        matched=read(OUT/'analysis'/('native-same-prompt-'+split+'.json'))
        assert matched['n']==matched['template_matches']==data['native']['rows']
        assert all(k+'~native' in pairs for k in ('OF8','OLite8','OFlex'))
        t['native_match']=matched
    t['arms']=verify_arms(names,split)
    from trace_view import extra
    t['audit_summary']=extra(names,split)
    from robustness import sensitivity
    t['influence']={}
    for a,b in [('Lite8','F8'),('Lite8','FlexF'),('Flex','FlexF'),('Spec','FlexF'),('OLite8','native'),('OFlex','native')]:
        key=a+'~'+b
        if key in pairs:
            z=sensitivity(profile(a,split),profile(b,split))
            assert abs(z['core']-pairs[key]['core']['delta'])<1e-9
            t['influence'][key]=z
    return t

def verify_arms(names,split):
    result={}
    for a,b in (('G1','O1'),('GF1','OF1'),('G4','O4'),('GF4','OF4'),('A8','O8'),('Flex','OFlex'),('Lite8','OLite8'),('F8','OF8'),('Spec','OSpec')):
        if a in names and b in names:
            n=0
            for p in parts(split):
                x,y=[read_answers(outputs(i,p))[0] for i in (a,b)]
                assert set(x)==set(y)
                for k,v in x.items():
                    assert v['context']==y[k]['context'] and v['calls']==y[k]['calls']
                    n+=1
            result[a+'~'+b]=n
    for left,right in (('A8','R8'),('AM8','RM8')):
        if not all(k in names for k in (left,right,'F8')):continue
        suffix='' if left=='A8' else '-'+left+'-'+right+'-F8'
        metrics=Counter();maxdiff=0;total=0
        for p in parts(split):
            rec=read(OUT/'analysis'/('intervention-'+p+suffix+'.json'))
            assert rec['digest']==digest(rec['rows'])
            for n,d in rec['ledgers'].items():assert digest(profile(n,p))==d
            m=rec['summary']['all']
            metrics.update({k:v for k,v in m.items() if k not in ('max_absolute_tokens','mean_absolute_tokens')})
            maxdiff=max(maxdiff,m['max_absolute_tokens'])
            total+=sum(v['abs_difference'] for v in rec['rows'].values())
        result['address']={'arms':left+'~'+right,**metrics,'max_absolute_tokens':maxdiff,'mean_absolute_tokens':round(total/metrics['n'],2)}
    return result

def collect(path):
    recipe=read(path)
    assert re.fullmatch('[A-Za-z0-9_-]+',recipe['tag'])
    tables={split:idea_panel(recipe,split) for split in recipe['order']}
    assert set(tables)==set(recipe['samples'])
    return recipe,tables

def provenance_csv(tables):
    fields=['sample','arm','split','start','end','config','questions','invalid','manifest','answers','scores','audit','boundary','templates','costs']
    for_export=[]
    for split,t in tables.items():
        for key,x in t['methods'].items():
            for p,r in x.get('receipts',{}).items():
                m=r['method'];h=r['hashes'];summary=detail(key,p)
                for_export.append(dict(sample=split,arm=key,split=p,start=r['start'],end=r['end'],
                    config=m['style']+' / '+m.get('mode',m.get('reader','')),questions=summary['rows'],invalid=summary['invalids'],
                    manifest=h['manifest.json'],answers=h['answers.json'],scores=h['scores.json'],
                    audit=h['audit'],boundary=h.get('blinding',''),templates=h.get('templates',''),costs=h.get('costs','')))
    return emit_csv(fields,for_export)

def export(recipe,tables,folder):
    name='FileSearch-'+recipe['tag'];folder.mkdir(parents=True,exist_ok=True)
    src=read(OUT/'panel.json');inputs=dict(panel=src['id'],index_audit=filehash(OUT/'index-audit.json'))
    if recipe.get('external_references'):
        from reference_view import external_data
        inputs['references']=external_data()
    if recipe.get('scope_evidence'):
        from context_view import scope_evidence
        inputs['scope']=scope_evidence()
    if 'all' in tables and 'native' in tables['all']['methods']:
        from source_routes import source_data
        from source_dev import LOCK, REPORT, AREA_CODE, PLAN
        z=source_data()
        for n,v in z['ledgers'].items():
            assert tables['all']['methods'][n]['ledger']==v
        stage,review=read(LOCK),read(REPORT)
        assert stage['code']==filehash(AREA_CODE) and stage['plan']==filehash(PLAN)
        assert stage['digest']==digest(stage['rows']) and review['digest']==digest(review['rows'])
        assert review['inputs']==filehash(LOCK)
        for suite,part in review['stats'].items():
            base=z['stages']['dev'][suite]
            assert (base['mapped'],base['shortlist'])==(part['mapped'],part['base_all'])
        z['dev_intervention']=dict(stats=review['stats'],review=filehash(REPORT),choices=review['inputs'],
                                   code=stage['code'],plan=stage['plan'])
        inputs['source_audit']=z
    if 'test' in tables:
        from relation_case import data as relation_data
        inputs['relation_audit']=relation_data(tables['test'])
        from bridge_view import evidence as bridge_evidence
        inputs['bridge']=bridge_evidence()
    if 'confirm' in tables and 'test' in tables:
        from life_view import evidence as life_evidence
        inputs['life_trace']=life_evidence(tables)
    if 'test' in tables and 'OFlex' in tables['test']['methods']:
        from update_view import evidence as update_evidence
        inputs['reader_update']=update_evidence(tables)
    if 'test' in tables or 'confirm' in tables:
        exemplar=tables[recipe['order'][0]]['groups']['main'][0]
        exp=read(OUT/'locks'/(exemplar+'.json'))['key']
        assert digest(read(OUT/'locks'/(exp+'.json')))==exp
        inputs.update(lock=exp,at=read(OUT/'locks'/(exp+'.time.json'))['at'],
                      confirmation_audit=filehash(OUT/'confirmation/index-audit.json'))
        if recipe.get('usage'):
            from usage_view import usage
            inputs['usage']=usage(recipe,exp)
    assert name=='FileSearch-'+recipe['tag']
    for suffix,text in (('.csv',summary_csv(tables)),('-paired.csv',pair_csv(tables)),('-checks.csv',provenance_csv(tables))):
        path=folder/(name+suffix)
        if path.exists() and not recipe.get('preview'):assert path.read_text()==text
        path.write_text(text)
    obj=dict(recipe=recipe,inputs=inputs,tables=tables,hash=digest(tables))
    save(folder/(name+'.json'),obj,update=bool(recipe.get('preview')))
    entries=sorted(path for path in folder.glob(name+'*') if path.suffix in ('.json','.csv'))
    sums=''.join(filehash(v)+'  '+v.name+'\n' for v in entries)
    (folder/(name+'.sha256')).write_text(sums)
    return obj
