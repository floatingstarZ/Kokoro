from neighborhoods import intervals,rank_days,in_interval
import unittest
class Dates(unittest.TestCase):
    def test_separate_day(self):
        self.assertEqual(intervals('after April 2, 2025 on 2025-10-03'),[(2025,4,2),(2025,10,3)])
        self.assertTrue(in_interval('October-03-2025',intervals('In October 2025')))
        self.assertFalse(in_interval('2024-10-01',intervals('October, 2025')))
        self.assertFalse(in_interval('2025-02-29',intervals('February 2025')))
        self.assertTrue(in_interval('2025-12-14',intervals('Dec 14th')))
    def test_chains(self):
        rows={i:dict(dt=dt,body=message) for i,(dt,message) in enumerate([('2020-06-14','Bird May flowers'),('2021-02-03','Bird spring'),('2021-02-03','flowers')],1)}
        seq,tr=rank_days(rows,[1,3],[['x','both',[1,2]]],'February 2021 bird flowers')
        self.assertEqual(set(seq),set(rows))
        self.assertEqual(seq[0],3)
        self.assertEqual(tr['eligible'],2)
        self.assertEqual(tr['ranked'][0],'2021-02-03')
if __name__=='__main__':unittest.main()
