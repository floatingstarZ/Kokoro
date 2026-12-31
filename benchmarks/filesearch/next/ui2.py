"""Verify every closed table, cost scope, pair, anchor and tab on real desktop and mobile pages."""
from ui_check import cli,ev,stage_server
from urllib.request import urlopen
from urllib.parse import urlsplit
from attach import versions,BOARD
from ledger2 import *
from pathlib import Path
import re
from tables2 import f,sign,ci,integer,ORDERED,HEADS,SNAME,duo
JS=r"""() => {
  const f=document.querySelector('#fsBoard');
  if(!f || f.hidden || !f.querySelector('.r2') || document.querySelector('nav a.here').dataset.page!=='file-search')throw Error('missing page');
  const one=(sel,root=f)=>{const set=root.querySelectorAll(sel);if(set.length!==1)throw Error(sel+' count '+set.length);return set[0]};
  const table=(rows,k)=>Object.fromEntries(Array.from(rows,tr=>[tr.dataset[k],Array.from(tr.cells).slice(1).map(e=>e.textContent.trim())]));
  const scan={};
  for(const tab of f.querySelectorAll('[data-r2-tab]')){
    tab.click();
    const d=one('[data-r2-panel]:not([hidden])');
    const name=d.dataset.r2Panel;
    if(!tab.hasAttribute('aria-current')||tab.dataset.r2Tab!==name)throw Error('tab selection');
    if(new URL(location).searchParams.get('panel')!==name)throw Error('sample url');
    for(const link of f.querySelectorAll('a[href^="#r2-"]'))if(!document.getElementById(link.hash.slice(1)))throw Error('missing link');
    for(const link of f.querySelectorAll('[data-r2-jump]')){
      const skip=link.dataset.r2Jump==='support' && name==='D189';
      if(skip!==link.hidden) throw Error('incorrect availability');
      if(skip ? link.hasAttribute('href') : !d.contains(document.getElementById(link.hash.slice(1)))) throw Error('jump');
    }
    const pair=one('[data-r2-picker]',d),scope=one('[data-r2-scope]',d);
    const options=(e)=>Array.from(e.options,v=>v.value);
    const item={scores:table(d.querySelectorAll('[data-r2-arm]'),'r2Arm'),costs:{},pairs:{}};
    for (const a of options(pair)){
      pair.value=a; pair.dispatchEvent(new Event('change'));
      const on=one('[data-r2-pair]:not([hidden])',d);
      if(on.dataset.r2Pair!==a ||new URL(location).searchParams.get('duel')!==a)throw Error('wrong pair');
      item.pairs[a]=table(on.querySelectorAll('[data-r2-effect]'),'r2Effect');
    }
    for (const a of options(scope)){
      scope.value=a;scope.dispatchEvent(new Event('change'));
      const on=one('[data-r2-cost-scope]:not([hidden])',d);
      if(on.dataset.r2CostScope!==a)throw Error('wrong cost');
      item.costs[a]=table(on.querySelectorAll('[data-r2-fee]'),'r2Fee');
    }
    if(document.documentElement.scrollWidth>innerWidth+1)throw Error('table overflow '+name);
    scan[name]=item;
  }
  f.querySelectorAll('details').forEach(e=>e.open=true);
  const allIds=Array.from(f.querySelectorAll('[id]'),e=>e.id);
  const over=document.documentElement.scrollWidth-innerWidth;
  if(allIds.length!==new Set(allIds).size||over>1)throw Error('duplicate id or horizontal overflow '+over);
  const extra={};
  for (const id of ['r2-window','r2-bounds','r2-sensitivity','r2-standard','r2-volume']) {
    const part=f.querySelector('#'+id);
    if (part) extra[id]=Array.from(part.querySelectorAll('tbody tr'),r=>Array.from(r.cells,c=>c.textContent.trim()));
  }
  return {scan,extra,width:innerWidth,overflow:over,links:Array.from(f.querySelectorAll('a[download]'),e=>e.pathname),
          standard:f.querySelectorAll('#r2-standard').length,points:f.querySelectorAll('.r2Axis').length};
}"""
def checkrows(data,x):
    num=0
    assert set(data['panels'])==set(x['scan'])
    for name,stage in data['panels'].items():
        d=x['scan'][name];methods=stage['methods']
        assert set(d['scores'])==set(methods)
        for a,y in methods.items():
            fields=[s for s in ('core',*CORE,'meme','mab') if s in y['scores']]
            assert d['scores'][a]==[f(y['scores'][s]) for s in fields],(a,d['scores'][a])
            num+=len(fields)
            assert set(d['costs'])==set(['all',*fields])
            for s in ['all',*fields]:
                c=y['costs'] if s=='all' else y['details'][s]
                actual=d['costs'][s][a]
                exp=[integer(c['online']),integer(c['tokens']),f(c['p95']),f(c['withjudge_p95']),
                     f((c['search']+c['reader'])/c['n']),' / '.join(integer(c[k]) for k in ('search','reader','judge')),integer(c['memory'])]
                assert actual==exp,(name,s,a,actual,exp)
                num+=len(exp)
        assert set(d['pairs'])==set(stage['effects'])
        for pair,details in stage['effects'].items():
            a,b=pair.split('-')
            for s,v in details.items():
                actual=d['pairs'][pair][s]
                exp=[f(methods[a]['scores'][s]),f(methods[b]['scores'][s]),sign(v['pp']),'',ci(v),
                     ' / '.join(str(v[k]) for k in ('win','tie','loss')),str(v['hist'])]
                assert actual==exp,(pair,s,actual,exp)
                num+=len(exp)-1
    assert x['standard']==int('z'in data) and x['overflow']<=1
    if 'window' in data:
        grid=x['extra']
        probes=grid['r2-window']
        assert len(probes)==4
        for item,key in zip(probes,['Index','W2','program','agent'],strict=True):
            d=data['window']['methods'][key]
            c=d['counts'];m=d['macro'];u=d['fees']
            assert item[1:]==[str(c['switch']),f(m['grade']),sign(m['gain']),duo(c),
                                sign(m['random']) if key in ('agent','program') else '—',
                                integer(u['online']),integer(u['tokens']),f(u['p95']),str(u['search'])+' / '+str(u['reader'])]
            num+=len(item)-1
        assert len(grid['r2-bounds'])==3 and len(grid['r2-sensitivity'])==10
        for item in grid['r2-sensitivity']:
            stats=data['sensitivity']['pairs'][item[0].replace(' 减 ','-')]
            assert item[1:]==[sign(stats['pp']),sign(stats['exclude_persona']),
                              ' / '.join(str(stats[d]) for d in ('positive','zero','negative')),
                              f'{stats["tail"]:.4f}',f'{stats["holm"]:.4f}']
            num+=5
        for item in grid['r2-bounds']:
            k='-'.join(reversed(item[0].split(' → ')))
            w=data['bounds'][k]
            assert item[1:]==[str(sum(t[x] for t in w['by'].values())) for x in ('wins','losses')]+[
                        sign(w['upside']),sign(w['downside']),sign(w['upside']+w['downside'])]
            num+=5
    if 'z' in data:
        standard=x['extra']['r2-standard']
        assert len(standard)==9
        for row,suite in zip(standard[:5],CORE,strict=True):
            info=data['z']['suites'][suite]
            e=info.get('pair')
            assert row==[SNAME[suite],f'{info["n"]} / 40',f(info['file_all']),f(info.get('file')),
                         f(info.get('archive')),sign(e['pp']) if e else '—',ci(e) if e else '—',duo(e) if e else '—']
            num+=7
        lookup={SNAME[k]:k for k in CORE}
        for item in standard[5:]:
            d=data['z']['suites'][lookup[item[0]]]['reader']
            assert item[1:]==[fn(d[a][key]) for key,fn in [('online',integer),('tokens',integer),('p95',f)]
                              for a in ('file','archive')]
            num+=6
        for item in x['extra']['r2-volume']:
            label,bucket=item[0].split(' · ')
            t=data['length'][lookup[label]]['shorter' if bucket=='文件不长于回放' else 'longer']
            assert item[1:]==[str(t['n']),integer(t['file']),integer(t['public']),sign(t['pp']),duo(t),str(t['histories'])]
            num+=6
    return num
def check(target,base,save_as):
    meta=read(target/'stage.json');secure=urlsplit(base);assert secure.hostname=='127.0.0.1'
    raw=target/'Notes';file,=raw.glob('*.json')
    info=read(file);screen=[a for a in ORDERED if a in info['panels']]
    archive=save_as=='archive'
    suffix=('releases/'+meta['release']+'/index.html') if archive else ''
    page=base+'/leaderboard/'+suffix
    prefix=page.rsplit('/',1)[0]+'/'
    for asset,h in meta['proposed'].items():
        with urlopen(prefix+asset,timeout=10) as f:assert sha(f.read())==h,asset
    link=page+'?view=file-search&study=v2'
    numbers={};seen=set()
    try:
        cli('open',link)
        for w,h in [(1440,950),(390,850)]:
            cli('resize',str(w),str(h));cli('goto',link)
            state=ev("""() => {
              const root=document.querySelector('#fsBoard');
              return [root.querySelector('[data-r2-panel]:not([hidden])').dataset.r2Panel,root.querySelector('[data-r2-pair]:not([hidden])').dataset.r2Pair,document.documentElement.scrollWidth-innerWidth];
            }""")
            assert state==[screen[0],'Ask-W2',0],state
            if save_as=='ui':cli('screenshot','--filename='+target.name+'-second-'+str(w)+'.png')
            x=ev(JS);assert x['width']==w
            numbers[str(w)]=checkrows(info,x);seen.update(x['links'])
        cli('goto',link+'&panel=D189&duel=Flex-FlexF#r2-research')
        status=ev("""() => [document.getElementById('r2-research').open,document.querySelector('[data-r2-panel]:not([hidden])').dataset.r2Panel,
        document.querySelector('[data-r2-panel]:not([hidden]) [data-r2-pair]:not([hidden])').dataset.r2Pair]""")
        assert status==[True,'D189','Flex-FlexF'],status
        cli('goto',page+'?view=file-search&sample=test')
        old=ev("""() => [document.querySelector('#fsBoard [data-fs-sample]:not([hidden])').dataset.fsSample,
          new URL(document.querySelector('#fsBoard [data-r2-link]').href).searchParams.get('study'),document.documentElement.scrollWidth-innerWidth]""")
        assert old==['test','v2',0],old
    finally:cli('close')
    assert len(seen)==4
    for path in seen:
        with urlopen(base+path,timeout=10) as f:assert sha(f.read())==filehash(raw/Path(path).name)
    report=dict(hashes=meta['proposed'],notes=meta['note_hashes'],checked=numbers,links=len(seen),old=old,alternate=status)
    save(target/(save_as+'-check.json'),report,update=True)
    print(save_as,'verified',numbers,'downloads',len(seen),'v1',old,'selector',status,flush=True)
if __name__=='__main__':
    assert sys.argv[1] in ('pilot','stage','live','archive')
    t=Z/('pilot' if sys.argv[1]=='pilot' else 'stage')
    if sys.argv[1] in ('pilot','stage'):
        with stage_server(t) as base:check(t,base,'ui')
    else:check(t,'http://127.0.0.1:8792',sys.argv[1])
