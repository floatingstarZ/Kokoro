"""Local negative controls for service outages and partial MEME pairs. Never starts an agent."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import fscall
from allowance import Admission
from transport_campaign import hold,halt_on_error,forward
from spec_transport import meme_report


class TransportTest(unittest.TestCase):
    def test_stop_before_a_retry(self):
        for err in (ValueError('turn failed'),TimeoutError(),ValueError('quota'),RuntimeError('connection')):
            with self.subTest(err=err), TemporaryDirectory() as d:
                f=Path(d)/'STOP'
                gate=Admission([],lambda:dict(at='t',weekly=60),f,lambda x:None)
                gate.take()
                with patch.object(fscall.tr,'invoke',side_effect=err),halt_on_error(f):
                    with self.assertRaises(type(err)):fscall.tr.invoke()
                self.assertTrue(f.exists())
                with self.assertRaises(RuntimeError):gate.take()
                self.assertEqual(gate.admitted,1)
                before=f.read_text()
                hold(f,'other reason')
                self.assertEqual(before,f.read_text())

    def test_success_unchanged(self):
        with TemporaryDirectory() as d:
            f=Path(d)/'STOP'
            expected={'status':'ok'}
            with patch.object(fscall.tr,'invoke',return_value=expected),halt_on_error(f):
                self.assertIs(fscall.tr.invoke(),expected)
            self.assertFalse(f.exists())

    def test_gated_commands(self):
        with patch('resume_campaign.ORIGINAL') as call:
            for sp in ('test','confirm'):
                forward('Spec',['meter.py','all','Spec',sp,'--run'],'log')
                call.assert_called_with('Spec',['transport_campaign.py','live','Spec',sp],'log')
            forward('Spec',['locked.py','audit','Spec','test'],'log')
            call.assert_called_with('Spec',['transport_campaign.py','offline'],'log')
            forward('Flex',['locked.py','audit','Flex','confirm'],'log')
            call.assert_called_with('Flex',['locked.py','audit','Flex','confirm'],'log')

    def test_missing_either_gate(self):
        shared=dict(task='Abs',episode=2,hop=2,entity_values={'k':'v'})
        keys={'p':dict(phase='before',**shared),'q':dict(phase='after',before_id='p',**shared)}
        for absent in ({'p'},{'q'},{'p','q'}):
            good={k:v for k,v in keys.items() if k not in absent}
            refs={k:dict(request_sha256=k) for k in good}
            judged={'meme__'+k:dict(out={'judgment':{'correct':True}}) for k in good}
            z=meme_report(keys,(refs,good,refs,refs,refs),judged,absent)
            row=z['rows']['q']
            self.assertEqual(z['tasks']['Abs'],dict(n=1,correct=0))
            self.assertFalse(row['correct'])
            self.assertTrue(row['invalid'])
            self.assertEqual(row['before_pass'],None if 'p' in absent else True)
            self.assertEqual(row['after_pass'],None if 'q' in absent else True)

    def test_non_gated_loss(self):
        keys={'u':dict(phase='after',task='Tr',before_id=None)}
        z=meme_report(keys,({},{},{},{},{}),{},set(keys))
        self.assertEqual(z['tasks']['Tr'],dict(n=1,correct=0))
        self.assertIsNone(z['rows']['u']['after_pass'])
