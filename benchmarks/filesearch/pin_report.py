"""Bind an archived HTML version, aggregates, local audit trail and optional full source-file manifest.

Check mode needs Python 3.11+ standard library only. No network or model launches in either mode.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

CODE=Path(__file__).resolve().parent
ROOT=CODE.parents[1]
OUT=ROOT/'.kokoro/benchmarks/fs-search'
PROOF=OUT/'proof'
WORK=ROOT/'.kokoro/shared/workspace/memory-research/fs900'
NOTES=ROOT/'research/memory/Notes'
RELEASES=CODE.parent/'leaderboard/releases'


def load(path):
    return json.loads(path.read_bytes())


def hashed(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def canon(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def local(rel):
    code=Path(rel)
    if code.is_absolute() or '..' in code.parts or not code.parts:
        raise ValueError('Path must be relative to worktree')
    result=ROOT/code
    assert result.resolve()==result and result.is_file()
    return result


def valid_tag(tag):
    if not re.fullmatch('[A-Za-z0-9_-]+',tag):raise ValueError('Invalid report tag')
    return WORK/'reports'/tag


def manifest(root):
    rows=[]
    with local(root['path']).open(encoding='utf-8') as f:
        for line in f:
            ref,name=line.removesuffix('\n').split('  ',1)
            assert re.fullmatch('[0-9a-f]{64}',ref)
            rows.append((name,ref))
    assert len(rows)==root['n']==len({x[0] for x in rows})
    return rows


def replay_proofs(trials):
    """Require an explicit successful offline pass for every advertised arm and split."""
    logs=OUT/'logs'
    control=[logs/'replay-control.log',logs/'replay-all.log']
    done=set()
    for path in control:
        for line in path.read_text().splitlines():
            if match:=re.fullmatch(r'\S+ (test|confirm) (\w+) replayed',line):
                done.add(match.groups())
    expected={(t['split'],t['arm']) for t in trials}
    assert done==expected,sorted(expected^done)
    return control


def audit_calls(ledger, prior, usage, tables):
    """Check exact reuse and require immutable request histories across offline replay."""
    assert ledger['all_sealed'] and prior['all_rpc']==ledger['sha']
    assert prior['logical']==ledger['logical'] and canon(usage)==prior['usage']
    assert usage['final'] and usage['stop']==20
    seen={}
    for run in usage['trials']:
        sp,n=run['split'],run['arm']
        trial=n+'/'+sp
        c=tables[sp]['methods'][n]['costs']['all']
        assert trial not in seen and trial in ledger['folders']
        row=ledger['first_reference'][trial]
        assert row['logical']==c['with_judge_calls']['sum']
        seen[trial]=[row['logical'],c['with_judge_totalTokens']['sum']]
    assert seen==prior['formal']
    assert sum(x['attempts'] for run in usage['trials'] for x in run['polls'])==usage['total']['attempts']
    assert all(x['remaining'] is not None and x['remaining']>usage['stop']
               for run in usage['trials'] for x in run['polls'] if x['attempts'])
    assert all(0<=int(slot)<8 for slot in usage['attempts_by_slot'])
    assert sum(usage['attempts_by_slot'].values())==usage['total']['attempts']


def bind(tag,release,ledger=None):
    """Create a separate, immutable packet. Only work products under the private workspace are written."""
    from transport_campaign import guard
    from spec_checkpoint import validate
    guard()
    validate()
    from partial_labels import validate as labels_check
    labels_check()
    report=valid_tag(tag)
    assert re.fullmatch('v[0-9]{3,}',release)
    dest=report/'proof'
    assert not dest.exists(),'Packet already exists. Run with --check.'
    final=RELEASES/release
    book=report/'Notes'/('FileSearch-'+tag+'.json')
    x=load(book)
    assert x['recipe']['tag']==tag and not x['recipe'].get('preview')
    assert x['hash']==canon(x['tables'])
    u=x['inputs']['usage']
    assert u['complete']==bool(ledger)
    proof=PROOF/x['recipe']['usage']
    assert hashed(proof)==u['proof']
    target=load(report/'stage.json')['proposed']
    assert load(report/'ui-check.json')['hashes']==load(report/'live-check.json')['hashes']==target
    for name,d in target.items():
        assert hashed(final/name)==d==hashed(report/'leaderboard'/name)
    assert tag in (final/'index.html').read_text()
    assert hashed(book.with_suffix('.sha256'))==load(report/'independent-recount.json')['manifest']
    files=[proof,WORK/(tag+'.json'),report/'fragment.html',report/'index.html',report/'independent-recount.json',
           report/'ui-check.json',report/'live-check.json',report/'stage.json',PROOF/'technical-v1.json',
           PROOF/'transport-v2.json',PROOF/'partial-labels-v3.json',WORK/'STOP.network-234455.cleared',WORK/'STOP.threshold20.cleared',
           WORK/'STOP.spec-000758.cleared',WORK/'STOP.rm8-034135.cleared',final/'history.js']
    if 'bridge' in x['inputs']:
        from bridge_view import evidence
        from bridge_review import LABEL
        assert x['inputs']['bridge']==evidence()
        files.extend(p for p in (WORK/'bridge').rglob('*') if p.is_file() and p.name!='.DS_Store')
        files.append(LABEL)
    if 'life_trace' in x['inputs']:
        from life_view import evidence
        assert x['inputs']['life_trace']==evidence(x['tables'])
        files.extend(p for p in (WORK/'life').rglob('*') if p.is_file() and p.name!='.DS_Store')
    if 'reader_update' in x['inputs']:
        from update_view import evidence
        assert x['inputs']['reader_update']==evidence(x['tables'])
        files.extend(p for p in (WORK/'readers').glob('*.json'))
    files.extend(final/f for f in target)
    for p in (report/'Notes').glob('FileSearch-*'):
        assert hashed(p)==hashed(NOTES/p.name)
        files.extend((p,NOTES/p.name))
    for p in PROOF.glob('pause-*'):
        files.extend(z for z in p.rglob('*') if z.is_file())
    files.extend(p for p in (WORK/'review').glob('*') if p.is_file() and p.suffix in ('.py','.md','.json'))
    files.extend(p for p in (PROOF/'option-before-outage').glob('*.py'))
    source=None
    if ledger:
        from oflex_checkpoint import check as check_oflex, CLEARED
        check_oflex()
        files.append(CLEARED)
        assert re.fullmatch('[0-9a-f]{64}',ledger)
        doc=PROOF/(ledger+'.json')
        receipt=load(doc)
        assert canon(receipt)==ledger and receipt['all_sealed']
        prior=WORK/'preseal-call-check.json'
        audit_calls(receipt,load(prior),load(proof),x['tables'])
        files.append(prior)
        source=receipt['evidence']
        assert hashed(local(source['path']))==source['sha']
        assert len(manifest(source))==source['n']
        files.extend((doc,local(source['path'])))
    with TemporaryDirectory(dir=report) as temp:
        temp=Path(temp)
        entries={str(p.relative_to(ROOT)):hashed(p) for p in files}
        # Logs and current reporting code can grow later. Check the copied snapshot, not a moving target.
        snapshot=list(p for p in CODE.iterdir() if p.suffix in ('.py','.md','.css','.js') or p.name in ('run','confirm-mab','bridge-panel'))
        snapshot.extend((WORK/'weekly.jsonl',WORK/'PROGRESS.md',OUT/'logs/campaign-v1.log'))
        if source:
            snapshot.extend(replay_proofs(load(proof)['trials']))
            snapshot.extend(sorted((OUT/'logs').glob('cross-*.log')))
            snapshot.extend(OUT/'logs'/name for name in (
                'checkpoint-all.log','unit-fs900-final.log','unit-fs900-report.log','strict-rpc-check.log'))
        for t in load(proof)['trials']:
            sp,n=t['split'],t['arm']
            log=OUT/'logs'/f'{n}-{sp}.log'
            assert hashed(log)==t['log']
            snapshot.extend((log,OUT/'logs'/f'verify-{n}-{sp}.log'))
            if source:snapshot.append(OUT/'logs'/f'replay-{n}-{sp}.log')
        for p in snapshot:
            rel=p.relative_to(ROOT)
            out=temp/'copy'/rel
            out.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,out)
            assert hashed(out)==hashed(p)
            entries[str((dest/'copy'/rel).relative_to(ROOT))]=hashed(out)
        data=dict(tag=tag,version=release,lock=x['inputs']['lock'],sources=source,entries=entries)
        packet=dict(digest=canon(data),contents=data)
        (temp/'receipt.json').write_text(json.dumps(packet,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
        assert not dest.exists()
        temp.rename(dest)
    print('Created',release,tag,packet['digest'],len(entries),'files')


def check(tag,full=False,expected=None):
    f=valid_tag(tag)/'proof/receipt.json'
    rec=load(f);data=rec['contents']
    assert canon(data)==rec['digest'] and data['tag']==tag
    if expected is not None:assert rec['digest']==expected
    for name,reference in data['entries'].items():
        assert hashed(local(name))==reference,name
    n=0
    if full:
        src=data['sources']
        assert src and hashed(local(src['path']))==src['sha'],'This is not the complete release'
        for name,ref in manifest(src):
            assert hashed(local(name))==ref,name
            n+=1
    print('Verified',tag,data['version'],rec['digest'],len(data['entries']),'report files,',n,'source files')


if __name__=='__main__':
    if not __debug__:raise RuntimeError('Run without optimization')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('tag')
    action=p.add_mutually_exclusive_group(required=True)
    action.add_argument('--check',action='store_true')
    action.add_argument('--bind',metavar='VERSION')
    p.add_argument('--ledger',metavar='HASH')
    p.add_argument('--full',action='store_true')
    p.add_argument('--expect',metavar='HASH')
    a=p.parse_args()
    assert not a.ledger or a.bind
    if a.bind:bind(a.tag,a.bind,a.ledger)
    check(a.tag,a.full,a.expect)
