"""Reconcile actual work once per exact request across the formal trial arms. Aggregate output only."""
from collections import Counter
from html import escape
from pathlib import Path
from campaign import steps
from fsdata import OUT,digest,filehash,read
from reconcile import entries


def names(tabs):
    wanted={(sp,n) for sp in ('test','confirm') if sp in tabs for n in tabs[sp]['main'] if n!='native'}
    order=list(steps([]))
    assert wanted and set(order[:len(wanted)])==wanted
    return order[:len(wanted)]


def choose(samples):
    if 'test' not in samples:
        return None
    wanted=names(samples)
    full=wanted==list(steps([]))
    found=[]
    for p in sorted((OUT/'proof').glob('weekly-*.json')):
        z=read(p)
        assert 'weekly-'+digest(z)[:16]==p.stem
        if len(z['trials'])!=len(wanted) or full!=z['final']:
            continue
        assert [(r['split'],r['arm']) for r in z['trials']]==wanted
        found.append(p)
    assert len(found)==1,'Use reconcile.py [--final] --save for the verified campaign prefix'
    return found[0].name


def numbers(record):
    metrics=('unique_dependencies','unseen_dependencies','checks','attempts','search','reader','judge',
             'success','fail','without_usage','recorded_tokens')
    result=Counter({k:0 for k in metrics})
    actual=record['actual']
    result.update({k:record[k] for k in metrics[:2]},checks=len(record['polls']))
    result.update(actual)
    assert set(result)==set(metrics)
    assert result['attempts']==sum(result[k] for k in ('search','reader','judge'))
    assert result['attempts']==result['success']+result['fail']==sum(x['attempts'] for x in record['polls'])
    assert result['unique_dependencies']>=result['unseen_dependencies']
    assert 0<=result['without_usage']<=result['fail']
    return dict(result)


def usage(recipe,lock):
    name=recipe.get('usage')
    if not name:
        return None
    assert Path(name).name==name
    proof=OUT/'proof'/name
    z=read(proof)
    assert name=='weekly-'+digest(z)[:16]+'.json' and z['freeze']['key']==lock
    assert z['stop']==20 and all(0<=int(k)<8 for k in z['attempts_by_slot'])
    wanted=names(recipe['samples'])
    assert [(r['split'],r['arm']) for r in z['trials']]==wanted
    assert z['final']==(wanted==list(steps([])))
    covered=set()
    records=[]
    total=Counter()
    for r in z['trials']:
        sp,n=r['split'],r['arm']
        req=entries(OUT/'experiments'/n/sp)
        assert digest(sorted(req))==r['receipts']
        assert len(req)==r['unique_dependencies'] and len(req-covered)==r['unseen_dependencies']
        covered.update(req)
        values=numbers(r)
        total.update(values)
        records.append(dict(arm=n,split=sp,**values))
    assert len(covered)==total['unseen_dependencies']
    assert total['attempts']==sum(z['attempts_by_slot'].values())
    assert all(total[k]==v for k,v in z['total'].items())
    return dict(proof=filehash(proof),frozen=z['freeze']['at'],complete=z['final'],trials=records,totals=dict(total))


def panel(data):
    if not data:
        return ''
    stats=data['totals']
    label='正式评估' if data['complete'] else '本页已核验的正式组'
    def row(n,item):
        reuse=item['unique_dependencies']-item['unseen_dependencies']
        cells=[item['unique_dependencies'],reuse,item['search'],item['reader'],item['judge'],
               item['attempts'],item['fail'],item['recorded_tokens']]
        return '<tr><th>'+escape(n)+'</th>'+''.join(f'<td>{x:,}</td>' for x in cells)+'</tr>'
    items=''
    for trial in data['trials']:
        stage='留出' if trial['split']=='test' else '追加'
        items+=row(stage+' · '+trial['arm'],trial)
    return f'''<details id="fsSpend" class="fsBox"><summary>{label}实际新增了多少模型调用？</summary>
<p>{len(data["trials"])} 组方法与样本共需 {stats['unique_dependencies']:,} 份组内去重的请求。跨组共用后有 {stats['unseen_dependencies']:,} 个不同请求。实发 {stats['attempts']:,} 次，成功 {stats['success']:,} 次，已知用量 {stats['recorded_tokens']:,} token，另有 {stats['without_usage']} 次失败没有用量回执。</p>
<div class="fsX" role="region" tabindex="0" aria-label="逐组新增的请求和实际 token"><table>
<thead><tr><th>按执行顺序</th><th>依赖数</th><th>跨组复用</th><th>实发检索</th><th>实发作答</th><th>实发判分</th><th>尝试合计</th><th>失败尝试</th><th>已知 token</th></tr></thead>
<tbody>{items}</tbody><tfoot>{row('总计',stats)}</tfoot></table></div>
<p class="fsSub">同一历史前缀、题目、模型、请求和输出要求完全相同才共用。实发数包含技术补试。复用所有请求的组也需本地检索和校验，若独立部署仍需承担各自用量。只统计冻结后这批文件实验，不含开发、外部对照和建库。Mini900 是留出与开发的汇总，不重复计费。冻结于 {escape(data['frozen'])}。核对摘要 <code>{data['proof'][:16]}</code>。</p></details>'''
