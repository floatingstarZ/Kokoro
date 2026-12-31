from fractions import Fraction as F
from itertools import product
import unittest
from family_swap import adjust, tail, score, switch


class SymmetricCounts(unittest.TestCase):
    def test_exact(self):
        for v in ([],[0]*6,[1,-1,1],[1,1,1,1,1],[F(1,7),F(-2,5),F(2,11),0,F(1,9)]):
            extreme = sum(abs(sum(i*x for i,x in zip(flags,v)))>=abs(sum(v))
                          for flags in product((-1,1),repeat=len(v)))
            self.assertEqual(tail(v),F(extreme,2**len(v)))

    def test_cluster(self):
        self.assertEqual(tail([2,0,0]),1)
        self.assertEqual(tail([1,1,0]),F(1,2))
        self.assertEqual(score(1/3),F(1,3))

    def test_fixed_answers(self):
        base = {i:dict(suite='long' if i<3 else 'beam',score=0.5) for i in range(4)}
        alt = {i:{**base[i],'score':v} for i,v in enumerate((1,0,0.5,1))}
        info = switch(alt,base)
        self.assertAlmostEqual(info['upside'],100/3)
        self.assertAlmostEqual(info['downside'],-25/3)

    def test_family(self):
        initial = dict(a=F(1,10),b=F(1,12),c=F(1,3),d=F(1))
        self.assertEqual(adjust(initial),dict(a=F(1,3),b=F(1,3),c=F(2,3),d=F(1)))
