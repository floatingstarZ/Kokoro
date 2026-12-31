"""Small offline checks for the descriptive source audit and dashboard arithmetic."""
import unittest
from source_audit import reach, summarize
from source_routes import ranks
from source_dev import choose
from delta_view import decomposition


class SourceAuditTest(unittest.TestCase):
    def test_cover_is_all_sessions_not_any_hit(self):
        required={'a','b'}
        self.assertEqual(reach(['a','a','d'],required),'some')
        self.assertEqual(reach(['a','b','c'],required),'all')
        self.assertEqual(reach(['c','d'],required),'none')

    def test_post_score_cohorts(self):
        data=[dict(source='unresolved'),
              dict(source='mapped',depth=dict(retained='all',retrieved='all',
                   shortlist='some',delivered='some'),first_gap='shortlist',
                   native=0,file=1,file_lines='some',file_sessions='all'),
              dict(source='mapped',depth=dict(retained='all',retrieved='all',
                   shortlist='all',delivered='all'),first_gap='none',
                   native=0,file=0,file_lines='all',file_sessions='all')]
        s=summarize(data)
        self.assertEqual((s['inputs'],s['mapped']),(3,2))
        self.assertEqual((s['missed_none'],s['missed_shortlist']),(1,1))
        self.assertEqual((s['file_sessions'],s['file_lines']),(2,1))

    def test_rrf_first_is_not_rrf_winner(self):
        a=dict(node_id='b',source_ranks=dict(bm25_rank=1,semantic_rank=3),rrf_score=1/61+1/63)
        z=dict(node_id='a',source_ranks=dict(semantic_rank=1),rrf_score=1/61)
        winners,lookup=ranks(dict(rrf_merged=[a,z]))
        self.assertEqual(winners,dict(semantic='a',bm25='b'))
        self.assertLess(lookup['a']['rrf_score'],lookup['b']['rrf_score'])
        with self.assertRaises(AssertionError):
            ranks(dict(rrf_merged=[a,dict(z,rrf_score=.08)]))
        with self.assertRaises(AssertionError):
            ranks(dict(rrf_merged=[a,z,dict(z,node_id='c')]))

    def test_shared_call_decomposition(self):
        def model(tokens):
            return dict(rows=2,costs=dict(all=dict(search=dict(calls=1),with_judge_calls=dict(sum=5),
                   with_judge_totalTokens=dict(sum=tokens),answer_wall=dict(p95=1))))
        d=dict(methods={n:model(t) for n,t in zip(['Lite8','Q8','F8','Flex','FlexF'],[21,13,12,38,37],strict=True)},pairs={})
        for p,z in [('Lite8~F8',.06),('Q8~F8',.02),('Lite8~Q8',.04),('FlexF~F8',.05),
                    ('Lite8~FlexF',.01),('Flex~FlexF',.02)]:
            d['pairs'][p]=dict(core=dict(delta=z,ci=[0,.1],win=1,tie=1,loss=0,n=2))
        dist=decomposition(d)
        self.assertEqual(dist['Lite8~FlexF']['token_delta'],-8)
        d['pairs']['Flex~FlexF']['core']['delta']=.03
        with self.assertRaises(AssertionError):
            decomposition(d)

    def test_fixed_shortlist_and_same_trigger(self):
        for n in (0,1,15,16,17,19,250):
            originals=[str(i) for i in range(n)]
            for semantic in [None,*originals]:
                r=choose(originals,semantic)
                self.assertEqual(r['base'],originals[:16])
                if semantic is None or semantic in r['base']:
                    self.assertEqual(r['guard'],r['base'])
                    self.assertEqual(r['border'],r['base'])
                else:
                    self.assertEqual(r['guard'],originals[:15]+[semantic])
                    self.assertEqual(r['border'],originals[:15]+[originals[16]])


if __name__=='__main__':
    unittest.main()
