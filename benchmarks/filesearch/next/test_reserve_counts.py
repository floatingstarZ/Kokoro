import unittest
from itertools import combinations
from reserve_counts import distinct


class QuestionInventory(unittest.TestCase):
    def test_no_reuse(self):
        self.assertEqual(distinct([]),0)
        self.assertEqual(distinct([('a','x'),('a','y'),('b','x'),('b','x'),('c','z')]),3)

    def test_count_by_enumeration(self):
        space=[(i,j) for i in 'abc' for j in '012']
        for m in range(1<<len(space)):
            pairs=[p for i,p in enumerate(space) if m & (1<<i)]
            result=0
            for n in (1,2,3):
                for group in combinations(pairs,n):
                    if all(len(set(col))==n for col in zip(*group)):
                        result=n
                        break
            self.assertEqual(result,distinct(pairs))
