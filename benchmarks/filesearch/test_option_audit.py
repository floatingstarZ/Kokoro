"""No live data. Negative controls for the retrospective PersonaMem diagnostic."""
from unittest import TestCase
from copy import deepcopy
from option_audit import phrases,hints,summarize


class OptionAuditTests(TestCase):
    def test_alternatives_not_duplicates(self):
        options=['(a) A winter storm. A winter storm.', '(b) More like summer.', '(c) Well.', '(d) No.']
        words={1:('user','A winter storm')}
        self.assertFalse(hints('',options,words))
        options[-1]='(d) A winter storm?'
        self.assertEqual(hints('',options,words),{1:{('a','winter','storm')}})
        self.assertFalse(hints('A WINTER, storm!',options,words))
        self.assertFalse(hints('',options,{1:('assistant','A winter storm')}))
        self.assertFalse(hints('',options,{1:('user','A winter'),2:('user','storm')}))
        self.assertFalse(phrases('tiny red ones'))

    def test_response_and_context_separated(self):
        def arm(a):
            return dict(seen={'user':1,'assistant':1},shared=0,answer=a,correct=a=='a',context='same',
                        calls='none',reader=a,segments='1,2',body='answer context')
        def row(left,right):
            return dict(methods={'F8':arm(left),'OF8':arm(right)},available={'user':2,'assistant':1,'system':1},
                        target='a',task='facts',person='u',shared=1)
        rows={i:row(x,y) for i,(x,y) in enumerate(('aa','ab','ca','bd','cc'))}
        data=summarize(rows,('F8','OF8'))
        s=data['templates']['F8']
        self.assertEqual((s['changed'],s['main_only'],s['original_only'],s['changed_both_wrong']),(3,1,1,1))
        self.assertEqual((s['neither'],s['both'],s['changed_users']),(2,1,1))
        self.assertEqual(data['methods']['F8']['counts']['unseen_correct'],2)
        for k in ('calls','body','segments','context'):
            bad=deepcopy(rows)
            bad[1]['methods']['OF8'][k]='different'
            with self.assertRaises(AssertionError):
                summarize(bad,('F8','OF8'))
