import unittest
from pathlib import Path
from unittest.mock import patch
import zflow,standard_reader,protocol
from fsdata import sha
class SingleReader(unittest.TestCase):
    def test_named_addition_only(self):
        code=(zflow.N/'audit_costs.py').read_text()
        old=code.replace('"k", "y", "z")','"k", "y")')
        self.assertEqual(sha(old.encode()),'728adcf837e9ea68307212b858f9b3fa54feed050fec19f90b69b6a6bc83d2bd')
    def test_closed(self):
        with protocol.control('test',False):
            with self.assertRaisesRegex(RuntimeError,'offline'):protocol.fscall.tr.invoke('not sent')
    def test_switches(self):
        self.assertEqual(zflow.arms(),{'ZFiles':{'W2std':['standard_reader','wide']},'ZArchive':{'HReplay':['standard_reader','archive']}})
        self.assertNotIn('replay',zflow.zproject.AVAILABLE)
    def test_tamper(self):
        def altered(row,body,style):
            return ('temporary '+body+('MORE' if body=='x' else 'LESS'),{})
        with patch.object(standard_reader,'prompt',altered):
            with self.assertRaises(AssertionError):standard_reader.render({},dict(body='x',trace={}))
    def test_outside(self):
        def fixed(row,body,style):
            return ('neutral '+body+' end',dict(format='simple'))
        with patch.object(standard_reader,'prompt',fixed):
            x=standard_reader.render({},dict(body='abc',trace={}))
            y=standard_reader.render({},dict(body='def',trace={}))
            self.assertEqual(x[0]['trace']['outside'],y[0]['trace']['outside'])
            self.assertEqual(x[2],y[2])
            self.assertNotEqual(x[1],y[1])
    def test_label_rejected(self):
        def fixed(row,body,style):return ('source '+body,{})
        with patch.object(standard_reader,'prompt',fixed):
            with self.assertRaises(AssertionError):standard_reader.render({},dict(body='question_category',trace={}))
if __name__=='__main__':unittest.main()
