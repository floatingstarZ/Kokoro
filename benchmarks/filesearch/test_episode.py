"""Synthetic mechanism checks. No benchmark labels involved."""
import unittest
from episode import neighbors
from archive_read import guidance, COUNT_TEXT, ORDER_TEXT, FACT_TEXT
from flexfixed import choose as fixed
from flex import choose as active
from role_signal import trigger

class Calendar(unittest.TestCase):
    def setUp(self):
        self.rows={i:dict(dt=d,body=x,f=f) for i,(d,x,f) in enumerate([
            ('2024-02-26','trip reminder',1),('2024-02-27','plan a trip',2),
            ('2024-02-28','called a cab',3),('2024-02-29','trip',4),
            ('2024-02-29','left at noon',4),('2024-03-01','trip ended',5),
            ('2024-03-02','trip photo',6),('2024-03-03','a trip',7)],1)}
    def test_days(self):
        result=neighbors(self.rows,[4],'trip',['cab'])
        self.assertEqual(result['days'],['2024-02-29'])
        self.assertEqual(set(result['related']),set([2,3,4,6,7]))
        self.assertEqual(result['adjacent'],[5])
        self.assertEqual(set(result['calendar']),{3,4,5,6})
    def test_no_dates(self):
        rows={k:dict(v,dt='') for k,v in self.rows.items()}
        result=neighbors(rows,[4],'trip',[])
        self.assertEqual(result['days'],[])
        self.assertEqual(result['adjacent'],[5])
        self.assertEqual(result['related'],[])
    def test_task_checks(self):
        self.assertEqual(guidance('Which font is good?'),[])
        hints=guidance('How many projects have I worked on, in order?')
        for v in (COUNT_TEXT,ORDER_TEXT,FACT_TEXT):self.assertIn(v,hints)
    def test_active_fixed_difference(self):
        archive=dict(archive=46974,records=1,interleaved=False)
        self.assertEqual(fixed(archive),'GF2')
        self.assertEqual(active(archive),fixed(archive))
        archive['archive']+=1
        self.assertEqual(fixed(archive),'W2')
        self.assertEqual(active(archive),fixed(archive))
        archive['interleaved']=True
        self.assertEqual(fixed(archive),'F8')
        self.assertEqual(active(archive),'Q8')
    def test_role_negative(self):
        sig=dict(shape='conversation',interleaved=False,fits=False)
        self.assertTrue(trigger(sig,('assistant',)*3))
        self.assertFalse(trigger(sig,('assistant',)*2))
        self.assertFalse(trigger(dict(sig,fits=True),('assistant',)*3))
        self.assertFalse(trigger(dict(sig,interleaved=True),('assistant',)*3))
        self.assertFalse(trigger(sig,('assistant','user','assistant')))

if __name__=='__main__':unittest.main()
