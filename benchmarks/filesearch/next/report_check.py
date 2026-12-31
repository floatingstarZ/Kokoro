"""Compare the written tables with closed ledgers and regenerate every published byte in memory."""
from collections import Counter
from pathlib import Path
import re

import book2
from ledger2 import V, Z, CORE, digest, encode, read, sha

HERE = Path(__file__).resolve().parent
ORDER = ('W2', 'FlexF', 'Flex', 'Index', 'Ask')


def exports(data):
    stage = Z / 'stage'
    meta = read(stage / 'stage.json')
    assert meta['release'] == 'v038'
    stem = 'FileSearch-' + book2.TAG
    blobs = {stem + ext: b for ext, b in book2.tables(data).items()}
    blobs[stem+'.json'] = encode(data)
    hashes = sorted(f'{sha(b)}  {name}\n' for name, b in blobs.items())
    blobs[stem+'.sha256'] = ''.join(hashes).encode()
    assert {name: sha(b) for name, b in blobs.items()} == meta['note_hashes']
    for name, blob in blobs.items():
        assert (stage/'Notes'/name).read_bytes() == (book2.ARCHIVE/name).read_bytes() == blob
    fragment = book2.markup(data)
    assert fragment == (stage/'fragment.html').read_text()
    release = book2.versions.RELEASES / meta['release']
    assert (release/'index.html').read_text().count(fragment) == 1


def tabulate(name):
    text = (HERE / name).read_text()
    for link in re.findall(r'\]\(([^)]+)\)', text):
        if '://' not in link:
            assert (HERE / link.split('#')[0]).is_file(), link
    groups = []
    for block in text.split('\n\n'):
        if block.startswith('|'):
            rows = [[part.strip().replace('**', '').replace('−', '-') for part in row.split('|')[1:-1]]
                    for row in block.splitlines()]
            assert all(len(row) == len(rows[0]) for row in rows)
            groups.append(rows[2:])
    return groups


def counts(pair):
    return ' / '.join(str(pair[k]) for k in ('win', 'tie', 'loss'))


def interval(pair):
    def signed(x):
        return f'{x:+.2f}' if abs(x) >= .005 else '0.00'
    return [signed(pair['pp']), '[' + ', '.join(map(signed, pair['interval'])) + ']', counts(pair)]


def totals(data):
    def volume(source):
        return Counter(calls=sum(v['attempts'] for v in source['stages'].values()), tokens=source['total']['totalTokens'])
    k, y = (volume(data['physical'][panel]) for panel in ('K100', 'Y528'))
    dev = volume(data['usage']) - k - y
    z = volume(data['z']['cost'])
    decision = data['window']['controller']['physical']
    extra = Counter(calls=decision['attempts'], tokens=decision['totalTokens'])
    assert (dev + k + y + z)['calls'] == data['cap_check']['attempts']
    return [dev, k, y, z, extra, dev + k + y + z + extra]


def report(data):
    tables = tabulate('REPORT.md')
    scores, fees, contrasts, z, rounds, sampling, sums = tables[:7]
    panel = data['panels']['Y528']
    for arm, score, cost in zip(ORDER, scores, fees, strict=True):
        assert score[0].split()[0] == cost[0] == arm
        x = panel['methods'][arm]
        assert score[1:] == [f"{x['scores'][s]:.2f}" for s in ('core', *book2.SUITES)], arm
        a = x['costs']
        c = ' / '.join(str(a[k]) for k in ('search','reader','judge'))
        latency = data['timing']['Y528']['summary'][arm]
        q = ' / '.join(f'{latency[k]:.1f}' for k in ('mean_ms', 'p95_ms'))
        assert cost[1:] == [f"{a['online']:,.0f}", f"{a['tokens']:,.0f}", f"{a['p95']:.3f}", c,
                            f"{(a['search']+a['reader'])/a['n']:.2f}", q], arm
    assert len(contrasts) == 4
    for row in contrasts:
        pair = panel['effects'][row[0].replace(' 减 ', '-')]['core']
        assert row[1:4] == interval(pair), row[0]
    assert data['z']['suites']['replay']['n'] == 0
    for suite, row in zip(('long','locomo','beam','life'), z, strict=True):
        b = data['z']['suites'][suite]
        assert b['n'] == 40
        token = ' / '.join(f"{b['reader'][k]['online']:,.0f}" for k in ('file', 'archive'))
        assert row[1:] == [f"{b['file']:.2f}", f"{b['archive']:.2f}", *interval(b['pair']), token], suite
    for arm, row in zip((*ORDER,'Auto'), rounds, strict=True):
        assert row[0] == arm
        for col, part in zip(row[1:], ('D189', 'K100', 'Y528'), strict=True):
            if part == 'Y528' and arm == 'Auto':
                assert arm not in panel['methods'] and col == '未晋级'
            else:
                assert col == f"{data['panels'][part]['methods'][arm]['scores']['core']:.2f}"
    for key, row in zip(('Index', 'W2', 'program', 'agent'), sampling, strict=True):
        item = data['window']['methods'][key]
        token = ' / '.join(f"{item['fees'][k]:,.0f}" for k in ('online','tokens'))
        assert row[1:] == [str(item['counts']['switch']), f"{item['macro']['grade']:.2f}",
                          counts(item['counts']), token, f"{item['fees']['p95']:.2f}"], key
    for row, measured in zip(sums, totals(data), strict=True):
        assert row[1:] == [f"{measured['calls']:,}", f"{measured['tokens']:,}"], row[0]
    return sum(map(len, tables[:7]))


def remaining():
    counts = read(V/'proof/remaining-questions.json')['counts']
    rows = tabulate('FOLLOWUP.md')[0]
    for key, row in zip(CORE, rows, strict=True):
        assert row[1:] == [f'{counts[key][k]:,}' for k in ('distinct', 'users', 'new_users', 'exclude_calibration')], key
    return len(rows)


if __name__ == '__main__':
    assert __debug__
    data = book2.aggregate(False)
    exports(data)
    print('v038 fragment, 4 exports, report rows', report(data), 'inventory rows', remaining(), digest(data))
