"""Offline cross-check of the published GRIFFai MEME aggregates.

Fetch the two public files described in REFERENCES.md separately. Verify data in the zip
without extracting or running any code from it. No question text is written to reports.
"""
from collections import defaultdict, Counter
import json
import math
from statistics import fmean
from zipfile import ZipFile
from fsdata import W, OUT, filehash, read, save, sha, digest

PACK = '54f59486deb24ecf82fb06e9406851a953859ab7a58d8fdf3f8de8afe41aaf81'
MANIFEST = 'a77702f415aab60d908c78d4aad781b3c9cffa50987f1d3cd8c2f67d6be2dd72'
GATED = ('Abs', 'Del', 'Cas')
TASKS = (*GATED, 'Tr', 'ER', 'Agg')


def stats(rows, meta):
    previous = {}
    grouped = defaultdict(list)
    kept = defaultdict(list)
    unknown = Counter()
    for r in rows:
        key = (r['episode_id'],r['task'],r['question'])
        assert r['pass'] in (0,1)
        assert r['task'] in TASKS and r['phase'] in ('before','after')
        grouped[r['phase']+'/'+r['task']].append(r['pass'])
        if r['task'] in GATED and r['phase']=='before':
            assert key not in previous
            previous[key]=r['pass']
    assert grouped.keys()==meta['aggregate'].keys()
    for cell,vals in grouped.items():
        pub=meta['aggregate'][cell]
        assert len(vals)==pub['total'] and sum(vals)==pub['pass']
        assert math.isclose(fmean(vals),pub['acc'],abs_tol=1e-12)
    # Sensitivity only. Retain provider labels, pair two checkpoints by exact question.
    paired=set()
    for r in rows:
        if r['phase']!='after':
            continue
        answer=r['pass']
        if r['task'] in GATED:
            key=(r['episode_id'],r['task'],r['question'])
            assert key in previous and key not in paired
            paired.add(key)
            if not previous[key] and answer:
                unknown[r['task']]+=1
            answer*=previous[key]
        kept[r['task']].append(answer)
    scores={t:dict(n=len(kept[t]),passed=sum(grouped['after/'+t]),paired=sum(kept[t]))
            for t in TASKS}
    after=sum(x['n'] for x in scores.values())
    assert sum(x['passed']-x['paired'] for x in scores.values())==sum(unknown.values())
    return dict(labels=len(rows),errors=len(meta['error_episodes']),source=meta['dataset_sha256'],
                dataset=meta['dataset'],reader=meta['config']['answer_model'],
                judge=meta['config']['judge_model'],cells=len(grouped),after=after,
                missing_post=len(previous)-len(paired),no_prior_pass=dict(unknown),
                tasks=scores,after_macro=fmean(x['passed']/x['n'] for x in scores.values()),
                paired_macro=fmean(x['paired']/x['n'] for x in scores.values()))


def verify():
    src=W/'public/griff'
    m=src/'meme-evidence-manifest.json'
    archive=src/'meme-evidence-pack.zip'
    assert filehash(m)==MANIFEST and filehash(archive)==PACK
    manifest=read(m)
    assert manifest['schema']=='griff.meme_evidence_pack.v1'
    result={}
    with ZipFile(archive) as z:
        assert len(z.namelist())==len(set(z.namelist()))==24
        assert z.read('MANIFEST.json')==m.read_bytes()
        assert set(z.namelist())==set(manifest['pack_files'])|{'MANIFEST.json'}
        for path,v in manifest['pack_files'].items():
            payload=z.read(path)
            assert len(payload)==v['bytes'] and sha(payload)==v['sha256']
        for file in sorted(s for s in z.namelist() if s.endswith('.episodes.jsonl')):
            name=file.split('/')[1].split('.')[0]
            meta=json.loads(z.read(f'runs/{name}.meta.json'))
            lines=z.read(file).splitlines()
            receipts=z.read(f'hashes/{name}.records.sha256').decode().splitlines()
            for i,(line,item) in enumerate(zip(lines,receipts,strict=True),1):
                assert item==f'{sha(line)}  {name}:{i}'
            result[name]=stats([json.loads(s) for s in lines],meta)
    assert len(result)==6 and sum(x['labels'] for x in result.values())==7048
    return dict(as_of=manifest['generated_at'],pack=PACK,manifest=MANIFEST,
                rows=result,digest=digest(result))


if __name__=='__main__':
    obj=verify()
    save(OUT/'analysis'/'external-meme-griff.json',obj)
    for name,r in obj['rows'].items():
        print(name, r['after'], r['errors'], sum(r['no_prior_pass'].values()),
              round(100*r['after_macro'],2),round(100*r['paired_macro'],2))
    print(obj['digest'])
