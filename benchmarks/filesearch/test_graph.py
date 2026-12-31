import unittest
from stategraph import assign,propagate,graph_view
from stateview import applies
def item(name,source,parent='',promise=0,changed=0,removed=0):
    return dict(field=name,original=source,depends_on=parent,promise=promise,changed=changed,removed=removed)
def example():
    return {i:dict(body=text,role='user',nt=len(text),p=0) for i,text in enumerate([
        'We are based in A.', 'Destination depends on office, currently A1.',
        'Floor is determined by destination, currently F1.',
        'If office changes, destination will be B1.',
        'If destination changes, floor will be F2.',
        'The office moved.', 'Forget the floor.', 'The office moved again.'],1)}
class GraphTest(unittest.TestCase):
    def setUp(self):
        self.rows=example()
        self.nodes=[item('office',1,changed=6),item('destination',2,'office',4),item('floor',3,'destination',5)]
    def solve(self):
        groups,reject=assign(self.nodes,self.rows)
        self.assertEqual(reject,[])
        return propagate(groups)
    def test_path(self):
        st=self.solve()
        self.assertEqual((st['floor']['source'],st['floor']['event']),(5,6))
        self.assertEqual(st['destination']['source'],4)
    def test_untriggered(self):
        self.nodes[0]['changed']=0
        self.assertEqual(self.solve()['floor']['source'],3)
    def test_missing_transition(self):
        self.nodes[1]['promise']=0
        self.assertEqual(self.solve()['destination']['state'],'unknown after change')
        self.assertEqual(self.solve()['floor']['source'],5)
    def test_order(self):
        self.nodes[0]['changed']=3
        self.assertEqual(self.solve()['destination']['state'],'unknown after change')
    def test_direct_wins(self):
        self.nodes[2]['changed']=8
        self.assertEqual(self.solve()['floor']['source'],8)
    def test_remove(self):
        self.nodes[2]['removed']=7
        out=self.solve();self.assertEqual(out['floor']['source'],0)
        txt,ids=graph_view(self.rows,out,'floor')
        self.assertNotIn('F2',txt);self.assertNotIn(3,ids)
    def test_cycle(self):
        self.nodes[0]['depends_on']='floor'
        self.assertTrue(all(v['state']=='unresolved cycle' for v in self.solve().values()))
    def test_range(self):
        self.assertFalse(assign([item('bad',45)],self.rows)[0])
    def test_marker(self):
        value,errors=assign([item('bad',1,promise=6,removed=6)],self.rows)
        self.assertEqual(len(errors),2)
        self.assertEqual((value['bad']['promise'],value['bad']['removed']),(0,0))
    def test_gate(self):
        self.assertTrue(applies(self.rows));self.assertFalse(applies({1:self.rows[1]}))
if __name__=='__main__':unittest.main()
