"""Pure boundary checks on the precommitted selection and small-sample uncertainty."""
import unittest
from choose import select
from differences import delta_stats
from finaldesign import arms
class Selection(unittest.TestCase):
    @staticmethod
    def batch(low=1.0):
        return {k:dict(score=v,cost=cost) for k,v,cost in [
            ('W2',80,10),('Flex',80+low,9),('Ask',85,11),('Auto',80,7)]}
    def test_cost(self):
        x=select(self.batch(),self.batch())
        self.assertEqual((x['primary'],x['passed']),('Flex',True))
        self.assertFalse(x['comparison']['Ask']['accept'])
    def test_refuse_tie(self):
        x=select(self.batch(),self.batch(-1))
        self.assertFalse(x['passed']);self.assertEqual(x['primary'],'Auto')
    def test_consumption_on_both_folds(self):
        a,b=self.batch(),self.batch()
        a['Ask']['cost']=1
        self.assertEqual(select(a,b)['primary'],'Flex')
    def test_names(self):
        for main in ('Flex','Ask','Auto'):
            names=set(arms(main))
            self.assertTrue({'FlexF','Flex','W2',main}<=names)
            self.assertEqual('Index' in names,main=='Ask')
            self.assertEqual('AutoF' in names,main=='Auto')
    def test_history_units(self):
        x={k:dict(score=v,id=k,bank=k[0],suite='life') for k,v in [('a1',1),('a2',1),('b1',0)]}
        y={k:dict(z,score=1-z['score']) for k,z in x.items()}
        d=delta_stats(x,y,'life')
        self.assertEqual((d['win'],d['loss'],d['hist']),(2,1,2))
        self.assertAlmostEqual(d['pp'],100/3)
        self.assertEqual(d['interval'],[-100,100])
    def test_mispaired(self):
        x={'x':dict(score=1,id='q',bank='A',suite='life')}
        with self.assertRaises(AssertionError):delta_stats(x,{'x':dict(x['x'],bank='B')},'life')
if __name__=='__main__':unittest.main()
