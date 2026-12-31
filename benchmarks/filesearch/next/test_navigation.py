from copy import deepcopy
import unittest
import numpy as np
from navrank import features,ranked,WIDTH
from navfit import fit,statistics


class Navigation(unittest.TestCase):
    def setUp(self):
        self.rows = {k:dict(f=k//20,t=k//2,p=k%2,role=('user','assistant')[k%2],who=('I','Sam')[k%2],
                            body='My concert was yesterday' if k%6 else 'How about your job?',
                            dt='2024-05-25',ref='',nt=8) for k in range(1,79)}
        self.query = 'Did I sing on May 24, 2024?'
        self.pool = features(self.query,self.rows,[3,22,33,59])

    def test_repeat(self):
        other = deepcopy(self.rows)
        for r in other.values():
            r.update(suite='not a suite',id='not an id',gold=True)
        self.assertEqual(self.pool,features(self.query,other,[3,22,33,59]))
        self.assertTrue(set(self.pool.vectors)<=set(other))
        self.assertEqual(len(self.pool.vectors),len(set(self.pool.vectors)))
        for values in self.pool.orders.values():
            self.assertEqual(set(values),set(self.pool.vectors))

    def test_normal_equations(self):
        dimension = WIDTH['Context']
        refs = {2,22,41}
        x,y = statistics(self.pool,refs,dimension)
        pos = [v for k,v in self.pool.vectors.items() if k in refs]
        neg = [v for k,v in self.pool.vectors.items() if k not in refs]
        assert pos and neg
        xx,xy = np.zeros_like(x),np.zeros_like(y)
        for p in pos:
            for j,n in enumerate(neg):
                share = (.5/len(neg)+(.5/min(len(neg),24) if j<24 else 0))/len(pos)
                diff = np.subtract(p,n)
                xx+=share*np.outer(diff,diff)
                xy+=share*diff
        np.testing.assert_allclose(x,xx,atol=1e-12)
        np.testing.assert_allclose(y,xy,atol=1e-12)

    def test_fit(self):
        for name,d in WIDTH.items():
            w,keys = fit({'k':{3},'q':{300}}, {'k':self.pool,'q':self.pool},name)
            self.assertEqual(keys,['k'])
            self.assertEqual(len(w),d)
            self.assertEqual(set(ranked(self.pool,w)),set(self.pool.vectors))
        with self.assertRaises(ValueError):
            ranked(self.pool,[0])

    def test_out_of_prefix(self):
        archive = {i:v for i,v in self.rows.items() if i<21}
        pool = features('',archive,[17,39,101])
        self.assertTrue(set(pool.vectors)<=set(archive))


if __name__=='__main__':
    unittest.main()
