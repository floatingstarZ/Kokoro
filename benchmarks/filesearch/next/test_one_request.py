import unittest
from unittest.mock import patch
import one_request as fast
from evidence import compact


class OneRequest(unittest.TestCase):
    def setUp(self):
        self.rows={i:dict(f=i,dt='2026-01-01',role='user',who='a',body='body %d'%i) for i in (1,2,3)}
        self.packets=[dict(body=compact(self.rows,a,{2}),trace=dict(ids=a,stars=[2])) for a in ([2,1],[2,3])]
        self.seen=[]
        def read(s,m,r,ids):
            self.seen.append(ids)
            return r,{'S%05d.json'%i:'receipt'+str(i) for i in ids}
        self.read=read

    def test_only_requested_traces(self):
        fast._verify(None,None,self.rows,self.packets,self.read)
        self.assertEqual(self.seen,[[1,2,3]])
        self.assertEqual(len(self.packets[0]['trace']['file_reads']),2)
        self.assertNotIn('S00001.json',self.packets[1]['trace']['file_reads'])
        self.assertNotIn('S00003.json',self.packets[0]['trace']['file_reads'])

    def test_different_archive(self):
        self.rows[3]['body']='unexpected'
        with self.assertRaises(AssertionError):
            fast._verify(None,None,self.rows,self.packets,self.read)

    def test_instruction_stays_fixed(self):
        def control(row,packet):
            return packet,'read '+packet['body']+' old-condition',{}
        with patch.object(fast.old.g2,'answer',control) as f:
            a,b=fast._requests({},*self.packets)
        self.assertEqual(a[0]['trace']['prompt_sha'],b[0]['trace']['prompt_sha'])
        self.assertNotEqual(a[1],b[1])
        self.assertTrue(b[1].endswith(' old-condition'))
