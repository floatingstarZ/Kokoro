"""Offline HTML release test via the local Playwright CLI. Reads only proposed public aggregates."""
from contextlib import contextmanager
from pathlib import Path
from functools import partial
from threading import Thread
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import urlopen
from urllib.parse import urlsplit
from html import unescape
import subprocess,json,re,os,shutil
from fsdata import read,W,sha,filehash,save
from display import SPLITS
from board_view import percent
from results import CORE
from attach import version,BOARD,versions

@contextmanager
def stage_server(directory):
    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self,*args):pass
        def end_headers(self):
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            super().end_headers()
    with ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(directory))) as srv:
        thr=Thread(target=srv.serve_forever,daemon=True);thr.start()
        try:yield 'http://127.0.0.1:'+str(srv.server_port)
        finally:srv.shutdown();thr.join(timeout=3)
def cli(*args):
    assert shutil.which('npx')
    script=Path.home()/'.codex/skills/playwright/scripts/playwright_cli.sh'
    work=W/'output'/'playwright'
    env=dict(os.environ,PLAYWRIGHT_CLI_SESSION='fs900-staging-qa',npm_config_offline='true')
    work.mkdir(parents=True,exist_ok=True)
    v=subprocess.check_output(['bash',str(script),*args],cwd=work,env=env,stderr=subprocess.STDOUT,text=True,timeout=70)
    if '### Error' in v:raise RuntimeError(v[:900])
    return v
def ev(expr):
    raw=cli('eval',expr)
    return json.loads(raw.split('### Result\n')[1].split('### Ran Playwright code')[0].strip())
SCAN="""() => {
const fs=document.getElementById('fsBoard');
const result={};
for(const a of fs.querySelectorAll('[data-fs-sample]')){
  const data={};
  for(const tr of a.querySelectorAll('tr[data-fs-method]')){
    const method=tr.dataset.fsMethod;
    if(data[method])throw new Error('duplicate table row');
    const columns=['core',...Array.from(tr.closest('table').querySelectorAll('th[data-fs-suite]'),h=>h.dataset.fsSuite)];
    data[method]=Object.fromEntries(columns.map((k,i)=>[k,tr.cells[i+1].textContent.trim()]));
  }
  result[a.dataset.fsSample]=data;
}
const here=fs.querySelector('[data-fs-sample]:not([hidden])');
return {title:document.title,visible:!fs.hidden,active:document.querySelector('nav a.here').dataset.page,
  sample:here.dataset.fsSample,compare:here.querySelector('[data-fs-compare]:not([hidden])').dataset.fsCompare,
  overflow:document.documentElement.scrollWidth-innerWidth,result,links:[...fs.querySelectorAll('a[download]')].map(v=>v.pathname),
  missing:[...fs.querySelectorAll('a[href^="#"]')].filter(x=>!document.querySelector(x.hash)).length};
}"""
INTERACT="""() => {
const f=document.getElementById('fsBoard'), updates=[];
for (const tab of f.querySelectorAll('[data-fs-tab]')){
  tab.click();
  const visible=[...f.querySelectorAll('[data-fs-sample]:not([hidden])')];
  if(visible.length!==1||visible[0].dataset.fsSample!==tab.dataset.fsTab||!tab.hasAttribute('aria-current'))throw Error('tab state');
  const sample=visible[0];const sel=sample.querySelector('[data-fs-compare-picker]');
  for (const link of f.querySelectorAll('[data-fs-anchor]')) {
    if(!sample.contains(document.getElementById(link.hash.slice(1)))) throw Error('jump outside sample');
  }
  for(const el of sel.options){
    sel.value=el.value;sel.dispatchEvent(new Event('change'));
    const pp=sample.querySelectorAll('[data-fs-compare]:not([hidden])');
    if(pp.length!==1||pp[0].dataset.fsCompare!==sel.value)throw Error('paired state');
  }
  updates.push([tab.dataset.fsTab,sel.options.length]);
}
f.querySelector('#fsVersion').click();
const dialog=document.getElementById('details');
const open=dialog.open;dialog.close();
f.querySelector('[data-fs-sample]:not([hidden]) a[href^="#fs-method-"]').click();
return {updates,dialog:open,method:f.querySelector('#fsMethods').open,overflow:document.documentElement.scrollWidth-innerWidth};
}"""
CHART="""() => {
 const fs=document.getElementById('fsBoard');
 let count=0;
 for(const tab of fs.querySelectorAll('[data-fs-tab]')){
   tab.click();
   const sample=fs.querySelector('[data-fs-sample]:not([hidden])');
   const plot=sample.querySelector('[data-fs-plot]');
   const y=plot.querySelector('[data-fs-score-axis]');
   const x=plot.querySelector('[data-fs-cost-axis]');
   const method=plot.querySelector('[data-fs-dot-picker]');
   const data=JSON.parse(plot.dataset.fsPlot);
   const change=(el,value)=>{el.value=value;el.dispatchEvent(new Event('change'));};
   const svg=plot.querySelector('svg');
   const number=(text)=>Number(text.replaceAll(',',''));
   for(const option of y.options) {
     change(y,option.value);
     for(const cost of x.options) {
       change(x,cost.value);
       const points=[...svg.querySelectorAll('[data-fs-point]')];
       if(points.length!==method.options.length)throw Error('Missing points');
       const id=(count%2===0?'AM8':'W2');
       points.find(el=>el.dataset.fsPoint===id).dispatchEvent(new MouseEvent('click'));
       const selected=plot.querySelector('g[aria-pressed="true"]');
       const expected=data[id].values[y.value];
       if(selected.dataset.fsPoint!==id||method.value!==id)throw Error('Chart method');
       if(Math.abs(number(plot.querySelector('[data-fs-dot-detail] b').textContent)-expected.score)>.00501)throw Error('Score mismatch');
       const values=plot.querySelectorAll('[data-fs-dot-detail] dd');
       if(Math.abs(number(values[0].textContent)-expected.total)>.501)throw Error('Token mismatch');
       if(Math.abs(number(values[2].textContent.split(' ')[0])-expected.p95)>.00501)throw Error('P95 mismatch');
       if(values[4].textContent.split(' / ').map(number).join()!==expected.calls.join())throw Error('Calls mismatch');
       const positions=[...svg.querySelectorAll('[data-fs-point]')].map(el=>{
           const ref=data[el.dataset.fsPoint].values[y.value];
           const pt=el.transform.baseVal.getItem(0).matrix;
           if(!(pt.e>=0&&pt.e<=svg.clientWidth&&pt.f>=0&&pt.f<=svg.clientHeight))throw Error('Off chart');
           return [pt.e,pt.f,ref[x.value],ref.score];
       });
       for(const [ax,ay,cx,sy] of positions)for(const [bx,by,dx,ty] of positions) {
         if((ax-bx)*(cx-dx)<-.001||(ay-by)*(sy-ty)>.001)throw Error('Reversed chart');
       }
       count++;
     }
   }
   change(y,'core');change(x,'total');change(method,'Lite8');
   if(document.documentElement.scrollWidth>innerWidth+1||plot.scrollWidth>plot.clientWidth+1)throw Error('Chart overflow');
 }
 fs.querySelector('[data-fs-tab]').click();
 const here=fs.querySelector('[data-fs-sample]:not([hidden]) [data-fs-plot]');
 here.scrollIntoView({block:'center'});
 return count;
}"""


def chart_points(html,tables,order):
    plots=[json.loads(unescape(v)) for v in re.findall(r'data-fs-plot="([^"]+)"',html)]
    assert len(plots)==len(order)
    count=0
    for sp,plot in zip(order,plots):
        t=tables[sp];methods=t['methods']
        assert list(plot)==[k for k in t['groups']['main'] if 'costs' in methods[k]]
        for name,m in plot.items():
            src=methods[name]
            assert set(m['values'])==set(src['scores'])
            for col,vals in m['values'].items():
                c=src['costs']['all' if col=='core' else col]
                assert vals['score']==100*src['scores'][col] and vals['n']==c['cases']
                assert vals['calls']==[c[k].get('calls',0) for k in ('search','reader','judge')]
                assert vals['total']==c['with_judge_totalTokens']['mean'] and vals['inference']==c['answer_totalTokens']['mean']
                assert vals['window']==c['memory']['mean'] and vals['p95']==c['answer_wall']['p95']
                count+=1
    return count


def check(folder,root,save_record=True):
    assert urlsplit(root).hostname in ('localhost','127.0.0.1')
    meta=read(folder/'stage.json');target=folder/'leaderboard' if save_record else BOARD
    hashes=versions.hashes(target,versions.CURRENT)
    assert hashes==meta['proposed']
    notes=folder/'Notes'
    f,=notes.glob('FileSearch-*.json');obj=read(f)
    order=obj['recipe']['order'];tables=obj['tables']
    tally=0
    dots=chart_points((target/'index.html').read_text(),tables,order)
    chart_views=0
    def page(path):
        with urlopen(root+path,timeout=5) as fp:return fp.read()
    for p in versions.CURRENT:
        assert sha(page('/leaderboard/'+p))==hashes[p]
    try:
        cli('open',root+'/leaderboard/?view=file-search')
        for w,h in ((1440,960),(390,844)):
            cli('resize',str(w),str(h))
            view=ev(SCAN)
            assert view['active']=='file-search' and view['sample']==order[0] and view['visible']
            assert not view['missing'] and view['overflow']<=1 and '文件记忆' in view['title']
            assert set(view['result'])==set(tables)
            assert len(view['links'])==5
            for p in view['links']:
                assert p.startswith('/Notes/FileSearch-') and sha(page(p))==filehash(notes/Path(p).name)
            for sp,z in view['result'].items():
                records=tables[sp]['methods'];assert set(z)==set(records)
                for name,cells in z.items():
                    scores=records[name]['scores']
                    assert set(scores)<=set(cells)
                    for col,t in cells.items():
                        assert t==percent(scores.get(col)),(sp,name,col,t,scores)
                        tally+=1
            if save_record:cli('screenshot','--filename='+f.parent.parent.name+'-'+str(w)+'.png')
            states=ev(CHART)
            assert states==len(tables)*8*4
            chart_views+=states
            if save_record:cli('screenshot','--filename='+f.parent.parent.name+'-plot-'+str(w)+'.png')
            ev('() => {window.scrollTo(0,0);return true}')
        triggers=ev(INTERACT)
        assert triggers['updates']==[[s,len(tables[s]['pairs'])] for s in order]
        assert triggers['method'] and triggers['dialog'] and triggers['overflow']<=1
        last=order[-1];pair='~'.join(tables[last]['groups']['pairs'][-1])
        cli('goto',root+'/leaderboard/?view=file-search&sample='+last+'&pair='+pair)
        state=ev(SCAN);assert state['sample']==last and state['compare']==pair
        for sp,table in tables.items():
            if not table.get('option_audit'):
                continue
            cli('goto',root+'/leaderboard/?view=file-search&sample='+sp+'#fsChoices-'+sp)
            state=ev("""() => {
               const el=document.getElementById(location.hash.slice(1));
               const counts=Array.from(el.querySelectorAll('tbody'),b=>b.rows.length);
               return {expanded:el.open,shown:el.getClientRects().length>0,counts,
                       extra:document.documentElement.scrollWidth-innerWidth};
            }""")
            info=table['option_audit']
            want=[len(info['methods'])]
            if info['templates']:want.append(len(info['templates']))
            assert state['expanded'] and state['shown'] and state['counts']==want and state['extra']<=1
        if all('AM8~RM8' in tables.get(sp,{}).get('pairs',{}) for sp in ('test','confirm')):
            cli('goto',root+'/leaderboard/?view=file-search&sample=test#fsAddressReview')
            details=ev("""() => {
                const box=document.getElementById('fsAddressReview');
                return {open:box.open,rows:box.querySelectorAll('tbody tr').length,
                         overflow:document.documentElement.scrollWidth-innerWidth};
            }""")
            assert details['open'] and details['rows']==6 and details['overflow']<=1
        if 'source_audit' in obj['inputs']:
            cli('goto',root+'/leaderboard/?view=file-search&sample=test#fsNativeFlow')
            assert ev('() => document.getElementById("fsNativeFlow").open')
            assert ev('() => document.getElementById("fsPairedCases").querySelectorAll(".fsCards>div").length')==4
            assert ev('() => document.documentElement.scrollWidth-innerWidth')<=1
        for field,anchor in [('usage','fsSpend'),('relation_audit','fsMultiHop'),('bridge','fsBridge'),('life_trace','fsLifeTrace'),('life_trace','fsReplication'),('reader_update','fsRetention')]:
            if field in obj['inputs']:
                cli('goto',root+'/leaderboard/?view=file-search&sample=test#'+anchor)
                assert ev('() => document.getElementById(location.hash.slice(1)).open')
                assert ev('() => document.documentElement.scrollWidth-innerWidth')<=1
        for p in ('main','method-guide','benchmark-guide','discussion','bad-cases'):
            cli('goto',root+'/leaderboard/?view='+p)
            assert ev('() => document.querySelector("nav .here").dataset.page')==p
            assert ev('() => !!document.getElementById("fsBoard").hidden')
    finally:cli('close')
    result=dict(hashes=hashes,samples=order,table_cells=tally//2,compared=triggers['updates'],widths=[390,1440],links=5,
                chart_points=dots,chart_views=chart_views)
    print('Verified',result['samples'],result['table_cells'],'cells on desktop/mobile',result['compared'],flush=True)
    save(folder/('ui-check.json' if save_record else 'live-check.json'),result,update=True)
if __name__=='__main__':
    import sys
    folder=Path(sys.argv[1])
    if '--live' in sys.argv:check(folder,'http://127.0.0.1:8792',False)
    else:
        with stage_server(folder) as root:check(folder,root)
