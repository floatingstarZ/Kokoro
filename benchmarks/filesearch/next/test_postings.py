from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest

from postings import write,statistics
from day_reuse import compute,merge
from neighborhoods import rank_days


class LiteralPostings(unittest.TestCase):
    def setUp(self):
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.source = ('test','v0','prefix','db','table')
        stem = ['I am me I', 'Hôtel@example.com delta 2025 真正的目标 ß İ','x_y 😀 any on 兔子','',
                ' '.join('w'+str(k) for k in range(175)), 'abc abc abc MAY week', 'MAY May cab',
                'あば 你好 Καλημέρα 🏷', 'john’s mother 22! 2020', 'ZÉRO zéro']
        self.rows = {i:{'dt':dt,'body':line} for i,(line,dt) in
                     enumerate(zip(stem*29,(['','2024-05-02','2024-06-04','2023-05-02','2024-05-03']*58)),17)}
        self.path = Path(self.dir.name)/'terms.db'
        self.index = write(self.path,self.source,self.rows)

    def test_exact(self):
        rng = random.Random(17)
        for s in ['','🐰','I am','may 2 2024','June 4 and May 2 2024','May 2023','w139 w140 w151',
                  'John 真正的目标 İ 22','2023-06-30 Hotel','abc MAY MAY','ZÉRO 你好 abc x_y']:
            stats = statistics(self.index,self.source,self.rows,s)
            self.assertEqual(compute(self.rows,s),stats)
            for _ in range(3):
                ranking = rng.sample(list(self.rows),27)
                routes = [('a','b',ranking[::-2])]
                self.assertEqual(rank_days(self.rows,ranking,routes,s),merge(stats,ranking,routes))

    def test_snapshot(self):
        with self.assertRaises(FileExistsError):
            write(self.path,self.source,self.rows)
        with self.assertRaises(ValueError):
            statistics(self.index,self.source[:-1]+('stale',),self.rows,'abc')
        with self.assertRaises(ValueError):
            statistics(self.index,self.source,dict(list(self.rows.items())[:10]),'abc')
        with self.path.open('ab') as f:
            f.write(b'!')
        with self.assertRaises(ValueError):
            statistics(self.index,self.source,self.rows,'')


if __name__=='__main__':
    unittest.main()
