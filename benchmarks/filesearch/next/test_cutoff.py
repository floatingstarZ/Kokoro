import unittest
from cutoff import words,targets,SPAN
class Boundary(unittest.TestCase):
    def setUp(self):
        self.text=' '.join('word'+str(i) for i in range(SPAN+5))
        self.msg=words(self.text)
    def test_hit(self):
        mark=targets([],'',[('not','it'),self.msg])
        r=mark('Extra ! '+self.text.upper())
        self.assertTrue(r['hit'])
        self.assertEqual(r['first'],[1,0,1])
        self.assertEqual(r['longest']['length'],len(self.msg))
    def test_min(self):
        fn=targets([],'',[self.msg])
        self.assertFalse(fn(' '.join(self.msg[:SPAN-1]))['hit'])
        self.assertTrue(fn(' '.join(self.msg[:SPAN]))['hit'])
    def test_no_concatenation(self):
        fn=targets([],'',[self.msg[:6],self.msg[6:]])
        self.assertFalse(fn(self.text)['hit'])
    def test_history(self):
        self.assertFalse(targets([self.msg],'',[self.msg])(self.text)['hit'])
    def test_options(self):
        self.assertFalse(targets([],self.text,[self.msg])(self.text)['hit'])
    def test_no_future(self):
        self.assertFalse(targets([self.msg],self.text,[])(self.text)['hit'])
if __name__=='__main__':unittest.main()
