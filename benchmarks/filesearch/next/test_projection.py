import unittest
from zproject import sanitize
from paircheck import check_projection,sha
class Archive(unittest.TestCase):
    def test_no_truncation(self):
        marker='_mentioned: Saturday'
        raw='comment\n'+marker+' · chunk: beam-100k-u13_13_s1_12_9_'
        self.assertEqual(sanitize('beam',dict(user='13'),raw),('comment\n'+marker+'_',1))
    def test_no_incidental_change(self):
        raw='A chunk: appears in text.'
        self.assertEqual(sanitize('beam',dict(user='77'),raw),(raw,0))
    def test_foreign(self):
        raw='_mentioned: date · chunk: beam-100k-u44_44_s1_12_9_'
        text,n=sanitize('beam',dict(user='7'),raw)
        self.assertEqual(n,0)
        with self.assertRaises(ValueError):
            check_projection(dict(query_id='q1',query_sha=sha('question'),context=text),qid='q1',query_sha=sha('question'),clean_sha=sha(text))
    def test_body_field(self):
        with self.assertRaises(ValueError):
            sanitize('beam',dict(user='2'),'untrusted · chunk: beam-100k-u2_2_s1_12_9_')
    def test_no_persona(self):
        with self.assertRaises(ValueError):sanitize('replay',dict(user='2'),'something')
    def test_extra(self):
        with self.assertRaises(ValueError):
            check_projection(dict(query_id='q1',query_sha=sha('q'),context='text',answer='foo'),qid='q1',query_sha=sha('q'),clean_sha=sha('text'))
if __name__=='__main__':unittest.main()
