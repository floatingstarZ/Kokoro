"""Bound the sensitivity of the published scores to terminal service failures. No imputation in scores."""
from collections import Counter
from html import escape
from fsdata import read,filehash,digest,OUT,CORE
from grade import outputs
from results import parts,profile


def under_review(arm,part):
    """Authenticate each failed inference and each failed judgment against its original receipt."""
    from incident_score import failures, SUPPLEMENT, RECEIPT
    f=outputs(arm,part)
    scores=profile(arm,part)
    bad={k:v for k,v in scores.items() if v.get('invalid')}
    if not bad:
        return {},{}
    assert part=='test'
    failures1=failures()
    if arm=='Spec':
        from spec_transport import CHECKPOINT,SUPPLEMENT as TRANSPORT,unavailable
        fmeta=f/'spec-transport.json'
        meta=read(fmeta)
        assert meta['checkpoint']==CHECKPOINT and meta['code']==filehash(TRANSPORT)
        assert unavailable()==meta['unanswered']
        inference=meta['unanswered']
        judge=meta['missing_judgments']
    else:
        fmeta=f/'technical.json'
        meta=read(fmeta)
        assert meta['checkpoint']==RECEIPT and meta['code']==filehash(SUPPLEMENT)
        judge=meta['exhausted'];inference={}
    assert filehash(fmeta)==read(f/'audit.json')['technical']
    assert set(bad)==set(inference)|set(judge) and not set(inference)&set(judge)
    events={}
    for k,v in bad.items():
        assert v['score']==0 or (v['suite']=='meme' and v['phase']=='before' and v['score'] is None)
        j=read(f/'judgments'/(k+'.json'))
        if k in inference:
            ref=inference[k]; assert v['failed_inference']==ref['key']==j['unanswered']
            assert not j['out'] and not j['calls'] and v['failed_stage']==ref['stage']
            stage=ref['stage'];keys=[ref['key']]
            best=1.0
        else:
            refs=judge[k]
            assert v['failed_judge']==refs==j['failed'] and not (j['out'].keys()&refs.keys())
            assert all(failures1[c]['uid']==k and failures1[c]['part']==p for p,c in refs.items())
            stage='judge';keys=list(refs.values())
            if v['suite']=='beam':
                grades=[x['score'] for x in j['out'].values()]
                best=(sum(grades)+len(refs))/(len(grades)+len(refs))
            else:
                assert v['suite']=='meme'
                best=1.
        events[k]=dict(stage=stage,keys=keys,suite=v['suite'],best=best)
    mem={k:v for k,v in read(f/'meme.json')['rows'].items() if v.get('invalid')}
    for q,gate in mem.items():
        x=scores['meme__'+q]
        assert x['score']==0 and not gate['correct']
        assert x.get('invalid') or x.get('missing_gate')
        assert ('meme__'+q in bad and gate['after_pass'] is None) or (
            gate['before_id'] and 'meme__'+gate['before_id'] in bad and gate['before_pass'] is None)
    return events,mem


def included(t):
    sp=t['split']
    if sp=='dev':
        return {}
    from incident_score import SUPPLEMENT,RECEIPT
    groups={}
    for n in t['groups']['main']:
        if n=='native':
            continue
        row=t['methods'][n]
        usage=row['costs']['all']
        attempts_failed=sum(usage[s].get('failures',0) for s in ('search','reader','judge'))
        if not attempts_failed and not row['invalids']:
            continue
        events={};mem={}
        for p in parts(sp):
            losses,gates=under_review(n,p)
            events.update(losses);mem.update(gates)
        assert len(events)==row['invalids']
        counts=Counter(z['stage'] for z in events.values())
        core=sum(z['best']/row['denominators'][z['suite']]/len(CORE)
                 for z in events.values() if z['suite'] in CORE)
        extra=sum(int(g['after_pass'] is not False and g['before_pass'] is not False)
                  /row['meme'][g['task']][1]/6 for g in mem.values())
        groups[n]=dict(n=row['rows'],invalid=len(events),attempts_failed=attempts_failed,
                       stages=counts,core_max=core,meme_max=extra,meme_affected=len(mem),
                       keys=sorted(k for e in events.values() for k in e['keys']))
    if not groups:
        return {}
    doc=read(SUPPLEMENT)
    out=dict(groups=groups,checkpoint=RECEIPT,supplement=filehash(SUPPLEMENT),digest=doc['digest'],at=doc['at'])
    if 'Spec' in groups and groups['Spec']['invalid']:
        from spec_transport import CHECKPOINT,SUPPLEMENT as TRANSPORT
        d=read(TRANSPORT)
        assert digest(d['details'])==d['digest'] and d['details']['checkpoint']==CHECKPOINT
        out['transport']=dict(checkpoint=CHECKPOINT,supplement=filehash(TRANSPORT),digest=d['digest'],at=d['at'])
    return out


def notice(t):
    z=t.get('technical')
    if not z:return ''
    lines=''
    for n,g in z['groups'].items():
        stages=' / '.join(str(g['stages'].get(k,0)) for k in ('search','reader','judge'))
        lines+=f'''<tr><th>{escape(n)}</th><td>{g["n"]-g["invalid"]} / {g["n"]}</td>
<td>{g["attempts_failed"]}</td><td>{stages}</td><td>+{100*g["core_max"]:.3f}</td><td>+{100*g["meme_max"]:.3f}</td></tr>'''
    info=''
    if any(g['invalid'] for g in z['groups'].values()):
        info=f'''<p>两次连接中断影响了不同环节。先有一条 BEAM 细则和一条 MEME 后测缺判，后有 Spec 的六题检索、一题作答未完成。这些请求各用完一次初试和一次技术补试。相同请求跨方法复用，失败次数不能跨行相加。原始作答、失败帧和成功细则都已保留。没有作答的题未发判分请求。</p>
<p class="fsSub">正式成绩按原约定保留分母，无效题记零。MEME 前测只参与门控。上界把缺失部分全部视作成功，保留已知判分和配对结果，单位为百分点。技术失败不表示答错或拒答。主比较 Lite8 和 F8 没有这两批缺失。第一次补充摘要 <code>{z['digest'][:14]}</code>。'''
        if z.get('transport'):
            info+=f"""第二次补充摘要 <code>{z['transport']['digest'][:14]}</code>。"""
        info+='</p>'
    return f'''<details class="fsBox" id="fsFailures-{t['split']}"><summary>服务中断 · 哪些结果缺失，最多影响多少分？</summary>{info}
<div class="fsX" role="region" tabindex="0" aria-label="技术无效与得分上界"><table>
<thead><tr><th>涉及的方法</th><th>有效记录</th><th>失败尝试</th><th>最终无效<small>搜索 / 作答 / 判分</small></th><th>五套最大增量</th><th>MEME 最大增量</th></tr></thead>
<tbody>{lines}</tbody></table></div>
<p class="fsSub">只列出有失败尝试的方法。每行按单独执行计，包含补试后恢复的请求。token 只含已知用量，分差区间不模拟服务故障。</p></details>'''
