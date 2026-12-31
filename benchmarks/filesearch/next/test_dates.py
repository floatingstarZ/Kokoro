import unittest
from dates import day,expand_dates
def row(date,who,text):
    return dict(dt=date,who=who,body=text)
class Time(unittest.TestCase):
    def test_anchoring(self):
        rows={1:row('2024-03-01','X','Went there yesterday.'),2:row('2024-03-02','X','Went there yesterday.'),
              3:row('2024-02-28','Y','We might go tomorrow.'),4:row('','X','Yesterday.'),5:row('2024-03-01','X','Never went yesterday.')}
        ids,tr=expand_dates('Where was X on February 29, 2024?',rows)
        self.assertEqual(set(ids),{1,3,5})
        self.assertEqual({v['line'] for v in tr if v['hedge']},{3,5})
        self.assertEqual(expand_dates('Where was X on February 29, 2025?',rows),([],[]))
        self.assertEqual(expand_dates('Where was X yesterday?',rows,'2024-03-01')[0],ids)
    def test_ambiguous(self):
        rows={1:row('2025-01-02','Y','the day before yesterday'),2:row('2025-01-07','X','one week ago')}
        self.assertEqual(set(expand_dates('December 31, 2024',rows)[0]),{1,2})
        self.assertEqual(expand_dates('December 30, 2024',rows),([],[]))
        self.assertEqual(expand_dates('In December?',rows),([],[]))
        self.assertEqual(expand_dates('Did it happen last month?',rows),([],[]))
if __name__=='__main__':unittest.main()
