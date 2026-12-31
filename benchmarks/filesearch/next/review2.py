"""Local second-round verification entry point. Every path is offline. Never schedules or submits."""
import argparse
from pathlib import Path
import subprocess
import sys

from ledger2 import V, Z, read, digest
from verify2 import DEV, PANEL

HERE = Path(__file__).resolve().parent


def run(*args):
    # This CLI only runs fixed sets of commands and never forwards arbitrary options.
    assert all(not token.startswith(('--live','--run')) for token in args)
    print('verify',*args,flush=True)
    subprocess.run([str(HERE/'xn'),*args],cwd=HERE,check=True)


def foundations():
    run('-m','unittest','discover','-s','.','-p','test_*.py')
    subprocess.run([str(HERE.parent/'run'),'-m','unittest','test_allowance','test_campaign'],
                   cwd=HERE.parent,check=True)
    run('boundaries.py')
    run('zpanel.py')
    run('verified_rules.py')
    run('action_check.py','evaluate')
    run('finaldesign.py')


def closed(name):
    folder = V/'studies'/name
    if not (folder/'done.json').is_file():
        raise ValueError(f'{name} still unsealed')
    result = read(folder/'done.json')
    lock = read(folder/'lock.json')
    assert digest(lock)==result['lock']==read(folder/'frozen.json')['digest']
    assert set(lock['arms'])==set(result['receipts'])
    return digest(result)


def closed_set():
    groups = {n:closed(n) for n in (*DEV,*PANEL)}
    if (V/'proof/z-complete.json').exists():
        z = {n:closed(n) for n in ('ZFiles','ZArchive')}
        assert z==read(V/'proof/z-complete.json')
        groups.update(z)
    return groups


def restore(groups):
    for name in (*DEV,*PANEL):
        run('flow.py','run',name)
    if 'ZFiles' in groups:
        run('zflow.py','run')
    run('window_study.py','run','Window45')
    assert groups==closed_set()


def proofs(groups):
    run('verify2.py','dev',*PANEL,'all')
    run('attribution.py','dev',*PANEL)
    run('routing.py','D189',*PANEL)
    run('upstream2.py')
    run('cutoff.py','all')
    run('source2.py','K100')
    run('partial_y.py','source')
    if 'ZFiles' in groups:
        run('zproject.py')
        run('zaudit.py')
        run('zlength.py')
    run('date_validate.py','dev')
    run('date_validate.py','Y528')
    run('navigation.py','dev')
    run('partial_y.py','navigation')
    run('navcheck.py')
    run('deferral.py','Days189','Y528')
    run('session_probe.py','Days189','Y528')
    run('gapcheck.py','Days189','Y528')
    run('case_development.py')
    run('admit_audit.py','all' if 'ZFiles' in groups else 'y')
    run('examples2.py')
    run('family_swap.py')
    run('window_check.py','Window45')
    run('window_inspect.py')
    run('reserve_counts.py')
    run('rollup.py','all')
    if (Z/'stage/stage.json').is_file():
        run('check_book.py','stage')
        run('report_check.py')
    assert groups==closed_set()


def timing():
    for phase in ('Unread45','Y528'):
        run('latency.py',phase)
    for phase in ('dev','Y528'):
        run('reuse.py',phase)
        run('post_eval.py',phase)
    run('one_request_check.py','Days45','Days189','Y528')


def main():
    p = argparse.ArgumentParser(allow_abbrev=False)
    p.add_argument('mode',choices=['unit','replay','proof','timing','all','sealed'])
    a = p.parse_args()
    if a.mode=='sealed':
        return run('seal2.py','check')
    if a.mode in ('unit','all'):
        foundations()
    if a.mode=='unit':
        return
    before = closed_set()
    if a.mode in ('replay','all'):
        restore(before)
    if a.mode in ('proof','all'):
        proofs(before)
    if a.mode=='timing':
        timing()
    if a.mode=='all' and (Z/'seals/receipt.json').exists():
        run('seal2.py','check')
    assert before==closed_set()
    print('verified',a.mode,digest(before))


if __name__=='__main__':
    assert __debug__
    main()
