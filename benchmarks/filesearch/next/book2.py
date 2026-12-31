"""Build an offline dashboard from aggregate, independently audited measurements."""
from chapters2 import *
from argparse import ArgumentParser
from html import escape
from attach import version,write_static,once,BOARD,ARCHIVE,versions
from pathlib import Path
import re,os
from urllib.parse import urlencode

def proof(name):return read(V/'proof'/name)
def aggregate(preview):
    if preview:
        data=dict(panels={k:proof('rollup/'+k+'.json') for k in HEADS if k!='Y528'},
                  attribution=compact(DEV+('K100',)),
                  timing={'Unread45':{k:v for k,v in proof('timing-Unread45.json').items() if k!='milliseconds'}})
    else:
        data=proof('rollup/report.json')
        assert data['primary']=='Ask' and not data['promotion']['passed']
        assert set(data['panels'])==set(HEADS)
    data['traffic']={k:proof('rollup/'+k+'-traffic.json') for k in data['panels']}
    data['preview']=preview
    for panel in data['panels'].values():
        assert all(abs(v['literal']-v['scores']['replay'])<1e-9 for v in panel['methods'].values())
    data['supply']={}
    for k in (['K100'] if preview else ['K100','Y528']):
        trace=proof('source-'+k+'.json')
        assert digest(trace['rows'])==trace['report']['digest']
        data['supply'][k]=trace['report']
    data['development_examples']=proof('rollup/dev-samples.json')
    data['deferral']={k:proof('deferral/'+k+'.json') for k in
                      (['Days189'] if preview else ['Days189','Y528'])}
    data['gaps']={}
    for k in data['deferral']:
        trial=proof('deferral/'+k+'-overlap.json')
        assert digest(trial['rows'])==trial['summary']['check']
        data['gaps'][k]=trial['summary']
    data['session']={}
    for k in (['Days189'] if preview else ['Days189','Y528']):
        study=proof('session/'+k+'.json')
        assert digest(study['records'])==study['summary']['digest']
        data['session'][k]=study['summary']
    data['navigation']={}
    for k in (['dev'] if preview else ['dev','Y528']):
        measure=proof('navigation/'+k+'/report.json')
        assert measure['lock']==digest(proof('navigation/weights.json'))
        assert proof('navigation/'+k+'/checked.json')['receipt']==digest(measure)
        data['navigation'][k]=measure
    data['postings']={}
    for k in (['dev'] if preview else ['dev','Y528']):
        audit=proof('merges-'+k+'.json')
        trial=proof('postings-'+k+'.json')
        assert trial['summary']['all']['n']==audit['questions']
        assert trial['proofs'].keys()==audit['rows'].keys()
        for i,item in trial['proofs'].items():
            ref=audit['rows'][i]
            assert ref['submitted']==item['verified']
            assert [v['order'] for v in ref['steps']]==[v[0] for v in item['merges']]
        data['postings'][k]=dict(summary=trial['summary'],verified=trial['signature'],merges=audit['merges'],
            middle=audit['different_middle'],net_positive=sum(d['net_ms']>0 for d in trial['views'].values()))
    data['reuse']={k:proof('reuse-'+k+'.json')['summary'] for k in (['dev'] if preview else ['dev','Y528'])}
    a=proof('action-result.json')
    data['rule']=dict(base=a['main']['base']['score'],validation=a['main']['validation']['score'],
                      life=a['delta']['life'],beam=a['delta']['beam'],choices=len(a['main']['offers']),proof=digest(a))
    assert a['decline'] and a['main']['n']==1
    checks=proof('cutoff-'+('dev' if preview else 'all')+'.json')['summary']
    data['cutoff']=checks['groups']
    if preview:del data['cutoff']['all']
    assert data['cutoff']['D189']['upstream_hit']==16
    if not preview:
        data['examples']=proof('rollup/samples.json')['cases']
        window=read(V/'decisions/reports/Window45.json')
        assert window['seal']==digest(read(V/'decisions/studies/Window45/done.json'))
        assert not any(window['promotion'].values())
        data['window']=window
        mode='all' if (V/'proof/z-complete.json').exists() else 'y'
        audit=proof('admission-'+mode+'.json')
        data['cap_check']={k:audit[k] for k in ('attempts','lanes','readings')}
        if (V/'proof/z-complete.json').exists():
            data['z']=proof('rollup/Z200.json')
            size=proof('rollup/z-length.json')
            assert size['source']==digest(data['z'])
            data['length']=size['groups']
        sensitivity_check=proof('rollup/sensitivity.json')
        bounds_check=proof('rollup/selection-bounds.json')
        assert sensitivity_check['source']==bounds_check['source']==data['panels']['Y528']['source']
        assert len(sensitivity_check['pairs'])==10 and min(x['holm'] for x in sensitivity_check['pairs'].values())>.05
        data['sensitivity']=sensitivity_check
        data['bounds']=bounds_check['bounds']
        blind=(Z/'failures/date-transfer/RESULTS.md').read_text()
        for row in ('|全部|dates|18/34|','|全部|eventdates|24/34|','|181/208|','|194/233|'):
            assert row in blind
        peer=read(Z/'cost/prefix/counts.json')
        assert peer['ok'] and peer['exact_characters']['512']==dict(eligible=29,upstream=16,file_W2=0)
        data['date_transfer']=dict(n=48,all_evidence=[18,24],possible=34,unrelated=[181,194],
                                   source=filehash(Z/'failures/date-transfer/RESULTS.md'))
        data['peer_prefix']=dict(n=29,complete_512=16,w2=0,summary=filehash(Z/'cost/prefix/counts.json'))
    return data
def objective(data):
    if data['preview']:return '<p class="fsSub">内部版仅检查选拔与开发界面。</p>'
    rec=data['panels']['Y528'];d=rec['effects']['Ask-W2']['core']
    b=rec['methods']['W2'];i=rec['methods']['Index']
    lower=100*(1-i['costs']['tokens']/b['costs']['tokens'])
    steps='、'.join(sign(data['panels'][t]['effects']['Index-W2']['core']['pp']) for t in ('D189','K100','Y528'))
    l,h=d['interval']
    result='Ask 在这一批高于 W2' if l>0 else 'W2 在这一批高于 Ask' if h<0 else '这批证据不足以确认 Ask 与 W2 存在稳定差异'
    x=rec['effects']['Ask-Index']['core']
    return ('<div class="fsStory"><b>'+result+'。</b> '
        +f'在相同目录上单独打开主动搜索，核心均分变化 {delta(x["pp"])} 分，95% 区间 {ci(x)}。'
        +f'<p>Index 全部 {i["n"]} 题平均总 token 比 W2 少 {lower:.1f}%。相对 W2 的核心分差在开发、选拔、验收依次为 {steps}。方向反转，保留为待复验方案。</p></div>')
def headline(data):
    names=[k for k in ORDERED if k in data['panels']]
    header='<div class="r2"><div class="fsTop"><div><h1>文件记忆 · 通用搜索实验</h1>'
    header+='<p>KoKoRo · Codex Agent + Memory　/　第二轮　/　<time>2026-12-31</time></p></div><div class="fsControls">'
    header+='<a href="?view=file-search&amp;sample=test">第一轮 · 711 题</a><button type="button" id="r2-version">版本记录</button><button type="button" id="r2-print">打印</button>'
    header+=f'<a download href="/Notes/FileSearch-{TAG}.csv">下载成绩 CSV</a></div></div>'
    head=header+'<div class="fsSampleBar"><div class="fsSamples" role="navigation" aria-label="研究阶段">'
    for k in names:head+=f'<a data-r2-tab="{k}" href="?view=file-search&amp;study=v2&amp;panel={k}">{HEADS[k]}<small>{k}</small></a>'
    head+='</div><div class="fsJump" role="navigation" aria-label="研究细目">'
    for code,name in [('diff','同题得失'),('fees','成本'),('action','搜索触发'),('support','原文定位')]:
        if code=='support' and not data['supply']:continue
        head+=f'<a data-r2-jump="{code}" href="#r2-{code}-{names[0]}">{name}</a>'
    for code,name in [('methods','机制'),('research','选拔'),('rank','排序'),('speed','提速'),('defer','补查'),('session','轨迹'),('trace','七路实例'),('cases','案例'),('boundary','时点核查'),('standard','同一 Reader'),('public','公开参照')]:
        if code!='standard' or data.get('z'):head+=f'<a href="#r2-{code}">{name}</a>'
    head+='</div></div>'
    if not data['preview']:
        head=once(head,'<a href="#r2-methods">','<a href="#r2-window">自主选路</a><a href="#r2-bounds">选择上限</a><a href="#r2-sensitivity">多组复核</a><a href="#r2-methods">')
    for i,n in enumerate(names):
        pane=panel_html(n,data,i==0)
        if n=='Y528':
            end=lead(n,data['panels'][n])
            pane=once(pane,end,end+objective(data))
        head+=pane
    return head
def markup(p):
    base='/Notes/FileSearch-'+TAG
    html=(headline(p)+bounds(p)+window_check(p)+sensitivity(p)+mechanics()+actions(p)+navigation_result(p)+speed(p)+deferral(p)+session_budget(p)+detailed_cases(p)+cases_html(p)+cutoffs(p)+standard(p)+volume(p)+public_protocols()+footnotes(p)+
          f'<div class="fsControls"><a download href="{base}.json">汇总数据 JSON</a>'+
          f'<a download href="{base}.sha256">文件校验</a><a download href="{base}-pairs.csv">配对结果 CSV</a></div></div>')
    assert not any(z in html for z in ['/Users/','OPENAI_','<script','request.json','response.json','api_key=','Bearer '])
    return '<template id="fsV2Template">\n'+html+'\n</template>'
def tables(p):
    data=io.StringIO(newline='');out=csv.writer(data)
    out.writerow(['panel','method','scope','n_cost','n_score','score_pct','online_tokens_per_query','tokens_including_judge_per_query','online_p95_s',
                  'p95_including_judge_s','search_calls','reader_calls','judge_calls','memory_cl100k_per_query','evidence'])
    pairs=io.StringIO(newline='');report=csv.writer(pairs)
    report.writerow(['panel','left','right','scope','delta_pp','lo95_pp','hi95_pp','wins','ties','losses','histories','comparison'])
    def record(panel,a,b,s,t,kind):
        report.writerow([panel,a,b,s,t['pp'],*t['interval'],t['win'],t['tie'],t['loss'],t['hist'],kind])
    def raw(panel,arm,group,n,value,cost,kind):
        out.writerow([panel,arm,group,cost['n'],n,value,*[cost[k] for k in ('online','tokens','p95','withjudge_p95','search','reader','judge','memory')],kind])
    for name in ORDERED:
        if name not in p['panels']:continue
        panel=p['panels'][name]
        for a in ORDER:
            if a not in panel['methods']:continue
            x=panel['methods'][a]
            label='development action replay' if a=='Auto' and name=='D189' else 'local logical'
            raw(name,a,'all','','',x['costs'],label)
            for k in ('core',*SUITES):
                if k not in x['scores']:continue
                raw(name,a,k,x['graded'].get(k,x['details'][k]['n']),x['scores'][k],x['details'][k],label)
        for key,items in panel['effects'].items():
            for s,t in items.items():
                record(name,*key.split('-'),s,t,'primary' if (name,key,s)==('Y528','Ask-W2','core') else 'diagnostic')
    if p.get('public'):
        v=p['public']
        for name,key in [('matched','n'),('full','N')]:
            for s in CORE:
                b=v['summary'][s]
                out.writerow(['AMB-'+name,'Hindsight',s,'',b[key],100*b[name]]+['']*8+['external, different protocol, cutoff risk in PersonaMem'])
    if p.get('z'):
        for s,v in p['z']['suites'].items():
            raw('Z200','W2std',s,v['total'],v['file_all'],v['full_cost'],'fresh, standard AMB prompt')
            if v['n']:
                for who,title in [('file','W2std'),('archive','HReplay')]:
                    raw('Z-pair',title,s,v['n'],v[who],v['reader'][who],'reader only, upstream ingestion and retrieval excluded' if who=='archive' else 'paired file evidence')
                record('Z-pair','W2std','HReplay',s,v['pair'],'diagnostic, delivered evidence')
    return {'.csv':data.getvalue().encode('utf-8-sig'),'-pairs.csv':pairs.getvalue().encode('utf-8-sig')}
def stage_files(data,target):
    target.mkdir(parents=True,exist_ok=True)
    notes=target/'Notes';notes.mkdir(exist_ok=True)
    stem='FileSearch-'+TAG
    assets={**tables(data),'.json':encode(data)}
    seen=[]
    for ext,blob in assets.items():
        assert not any(z in blob for z in (b'/Users/',b'OPENAI_',b'Bearer ',b'raw/request',b'"query_id":',b'"answer": "',b'"threadId"'))
        name=stem+ext
        write_static(notes/name,blob)
        seen.append(sha(blob)+'  '+name+'\n')
    write_static(notes/(stem+'.sha256'),''.join(sorted(seen)).encode())
    write_static(target/'fragment.html',markup(data).encode())
def prepare(target,apply=False):
    assert target in [Z/'stage',Z/'pilot']
    preview=target.name=='pilot'
    index,head=version();before=versions.hashes(BOARD,versions.CURRENT)
    assert head['hashes']==before,'Unarchived board edit'
    site=target/'leaderboard'
    if not apply:
        stage_files(aggregate(preview),target)
        site.mkdir(exist_ok=True)
    assets={k:(BOARD/k).read_text() for k in (*versions.CURRENT,'history.js')}
    mark='<!-- File search start -->'
    if 'id="fsV2Template"' in assets['index.html']:raise ValueError('v2 already integrated')
    body=once(assets['index.html'],mark,(target/'fragment.html').read_text()+'\n'+mark)
    link='<a href="?view=file-search&amp;study=v2" data-r2-link>第二轮 · 528 题与同题对照 →</a>'
    needle='<div class="fsControls"><button id="fsVersion"'
    assets['index.html']=once(body,needle,'<div class="fsControls">'+link+'<button id="fsVersion"')
    entry='  const source = document.getElementById("fsTemplate");'
    new='  if (new URL(location.href).searchParams.get("study") === "v2") return setupSecondStudy(root);\n'
    assets['board.js']=once(assets['board.js'],entry,new+entry)+'\n'+(N/'board2.js').read_text()
    assets['board.css']+='\n'+(N/'board2.css').read_text()
    if not apply:
        releases=site/'releases'
        if not releases.exists():releases.symlink_to(versions.RELEASES,target_is_directory=True)
        assert releases.resolve()==versions.RELEASES.resolve()
        for key,text in assets.items():write_static(site/key,text.encode())
        proposal=versions.hashes(site,versions.CURRENT)
        save(target/'stage.json',dict(base=before,version=head['version'],proposed=proposal,
             preview=preview,release=f'v{index:03d}',note_hashes={p.name:filehash(p) for p in sorted((target/'Notes').iterdir())}),update=True)
        print('staged',target.name,'base',head['version'],'new',f'v{index:03d}',digest(proposal));return
    assert target==Z/'stage' and not preview
    st=read(target/'stage.json')
    assert not st['preview'] and st['base']==before and st['version']==head['version']
    assert st['proposed']==read(target/'ui-check.json')['hashes']==versions.hashes(site,versions.CURRENT)
    assert st['proposed']==read(target/'verified.json')['hashes']
    assert all(assets[k]==(site/k).read_text() for k in assets)
    notes=target/'Notes'
    assert st['note_hashes']=={p.name:filehash(p) for p in sorted(notes.iterdir())}
    assert len(st['note_hashes'])==4
    for name in st['note_hashes']:
        assert re.fullmatch('FileSearch-'+TAG+r'(?:-pairs)?\.(?:csv|json|sha256)',name)
        dst=ARCHIVE/name
        assert not dst.exists() or st['note_hashes'][name]==filehash(dst)
    for name in st['note_hashes']:
        dst=ARCHIVE/name
        if not dst.exists():write_static(dst,(notes/name).read_bytes())
    for k in ('board.css','board.js','index.html'):
        assert filehash(BOARD/k)==before[k]
        write_static(BOARD/k,assets[k].encode())
    assert versions.hashes(BOARD,versions.CURRENT)==st['proposed']
    print('attached',st['release'],digest(st['proposed']))
if __name__=='__main__':
    p=ArgumentParser()
    p.add_argument('action',choices=('pilot','stage','apply'))
    act=p.parse_args().action
    prepare(Z/('pilot' if act=='pilot' else 'stage'),act=='apply')
