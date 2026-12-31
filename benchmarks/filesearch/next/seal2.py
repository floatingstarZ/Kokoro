"""Content inventory for closed studies, rebuilt from local files. Never export the private manifest."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from ledger2 import ROOT,SRC,W,V,Z,read,save,digest,filehash,stamp,encode
from attach import versions,ARCHIVE

DEST = Z/'seals'
N = SRC/'next'
STUDIES = ('VerifyW','Read45','Links45','Read189','Days45','Days189','Unread45','K100','Y528')
DIRECTORIES = ('imports','index','panels','studies','rpc','proof','decisions')


def required():
    studies = list(STUDIES)
    if (V/'proof/z-complete.json').exists():
        studies.extend(('ZArchive','ZFiles'))
    proofs = {}
    for key in studies:
        root = V/'studies'/key
        locked = read(root/'lock.json')
        closed = read(root/'done.json')
        assert locked['weekly']==20 and digest(locked)==closed['lock']==read(root/'frozen.json')['digest']
        checked = read(V/'proof/independent'/key/'checked.json')
        assert set(checked)==set(locked['arms'])==set(closed['receipts'])
        for arm in checked:
            assert digest(read(V/'proof/independent'/key/(arm+'.json')))==checked[arm]
        proofs[key] = digest(closed)
    root=V/'decisions/studies/Window45'
    closed=read(root/'done.json')
    assert closed['lock']==digest(read(root/'lock.json'))==read(root/'frozen.json')['digest']
    assert closed['actions']==digest(read(root/'decisions.json'))
    assert digest(closed)==read(V/'decisions/reports/Window45.json')['seal']
    proofs['Window45']=digest(closed)
    return proofs


def paths():
    for k in DIRECTORIES:
        yield from tree(V/k)
    for k in ('auto','cost','failures','search'):
        yield from tree(Z/k)
    for p in sorted(N.iterdir()):
        if include(p):
            assert not p.is_symlink()
            yield p
    stage = Z/'stage'
    meta = read(stage/'stage.json')
    for kind in ('verified','ui-check','live-check','archive-check'):
        info = stage/(kind+'.json')
        result = read(info)
        assert result['hashes']==meta['proposed']
        assert result['notes']==meta['note_hashes']
        yield info
    yield stage/'stage.json'
    yield stage/'fragment.html'
    for name,d in meta['note_hashes'].items():
        assert re.fullmatch(r'FileSearch-fs2-y528(-pairs)?\.(json|csv|sha256)',name)
        assert filehash(ARCHIVE/name)==filehash(stage/'Notes'/name)==d
        yield ARCHIVE/name
        yield stage/'Notes'/name
    assert re.fullmatch(r'v[0-9]{3,}',meta['release'])
    release = versions.RELEASES/meta['release']
    assert meta['proposed']==versions.hashes(release,versions.CURRENT)
    yield from tree(release)
    yield Z/'JOURNAL.md'
    yield Z/'REPORT.md'
    # Link the first release for the original dev inputs and copied request keys.
    yield W/'reports/fs900-final1/proof/receipt.json'


def include(p):
    return p.is_file() and (p.suffix in ('.py','.md','.css','.js') or p.name=='xn')


def tree(start):
    assert start.is_dir() and not start.is_symlink(),start.name
    for path in sorted(start.rglob('*')):
        if '__pycache__' in path.parts or path.name=='.DS_Store':
            continue
        assert not path.is_symlink()
        if not path.is_dir():
            assert path.is_file()
            yield path


def record(path):
    assert not path.is_symlink() and path.is_file()
    assert path.resolve().is_relative_to(ROOT.resolve())
    st = path.stat()
    checksum = filehash(path)
    after = path.stat()
    assert st.st_mtime_ns==after.st_mtime_ns and st.st_ino==after.st_ino
    return encode([str(path.relative_to(ROOT)),st.st_size,checksum])+b'\n'


def audit(write):
    meta = read(Z/'stage/stage.json')
    proofs = required()
    inventory = DEST/'tree.jsonl'
    receipt = DEST/'receipt.json'
    if write:
        assert not inventory.exists() and not receipt.exists()
        DEST.mkdir(mode=0o700,parents=True,exist_ok=True)
        temp = DEST/'tree.pending'
        stream = temp.open('xb')
    else:
        signed = read(receipt)
        assert signed['inventory']==filehash(inventory) and signed['studies']==proofs
        stream = inventory.open('rb')
    seen = set()
    groups = Counter()
    total = 0
    with stream:
        for p in paths():
            assert p not in seen
            seen.add(p)
            line = record(p)
            total += json.loads(line)[1]
            groups[p.relative_to(V).parts[0] if p.is_relative_to(V) else 'other'] += 1
            if write:
                stream.write(line)
            elif stream.readline()!=line:
                raise ValueError(f'unexpected content at item {len(seen)}')
        if not write:
            assert not stream.readline()
    if write:
        temp.rename(inventory)
    result = dict(files=len(seen),bytes=total,sections=groups,board=meta['release'],studies=proofs,
                  inventory=filehash(inventory),aggregate=filehash(V/'proof/rollup/report.json'),
                  prior=filehash(W/'reports/fs900-final1/proof/receipt.json'))
    if write:
        save(receipt,{**result,'at':stamp()})
    else:
        assert {k:v for k,v in signed.items() if k!='at'}==result
    print('local archive',result['board'],result['files'],'files',total,'bytes',dict(groups),
          'index',result['inventory'],'receipt',filehash(receipt),flush=True)


if __name__=='__main__':
    assert __debug__
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('mode',choices=['write','check'])
    audit(parser.parse_args().mode=='write')
