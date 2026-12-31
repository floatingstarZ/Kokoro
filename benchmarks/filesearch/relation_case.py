"""Post-score audit of all three held-out multi-hop cases and the sole MAB score change.

The statements below locate material in already released synthetic cases, not a predictor.
"""
from collections import Counter
from html import escape as h
from statistics import fmean
from fsdata import OUT,SRC,read,save,digest,filehash
from grade import keys_for,outputs
from compare import index,ledger
from case_cli import inspect
from library import area,linkpath
from retrieve import connect,table

ARMS=('Lite8','F8','Flex')
FORMAT='mab__3913d38500864326ad589fb3fdb6ebf1'
CAR='mab__0969e743c7b2d410bbefe8872530ea3d'
BOOK='mab__776cb2d057197e0bcbb229a4f108c0e5'
BAND='mab__f707a52da37027287d225b3110f4c655'
PATH=OUT/'analysis'/'mab-source-check.json'
CUES={
    CAR:([(600,'2255. The company that produced Chevrolet Chevelle is General Motors.'),
          (1995,'7530. The company that produced Chevrolet Chevelle is Peugeot.')],
         [(2701,'10120. The chief executive officer of Peugeot is Jean-Philippe Imparato.'),
          (3155,'11881. The chief executive officer of Peugeot is David Potts.')]),
    BAND:([(4638,'17419. The type of music that Dave Matthews Band plays is rock music.')],
          [(3181,'11985. rock music was created in the country of United States of America.'),
           (4882,'18262. rock music was created in the country of Spain.')]),
    BOOK:([(3009,'11280. Valmiki is famous for Ramayana.'),
           (3058,'11460. Valmiki is famous for Life and Fate.')],
          [(1597,'6086. Ramayana was written in the language of Sanskrit.'),
           (3318,'12454. Ramayana was written in the language of English.')]),
}


def build():
    import re,string
    def clean(v):
        return ' '.join(re.sub(r'\b(a|an|the)\b',' ',v.lower().translate(str.maketrans('','',string.punctuation))).split())
    results={n:ledger(n,'test') for n in ARMS}
    targets={k:v for k,v in results['Lite8'].items() if v['suite']=='mab'}
    assert len(targets)==42
    assert {k for k,v in targets.items() if v['source']=='factconsolidation_mh_262k'}==CUES.keys()
    assert {k for k,v in targets.items() if v['score']!=results['F8'][k]['score']}=={FORMAT}
    assert targets[FORMAT]['source']=='ruler_qa2_421K'
    ix=index('test')
    keys=keys_for([ix[k] for k in targets])
    r=ix[CAR]
    assert len({ix[k]['prefix'] for k in CUES})==1
    db,meta=connect(r)
    try:src=table(db)
    finally:db.close()
    ref=read(linkpath(r))
    assert meta['prefix']==ref['prefix']==r['prefix']
    docs=[]
    for n,expected in enumerate(ref['source_files'],1):
        p=area(r)/'files'/f'S{n:05d}.json'
        assert filehash(p)==expected
        docs.append(read(p)['source'])
    raw=' '.join(' '.join(docs).lower().split())
    assert raw.count('life and fate')==1 and raw.count('ramayana')==3
    checks={}
    for uid,(start,follow) in CUES.items():
        for address,phrase in start+follow:
            assert phrase in src[address]['body'] and phrase in docs[src[address]['f']-1]
        assert len(keys[uid]['gold'])==1 and keys[uid]['gold'][0] in follow[-1][1]
        check={}
        for arm in ARMS:
            a,z,ctx,j,_,calls=inspect(outputs(arm,'test'),uid)
            tr=ctx['trace']
            assert not a['calls'] and not j['calls'] and len(calls)==1
            assert all(text in ctx['body'] and i in tr['ids'] for i,text in start)
            assert not any(text in ctx['body'] or i in tr['ids'] for i,text in follow)
            assert z['score']==0
            check[arm]=dict(answer=a['answer'],reader=a['key'],path=tr.get('gate',{}).get('path',arm),
                            context=a['context'],shown=[i for i,_ in start],missing=[i for i,_ in follow])
            if arm=='Lite8':
                assert check[arm]['path']=='F8'
                if uid==CAR:
                    assert tr['ranking'][:2]==[1995,600] and tr['ids'].index(1995)==31
                    assert not {2701,3155}.intersection(tr['ranking'])
        checks[uid]=dict(arms=check,prefix=ix[uid]['prefix'],gold=keys[uid]['gold'])
    names=['Max Martin','Savan Kotecha','Ilya Salmanzadeh']
    ref=keys[FORMAT]['gold']
    assert ref==[', '.join(names[:2])+' and '+names[2]]
    changed={}
    for arm in ('Lite8','F8'):
        a,z,c,j,_,deps=inspect(outputs(arm,'test'),FORMAT)
        text=a['answer']
        assert not j['calls'] and all(k in text for k in names)
        assert z['score']==int(clean(ref[0]) in clean(text))==(arm=='F8')
        assert all(name in c['body'] for name in names)
        changed[arm]=dict(answer=text,score=z['score'],reader=a['key'],context=a['context'],search=len(a['calls']))
    assert changed['Lite8']['search']==3 and changed['F8']['search']==0
    assert [v.partition('. ')[2] for v in changed['Lite8']['answer'].splitlines()]==names
    counts=Counter(v['source'] for v in targets.values())
    assert len(counts)==14 and set(counts.values())=={3}
    record=dict(sources=digest(CUES),program=filehash(SRC/'relation_case.py'),docs=len(docs),
                ledgers={n:digest(z) for n,z in results.items()},traces=checks,format=changed)
    save(PATH,record)
    print('MAB multi-hop',len(checks),'exact format difference',len(changed),'receipt',digest(record))


def data(t):
    rec=read(PATH)
    assert digest(CUES)==rec['sources'] and rec['program']==filehash(SRC/'relation_case.py')
    for n,key in rec['ledgers'].items():
        assert t['methods'][n]['ledger']==key
    diff=t['pairs']['Lite8~F8']['mab']['delta']
    assert abs(diff+1/(4*4*3))<1e-10
    return dict(sha=filehash(PATH),prefix=rec['traces'][CAR]['prefix'],delta=diff,docs=rec['docs'],
                readers={k.split('__')[1][:8]:z['arms']['Lite8']['reader'] for k,z in rec['traces'].items()},
                format_readers={n:r['reader'] for n,r in rec['format'].items()})


def card(z):
    if not z:return ''
    rec=read(PATH)
    assert filehash(PATH)==z['sha']
    diff=rec['format']
    shown=''
    for key,title in ((CAR,'车型与公司负责人'),(BAND,'乐队与曲风起源'),(BOOK,'作者与作品语言')):
        fact=rec['traces'][key]
        items=''.join(f'<li>{h(n)}　{h(v["answer"])}</li>' for n,v in fact['arms'].items())
        shown+=f'<h4>{title}　<code>{key[5:13]}</code></h4><ul>{items}</ul>'
    return f'''<details class="fsBox" id="fsMultiHop"><summary>MemoryAgentBench · 找到了公司，接下来该搜谁？</summary>
<p>留出的三道多跳冲突题共用一份合成档案。规则要求同一关系冲突时采用序号更大的记录。下述人名和公司关系仅在题内成立。Lite8、F8、Flex 三组都拿到了第一步的原文，三组都没有第二步的对应记录，也没有发起模型补查。每题三组均为零分。</p>
<div class="fsCards"><div><h3>先按车型查公司</h3><pre>Chevrolet Chevelle
          │
          ├─  2255　General Motors　@600
          └─  7530　Peugeot　　　  @1995
                         │
                  接下来查 Peugeot
                         │
              ┌──────────┴──────────┐
            10120                 11881
       旧负责人 @2701       David Potts @3155</pre>
<p>Lite8 的前两名正是 @1995 和 @600。两条负责人记录没有进入初搜排名。若只给初搜结果更多展示空间，缺的两条仍不在。可以试着让程序从保留的较新关系中提取 Peugeot，再按实体补查。图下半段是事后查原文找到的，实际未执行。</p></div>
<div><h3>相同的多跳标签，失败原因不完全一样</h3>
<p>乐队题的 @4638 说明曲风。两条来源国记录在 @3181 和 @4882，较新的写着西班牙。Flex 答了美国，交给它的证据里没有这两条记录。</p>
<p>作品题的 @3009、@3058 对应两部不同的作品。较新的作品名在 {z['docs']} 份源文件中按完整词串只出现一次。题目标注的语言能沿较旧的作品追到 @3318。先记为证据有歧义，不能确信补查较新作品就能得分。</p>
<details><summary>三道题的实际输出</summary>{shown}</details></div></div>
<h3>另一个失分来自答案格式</h3>
<p>在 42 问的留出样本中，Lite8 对 F8 的 MAB 分差为 {100*z['delta']:.2f} 分。两组仅一道题的严格得分不同。该题两组都看到并答出了全部三个人名。计分器去掉标点和冠词后检查参考字符串是否连续出现，编号和连接词仍会影响命中。</p>
<div class="fsCards"><div><h4>Lite8 · 0 分</h4><pre>{h(diff['Lite8']['answer'])}</pre></div>
<div><h4>F8 · 1 分</h4><pre>{h(diff['F8']['answer'])}</pre></div></div>
<p class="fsSub">单题权重为 1 / 4 个能力 × 1 / 4 个来源 × 1 / 3 道题。保留原计分。该样本不能证明选行降低了事实召回。上述诊断均在判分后进行。</p></details>'''


if __name__=='__main__':build()
