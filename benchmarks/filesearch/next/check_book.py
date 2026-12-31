"""Audit exports without using the HTML builder, rendering logic, or summary routines."""
import csv
from collections import Counter, defaultdict
import math
from pathlib import Path
from statistics import fmean
import sys

import numpy as np

from audit_costs import score_report
from ledger2 import OUT, V, Z, digest, filehash, read, save, CORE

COLUMNS = ('online','tokens','p95','withjudge_p95','search','reader','judge','memory')
SUITES = (*CORE,'meme','mab')
SAMPLES = dict(D189=189,K100=100,Y528=528)
BASENAME = 'FileSearch-fs2-y528'


def same(x, y):
    assert math.isfinite(float(x)) and abs(float(x) - float(y)) < 1e-6, (x,y)


def method(name, arm):
    if (name, arm) == ('D189', 'Auto'):
        calls = read(V/'proof/compiled.json')['rows']
        pool = {a:method(name, a) for a in ('W2','Q8')}
        rows = {k:pool[v['path']][0][k] for k,v in calls.items()}
        costs = {k:pool[v['path']][1][k] for k,v in calls.items()}
        assert all(rows[k]['reader']==v['key'] for k,v in calls.items())
        return rows, costs
    if name == 'D189' and arm in ('W2','FlexF','Flex','Q8'):
        folder = OUT/'experiments'/arm/'dev'
    else:
        batch = 'Days189' if name == 'D189' else name
        root = V/'studies'/batch
        closed = read(root/'done.json')
        folder = root/'arms'/arm
        assert digest(read(folder/'costs.json')) == closed['receipts'][arm]
        independent = V/'proof/independent'/batch
        check = read(independent/(arm+'.json'))
        assert read(independent/'checked.json')[arm] == digest(check)
        assert check['ok'] and check['lock_sha256']==closed['lock']
    def rows(stem):
        itm = read(folder/(stem+'.json'))
        assert itm['digest'] == digest(itm['rows'])
        return itm['rows']
    return rows('scores'), rows('costs')


def units(rows, panel):
    block = {}
    assert len(rows) == panel['n']
    sums = defaultdict(list)
    for x in rows:
        for part in ('search','reader','judge'):
            sums[part].append(x[part].get('calls',0))
        sums['memory'].append(x['memory'])
        for field in ('totalTokens','wall'):
            online = x['search'].get(field,0) + x['reader'].get(field,0)
            sums[field].append(online)
            sums[field+'_full'].append(online+x['judge'].get(field,0))
    last = (95*len(rows) - 1)//100
    block.update({s:sum(sums[s]) for s in ('search','reader','judge')})
    block.update(online=fmean(sums['totalTokens']),tokens=fmean(sums['totalTokens_full']),
                 p95=sorted(sums['wall'])[last],withjudge_p95=sorted(sums['wall_full'])[last],
                 memory=fmean(sums['memory']))
    for key, value in block.items():
        same(value,panel[key])
    same(panel['total'],sum(block[k] for k in ('search','reader','judge')))
    same(panel['calls'],panel['total']/len(rows))
    return [len(rows),*[block[c] for c in COLUMNS]]


def effects(first, second, scope, result):
    assert first.keys()==second.keys()
    assert result['draws']==10000 and result['unit']=='suite/history'
    rng = np.random.default_rng(20261231)
    combined = []
    signs = Counter()
    parts = []
    total = 0
    for s in (CORE if scope=='core' else (scope,)):
        groups = defaultdict(list)
        for k in sorted(first):
            a,b = first[k],second[k]
            assert (a['bank'],a['suite'],a['id']) == (b['bank'],b['suite'],b['id'])
            if a['suite']!=s:
                continue
            gap = float(a['score'])-float(b['score'])
            groups[a['bank']].append(gap)
            signs[(gap>0)-(gap<0)] += 1
        n = len(groups)
        total += n
        # Replay the exact seeded whole-history design with vectorized multiplicities.
        hist = np.array([(sum(v),len(v)) for v in groups.values()])
        draws = rng.integers(n,size=(10000,n))
        weights = np.zeros((len(draws),n),dtype=np.int32)
        np.add.at(weights,(np.arange(len(draws))[:,None],draws),1)
        samples = weights @ hist
        combined.append(samples[:,0]/samples[:,1])
        parts.append(hist[:,0].sum()/hist[:,1].sum())
        same(result['by'][s]['delta'],100*parts[-1])
    values = np.sort(sum(combined)*100/len(parts))
    ci = []
    for frac in [.025,.975]:
        q = (len(values)-1)*frac
        pos = int(q)
        ci.append(values[pos]+(values[pos+1]-values[pos])*(q-pos))
    same(result['pp'],100*fmean(parts))
    for measured,official in zip(ci,result['interval'],strict=True):
        same(measured,official)
    counts = [signs[1],signs[0],signs[-1],total]
    assert counts==[result[x] for x in ('win','tie','loss','hist')]
    return [100*fmean(parts),*ci,*counts]


def expected(state):
    table, comparisons = {}, {}
    def add(name,arm,s,score,n,c,report):
        labels = units(c,report)
        table[name,arm,s] = [labels[0],n,score,*labels[1:]]
    for name, group in state['panels'].items():
        sets = {}
        for arm, entry in group['methods'].items():
            rows, ledger = method(name,arm)
            assert rows.keys()==ledger.keys() and len(rows)==SAMPLES[name]==entry['n']
            assert digest(rows)==entry['marks'] and digest(ledger)==entry['ledger']
            rebuilt = score_report(rows)
            assert rebuilt['denominators']==entry['graded']
            assert rebuilt['scores'].keys()==entry['scores'].keys()
            same(entry['literal'],100*fmean(z['literal'] for z in rows.values() if z['suite']=='replay'))
            add(name,arm,'all','','',list(ledger.values()),entry['costs'])
            for s,v in rebuilt['scores'].items():
                same(100*v,entry['scores'][s])
                subset = [x for x in ledger.values() if x['suite']==s or s=='core' and x['suite'] in CORE]
                add(name,arm,s,100*v,rebuilt['denominators'].get(s,len(subset)),subset,entry['details'][s])
            sets[arm] = rows
        for key,e in group['effects'].items():
            a,b = key.split('-')
            assert set(e)=={'core',*CORE}
            for s,c in e.items():
                comparisons[name,a,b,s] = effects(sets[a],sets[b],s,c)
    if 'public' in state:
        ref = read(V/'proof/upstream.json')
        given = ref.pop('rows')
        assert state['public']==ref and digest(given)==ref['digest']
        assert len(given)==400 and sum(v['N'] for v in ref['summary'].values())==5032
        for s,v in ref['summary'].items():
            group = [q['score'] for q in given.values() if q['suite']==s]
            assert len(group)==v['n']==80
            same(fmean(group),v['matched'])
            for scope,n in [('matched','n'),('full','N')]:
                table['AMB-'+scope,'Hindsight',s] = ['',v[n],v[scope]*100]+['']*8
    if 'z' in state:
        z = state['z']
        assert z==read(V/'proof/rollup/Z200.json')
        l, cl = method('ZFiles','W2std')
        r, cr = method('ZArchive','HReplay')
        assert r.keys()<=l.keys() and len(r)==z['prompts']['pairs']
        assert all(t['suite']!='replay' for t in r.values())
        for s,info in z['suites'].items():
            prev = {k:v for k,v in l.items() if v['suite']==s}
            sub = {k:v for k,v in r.items() if v['suite']==s}
            assert len(prev)==info['total']==40 and len(sub)==info['n']
            def score(items):
                return 100*fmean(z['score'] for z in items)
            same(score(prev.values()),info['file_all'])
            add('Z200','W2std',s,info['file_all'],40,[cl[k] for k in prev],info['full_cost'])
            if not sub:
                continue
            file = {k:prev[k] for k in sub}
            for label,title,q,c in [('file','W2std',file,cl),('archive','HReplay',sub,cr)]:
                same(score(q.values()),info[label])
                add('Z-pair',title,s,info[label],len(sub),[c[k] for k in sub],info['reader'][label])
            comparisons['Z-pair','W2std','HReplay',s] = effects(file,sub,s,info['pair'])
    return table, comparisons


def verify(kind):
    assert kind in ('stage','pilot')
    base = Z/kind
    meta = read(base/'stage.json')
    assert all(filehash(base/'leaderboard'/k)==h for k,h in meta['proposed'].items())
    notes = base/'Notes'
    found = {p.name:filehash(p) for p in notes.iterdir()}
    assert found==meta['note_hashes'] and len(found)==4
    sums = (notes/(BASENAME+'.sha256')).read_text().splitlines()
    assert len(sums)==3
    assert {s.split()[1]:s.split()[0] for s in sums}=={k:v for k,v in found.items() if not k.endswith('.sha256')}
    for f in [base/'fragment.html',*notes.iterdir()]:
        body = f.read_text().lower()
        assert not any(term in body for term in ('/users/','file:///','bearer ','openai_','api_key',
            'raw/request','"query_id":','"query":','"answer":"','"threadid":','"user":','"bank":','"attempts":[')), f
    state = read(notes/(BASENAME+'.json'))
    assert state['preview']==(kind=='pilot')==meta['preview']
    assert set(state['panels'])==set(SAMPLES)-({'Y528'} if state['preview'] else set())
    stats, comparisons = expected(state)
    checked = 0
    for ext, columns, expected_rows in [('.csv',3,stats),('-pairs.csv',4,comparisons)]:
        with (notes/(BASENAME+ext)).open(encoding='utf-8-sig',newline='') as src:
            it = csv.reader(src)
            header = next(it)
            seen = set()
            for line in it:
                key = tuple(line[:columns])
                assert key not in seen and len(line)==len(header) and line[-1]
                if columns==4:
                    assert (line[-1]=='primary')==(key==('Y528','Ask','W2','core'))
                seen.add(key)
                for x, y in zip(line[columns:-1],expected_rows[key],strict=True):
                    if y=='':
                        assert x==''
                    else:
                        same(x,y)
                        checked += 1
            assert seen==expected_rows.keys()
    result = dict(hashes=meta['proposed'],notes=found,measurements=checked,rows=len(stats),
                  comparisons=len(comparisons),program=filehash(Path(__file__)))
    save(base/'verified.json',result,update=True)
    print(kind,checked,'verified numeric cells',len(stats),'rows',len(comparisons),'comparisons')


if __name__=='__main__':
    assert __debug__
    verify(sys.argv[1])
