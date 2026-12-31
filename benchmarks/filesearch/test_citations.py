import unittest
from unittest.mock import patch
from datetime import date
import citations as c
class TestCitations(unittest.TestCase):
    def test_ground(self):
        self.assertEqual(c.locate('I never\nagreed.','i never agreed'),'I never\nagreed')
        self.assertIsNone(c.locate('I never agreed.','I agreed.'))
        self.assertIsNone(c.locate('word',''))
    def test_dates(self):
        self.assertEqual(c.date_info('December-04-2024'),date(2024,12,4))
        self.assertEqual(c.date_info('2024-02-29'),date(2024,2,29))
        self.assertIsNone(c.date_info('2023-02-29'))
    def test_anchor_and_quote_are_separate(self):
        rows={1:dict(body='draft',who='A',dt='2021-01-02'),2:dict(body='Change only for today',who='U',dt='2021-01-02'),3:dict(body='future',who='U',dt='2022-01-03')}
        reply=dict(results=[dict(line=1,cue='claim',quote='definitive'),dict(line=2,cue='exception',quote='only for today'),dict(line=3,cue='later',quote='future')],search_more='-')
        tr=dict(calls=[],ids=[1,2],preview=0)
        with patch.object(c.openfiles,'call',return_value=('x',reply,False)):
            picks,extra,found=c.extract({'q':{'retrieval':'lookup','meta':{}}},'preview',tr,None,rows,False)
        self.assertEqual((picks,found),([1,2],[(2,'exception','only for today')]))
        self.assertEqual(tr['open']['rejected'],[3])
        self.assertEqual(tr['open']['unverified_quotes'],[1])
        self.assertNotIn('future',c.make_header(rows,found,picks))
        self.assertEqual(c.make_header(rows,found,[1]),'')
        self.assertIn('Sat U [exception]',c.make_header(rows,found,picks))
        with self.assertRaises(AssertionError):c.make_header(rows,[(2,'exception','applies forever')],picks)
if __name__=='__main__':unittest.main()
