from unittest import TestCase,main
from unittest.mock import patch
import contextlib,tempfile
from datetime import datetime
from protocol import *
from differences import delta_stats
from routekit import decide,TESTS
from evolve import metrics,progress,frontier,folds,options
class Guard(TestCase):
    def test_threshold(self):
        for pct,expected in ((None,0),(20,0),(19,0),(21,1),(22,8),(23,24),(28,24),(29,64)):
            with tempfile.TemporaryDirectory() as d:
                a=allowance.Admission(['smoke'],lookup=lambda:dict(weekly=pct,at=stamp()),path=Path(d)/'STOP',record=lambda e:None)
                if expected:
                    a.poll();self.assertEqual(expected,a.left)
                    a.take();self.assertEqual(a.admitted,1)
                else:
                    with self.assertRaises(RuntimeError):a.take()
                    self.assertEqual(a.admitted,0)
    def test_offline(self):
        with control('offline',False):
            with self.assertRaises(RuntimeError):fscall.tr.invoke(None)
    def test_failure_latch(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'stop'
            fake=allowance.Admission(['none'],path=p,lookup=lambda:dict(weekly=33,at=stamp()),record=lambda x:None)
            with patch.object(fscall.tr,'invoke',side_effect=TimeoutError),transport_campaign.halt_on_error(p):
                with self.assertRaises(TimeoutError):fscall.tr.invoke(None)
            self.assertTrue(p.exists())
            with self.assertRaises(RuntimeError):fake.take()
    def test_path(self):
        for s in ('..','../s','a/b','a.b','a!!',''):
            with self.assertRaises(ValueError):valid(s)
class Learning(TestCase):
    def test_priority(self):
        bits=dict.fromkeys(TESTS,False)
        self.assertEqual('W2',decide(bits,[]))
        self.assertEqual('F8',decide(bits,[(('weak',),'Gate'),(('!fits',),'F8')]))
        self.assertEqual('W2',decide(bits,[(('weak','!fits'),'F8')]))
        with self.assertRaises(AssertionError):decide({**bits,'name':'X'},[])
        self.assertEqual(200,len(set(options())))
        self.assertFalse(progress((75,96,0),(75,100,0)))
        self.assertTrue(progress((75,95,0),(75,100,0)))
        self.assertFalse(progress((74,1,0),(75,100,0)))
        f=frontier([((77,140,0),1),((73,140,0),2),((76,130,0),3)])
        self.assertEqual([1,3],[y[1] for y in f])
    def test_folds(self):
        dev=[r for r in cases('dev') if r['suite'] in CORE]
        a,b=folds(dev);self.assertEqual(len(a)+len(b),149)
        self.assertFalse(set(a).intersection(b))
        archive={ident(r):r['bank'] for r in dev}
        self.assertFalse({archive[k] for k in a}&{archive[k] for k in b})
    def test_clusters(self):
        def fake(y):
            return {str(i):dict(score=x,suite='long',bank=str(i//2),id=str(i)) for i,x in enumerate(y)}
        a=delta_stats(fake([1,1,0,0]),fake([0,0,1,1]),'long')
        self.assertEqual((a['pp'],a['hist'],a['interval']),(0.,2,[-100.,100.]))
if __name__=='__main__':main()
