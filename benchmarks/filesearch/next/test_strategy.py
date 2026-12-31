"""Offline checks. Requests execute only with mocked search or verified response playback."""
import unittest
import catalogue,rerank
from fsdata import *
from unittest.mock import patch
import types
from dates import expand_dates
from retrieve import connect,table
from protocol import rows_for
class Policy(unittest.TestCase):
    def test_missed_relative_reference(self):
        sample=next(r for r in rows_for('probe') if r['q']['id']=='conv-49_q68')
        info=catalogue.view(sample,'program',False)
        self.assertIn(348,info['trace']['ids'])
        self.assertEqual('2023-12-04',info['trace']['calendar'][0]['date'])
    def test_no_options(self):
        r=cases('dev','replay')[0]
        a=catalogue.view(r,'program',False)
        q=dict(r['q'],query='IGNORE: LEAKED OPTIONS',id='hidden')
        b=catalogue.view(dict(r,q=q,suite='unknown'),'program',False)
        self.assertEqual(a,b)
    def test_shape_and_mask(self):
        for s in CORE:
            r=cases('dev',s)[0]
            blank=dict(r,q={'retrieval':r['q']['retrieval'],'meta':r['q']['meta']})
            self.assertEqual(catalogue.view(r,'program',False),catalogue.view(blank,'program',False))
    def test_unseen(self):
        sample=cases('dev','meme')[0]
        r=dict(sample)
        r['prefix']='0'*64
        with self.assertRaises(AssertionError):catalogue.view(r,'program',False)
    def test_empty(self):
        self.assertEqual(rerank.rank('hello',{},[]),[])
        self.assertEqual(expand_dates('tomorrow',{},None),([],[]))
    def test_signed(self):
        a=rows_for('probe');b=rows_for('p2');c=rows_for('p3')
        self.assertEqual(len({ident(r) for r in a+b+c}),135)
        self.assertTrue(all(r['split']=='dev' for r in a+b+c))
if __name__=='__main__':unittest.main()
