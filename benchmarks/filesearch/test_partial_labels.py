import unittest
from unittest.mock import patch
import partial_labels as pl


class PartialLabels(unittest.TestCase):
    def test_dispatch(self):
        with patch.object(pl,'BASE') as old,patch.object(pl.transport.original,'ORIGINAL') as alt:
            for command in (['support.py','test','Lite8'],['meter.py','all','Lite8','confirm','--run'],
                            ['audit_eval.py','confirm','Lite8'],['locked.py','audit','Lite8','confirm']):
                pl.forward('Lite8',command,'file')
                old.assert_called_with('Lite8',command,'file')
            alt.assert_not_called()
            pl.forward('Lite8',['support.py','confirm','Lite8'],'file')
            alt.assert_called_once_with('Lite8',['partial_labels.py','annotate','Lite8'],'file')

    def test_reject_changes(self):
        key='gpt4_c27434e8_abs'
        raw=dict(question_id=key,question='Q',answer='The information provided is not enough.',
                 haystack_sessions=[[dict(role='user',content='text',has_answer=True)]])
        group={(1,1):[dict(body='text',role='user')]}
        self.assertEqual(pl.records(key,'Q',raw,1,group),([],[]))
        self.assertRaises(AssertionError,pl.records,key,'new question',raw,1,group)
        self.assertRaises(AssertionError,pl.records,key,'Q',dict(raw,answer='maybe'),1,group)
        self.assertRaises(AssertionError,pl.records,'another_abs','Q',raw,1,group)
        group[(1,1)][0]['body']='different'
        self.assertRaises(AssertionError,pl.records,key,'Q',raw,1,group)
