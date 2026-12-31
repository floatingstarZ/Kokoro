from collections import Counter
import itertools,unittest
from unittest.mock import patch
import fastgate,flex,flexfixed,general,g4
from protocol import rows_for
from retrieve import connect,table
class Metadata(unittest.TestCase):
    def test_thresholds(self):
        for shape,who,n,nt in itertools.product(
            ('plain','profile','named','articles','examples','stream','prose'),
            (('system','user'),('user',),('speaker','assistant'),('speaker',),('assistant',)),
            (1,5,2500,2501), (0,1,10,285,310,450,1000)):
            rows={i:dict(role=who[i%len(who)],nt=nt) for i in range(n)}
            roles=Counter(z['role'] for z in rows.values())
            meta=dict(shape=shape,total=n*nt)
            full=dict(archive=meta['total'],records=n,
                      interleaved=g4.scope(meta,rows,general.profile(meta,rows),'')=='scattered')
            derived=fastgate.route_inputs(shape,{k:(v,v*nt) for k,v in roles.items()},g4.CAP)
            self.assertEqual(full,derived)
            for module in (flex,flexfixed):self.assertEqual(module.choose(full),module.choose(derived))
    def test_exact_edges(self):
        for v,expected in [(650,False),(651,True)]:
            self.assertEqual(fastgate.route_inputs('plain',{'user':(1,v-17)},1000)['interleaved'],expected)
        for v,expected in [(1000,False),(1001,True)]:
            self.assertEqual(fastgate.route_inputs('plain',{'speaker':(1,v-12)},1000)['interleaved'],expected)
        for v,path in [(47000,'GF2'),(47001,'W2')]:
            self.assertEqual(flex.choose(fastgate.route_inputs('plain',{'system':(1,v-26)},1000)),path)
    def test_no_query_or_label(self):
        for r in rows_for('quick'):
            masked={k:r[k] for k in ('bank','view','prefix','n')}
            self.assertEqual(fastgate.inspect(r),fastgate.inspect(masked))
    def test_bad_prefix(self):
        with self.assertRaises(AssertionError):fastgate.inspect(dict(rows_for('quick')[0],prefix='not-a-prefix'))
if __name__=='__main__':unittest.main()
