import unittest
from window_policy import plan,CAPS
from window_check import promote


def sample(text):
    return {'body':text,'f':1,'dt':'2000-01-01','role':'user','who':''}


class WindowCheck(unittest.TestCase):
    def test_filter(self):
        rows={1:sample('bob'),2:sample('payment cancelled'),3:sample('later')}
        summary,prompt=plan('bob payment',rows,[1,3],[1,2],[2,1])
        self.assertEqual(summary['program'],'open')
        self.assertNotIn('suite',prompt)
        self.assertEqual(summary['ids'],[[1],[3],[2]])
        self.assertTrue(all(n<=k for n,k in zip(summary['tokens'],CAPS)))
        self.assertEqual(plan('bob payment',rows,[1,2,3],[1,2],[2,1])[0]['eligible'],False)
        self.assertEqual(plan('later payment',rows,[1,3],[1,2],[2,1])[0]['program'],'stay')

    def test_limit(self):
        rows={1:sample('bob'),2:sample('long record '*2000)}
        x,msg=plan('long',rows,[1],[1,2],[])
        self.assertNotIn('long record',msg)
        self.assertFalse(x['eligible'])
        self.assertEqual(x['program'],'stay')

    def test_admission(self):
        standard={'fees':{'online':5}}
        for score,hist,cost,ok in [(0,2,4,False),(2,1,3,False),(2,2,6,False),(2,2,5,True)]:
            item=dict(macro=dict(gain=score),good=hist,fees=dict(online=cost))
            self.assertEqual(promote(item,standard),ok)
