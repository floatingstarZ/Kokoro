"""Read one offline snapshot of the frozen campaign. Does not read answers or start a job."""
import argparse
import json
from campaign import GATES, OFFICIAL, steps
from fsdata import OUT, W, SRC, read, digest, filehash, stamp


def identity():
    root = OUT / 'locks'
    key = read(root / 'Lite8.json')['key']
    lock = read(root / (key + '.json'))
    assert key == digest(lock)
    when = read(root / (key + '.time.json'))
    assert key == when['key']
    for f in ('weekly.py', 'allowance.py', 'test_allowance.py', 'run', 'meter.py',
              'locked.py', 'campaign.py'):
        assert filehash(SRC / f) == filehash(root / 'code' / key / f) == lock['package'][f], f
    return when, lock


def count(folder):
    return sum(1 for _ in folder.glob('*.json'))


def stage(arm, split, lock):
    folder = OUT / 'experiments' / arm / split
    n = {'test': 711, 'confirm': 300}[split]
    status = {'arm':arm, 'split':split, 'n':n, 'stage':'pending'}
    if not (folder / 'manifest.json').exists():
        return status
    cfg = lock['group'][arm]['manifest' if split=='test' else 'confirm']
    assert read(folder / 'manifest.json') == cfg
    if (folder / 'start.json').exists():
        status['start'] = read(folder / 'start.json')['at']
    status['inferred'] = count(folder / 'inference')
    status['judgments'] = count(folder / 'judgments')
    assert status['inferred'] <= n and status['judgments'] <= n
    status['stage'] = 'inference'
    if (folder / 'end.json').exists():
        assert status['inferred'] == n and (folder / 'answers.json').exists()
        status['stage'] = 'grading'
    if (folder / 'costs.json').exists():
        assert status['inferred'] == status['judgments'] == n
        end = read(folder / 'judge-end.json')
        assert filehash(folder / 'scores.json') == end['scores']
        checks = ['audit', 'timing', 'support']
        if arm != 'Spec':
            checks.append('boundary')
        if arm in GATES:
            checks.append('gate')
        if arm in OFFICIAL:
            checks.append('official-templates')
        missing = [f for f in checks if not (folder / (f + '.json')).is_file()]
        status.update(stage='sealed' if missing else 'checked', missing=missing, end=end['at'])
    return status


def progress():
    when, lock = identity()
    plan = list(steps([], 'Archive' in lock['group']))
    assert {arm for split,arm in plan} == set(lock['group'])
    rows = [stage(arm,split,lock) for split,arm in plan]
    history = W / 'weekly.jsonl'
    last = None
    if history.is_file():
        lines = history.read_bytes().splitlines(keepends=True)
        for line in reversed(lines):
            if line.endswith(b'\n'):
                rec = json.loads(line)
                last = dict(at=rec['at'], remaining=rec['weekly'])
                break
    return dict(at=stamp(), freeze=when, stopped=(W/'STOP').exists(),
                last_check=last, stages=rows,
                inferred=sum(row.get('inferred',0) for row in rows),
                judgments=sum(row.get('judgments',0) for row in rows),
                checked=sum(row['stage']=='checked' for row in rows),
                total=sum(row['n'] for row in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--all', action='store_true')
    args = parser.parse_args()
    obj = progress()
    if args.json:
        print(json.dumps(obj, ensure_ascii=False))
        return
    print(obj['at'], 'STOP',obj['stopped'],'previous Weekly observation only',obj['last_check'])
    print(f"checked {obj['checked']}/{len(obj['stages'])}  "
          f"inference {obj['inferred']}/{obj['total']}  judgment {obj['judgments']}/{obj['total']}")
    for row in obj['stages']:
        if not args.all and row['stage'] in ('pending','checked'):
            continue
        print(row['split'], row['arm'], row['stage'], row.get('inferred',0),
              row.get('judgments',0), '/', row['n'], ','.join(row.get('missing',[])))


if __name__ == '__main__':
    main()
