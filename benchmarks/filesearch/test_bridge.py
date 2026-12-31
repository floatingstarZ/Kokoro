import unittest
from bridge_search import ARMS, Book, parse, question_terms
from bridge_eval import compare


class BridgeTest(unittest.TestCase):
    def test_generic(self):
        self.assertEqual(parse('X was born in the city of Malmö.')[1],'Malmö')
        self.assertEqual(parse('The author of D is L. M. Y.')[1],'L. M. Y')
        self.assertEqual(parse('Unstructured text goes here.')[1],'')
        self.assertEqual(parse('X is a citizen of Norway.')[0],parse('X is a citizen of Chile.')[0])

    def test_literal(self):
        self.assertEqual(question_terms('Who is "35"?'),['35','35'])
        self.assertEqual(question_terms("Who is 'Blue Jay'?")[0],'blue jay')
        self.assertNotIn('s work',question_terms("Jane's work in Lou's book"))

    def test_version_jump(self):
        b=Book("header\n0. Beta is Cedar.\n1. Alpha is Beta.\n2. Alpha is Delta.\n3. Delta is Green.\n4. Green is Quartz.")
        self.addCleanup(b.close)
        self.assertIn(1,b.search('Alpha','lexical')['output'])
        self.assertEqual(b.search('Alpha','latest')['output'],[2])
        result=b.search('Alpha','bridge')
        self.assertEqual(result['output'],[2,3,4])
        self.assertEqual(result['searches'],3)
        self.assertEqual(result['trace'][1]['match'],'"delta"')

    def test_limits(self):
        b=Book("header\n"+"\n".join(str(i)+'. Alpha '+str(i)+' is ' + ('test '*240) for i in range(17)))
        self.addCleanup(b.close)
        for a in ARMS:
            r=b.search('Alpha, "beta"* OR (((??',a)
            self.assertLessEqual(r['tokens'],512)
            self.assertLess(len(r['output']),3)
            self.assertEqual(r['tokens'],len(b.enc.encode_ordinary(r['text'])))
            self.assertEqual(b.search('who is?',a)['output'],[])
        self.assertRaises(ValueError,b.search,'abc','bad')
        self.assertRaises(ValueError,Book,'head\n1. Invalid')

    def test_paired(self):
        c=[dict(choices=dict(x=dict(complete=a),y=dict(complete=b))) for a,b in [(0,1),(1,0),(0,0)]]
        q=compare(c,'x','y')
        self.assertEqual((q['won'],q['tied'],q['lost'],q['net']),(1,1,1,0))
