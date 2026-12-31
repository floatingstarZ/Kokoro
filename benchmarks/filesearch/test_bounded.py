"""Check the two-stage intervention without access to any benchmark labels or API."""
import unittest
from unittest.mock import patch
import bounded, openfiles
from fsdata import digest

def rows_fixture():
    return {i:dict(f=1,t=i,dt='2025-05-02',who='A',role='user',body='ordinary note '+str(i),nt=4)
            for i in range(1,1301)}
class Seeds(unittest.TestCase):
    def setUp(self):
        self.rows=rows_fixture()
        self.tr=dict(format='conversation',scoped=False,broad=25000,
                     ranking=list(range(30,100)),ids=list(self.rows))
    def compare(self,mode,addresses,additional=None):
        with patch.object(openfiles,'focus',return_value=(addresses,additional or [121,123])) as f:
            res=bounded.seeds({},mode,False,None,self.rows,'',self.tr)
            return res,f.call_count
    def test_rank_blind(self):
        (rank,extra,seq),n=self.compare('rank',[1140])
        self.assertEqual(n,1)
        self.assertEqual(self.compare('rank',[1190])[0],(rank,extra,seq))
        self.assertNotIn(1140,rank)
        self.assertIn(121,rank)
        self.assertEqual(self.compare('active',[1140])[0],([1140],extra,seq))
        self.assertEqual(self.compare('active',[])[0],(rank,extra,seq))
        self.assertEqual(self.compare('fixed',[1140])[1],0)
    def test_packing(self):
        for mode in bounded.MODES:
            (seed,extra,rank),_=self.compare(mode,[1220,1230])
            text,ids,stars=bounded.format_view(self.rows,seed,extra,rank,self.tr)
            self.assertGreater(bounded.nt(text),7200)
            self.assertLessEqual(bounded.nt(text),bounded.WINDOW)
            self.assertEqual(text,bounded.compact(self.rows,ids,stars))
            self.assertTrue(set(seed)<=set(ids))
            self.assertEqual(stars,set(seed))
    def test_small_archive(self):
        self.tr.update(broad=189,ids=[1,2,3,4,5])
        for mode in bounded.MODES:
            res,n=self.compare(mode,[1]);self.assertEqual(n,0)
            text,ids,stars=bounded.format_view(self.rows,*res,self.tr)
            self.assertEqual(ids,self.tr['ids'])
            self.assertEqual(text,bounded.compact(self.rows,ids,stars))
if __name__=='__main__':unittest.main()
