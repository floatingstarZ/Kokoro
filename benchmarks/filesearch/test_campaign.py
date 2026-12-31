import unittest
from pathlib import Path
from unittest.mock import patch
import tempfile,contextlib
import campaign,meter,engine,fscall,allowance
from fsdata import read

class Campaign(unittest.TestCase):
    def test_order(self):
        plan=list(campaign.steps([]))
        self.assertEqual(len(plan),len(set(plan)))
        self.assertEqual(plan[:2],[('test','Lite8'),('test','F8')])
        self.assertEqual(set(n for sp,n in plan if sp=='test'),set(n for sp,n in plan if sp=='confirm'))
        self.assertEqual(len(list(campaign.steps([],True))),len(plan)+2)
        with self.assertRaises(ValueError):list(campaign.steps(['extra_archive']))
    def test_admission_and_timer(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            observed=[]
            def fake_run(args):
                self.assertEqual(args,['locked.py','all','Mock','test','--run'])
                observed.append('check')
                engine.execute({'suite':'foo','q':{'id':'K'}},folder,None,'active',True)
            @contextlib.contextmanager
            def test_slot():
                observed.append('lease')
                yield 1
            def fake_exec(*_):
                for i in range(2):
                    with fscall.lease():pass
                return {'key':'ok'}
            with patch.object(meter,'OUT',folder),patch.object(engine,'execute',fake_exec),patch.object(fscall,'lease',test_slot),patch.object(allowance,'run',fake_run),patch('trial.outputs',return_value=folder):
                meter.run(['all','Mock','test','--run'])
            self.assertEqual(observed,['check','lease','lease'])
            path,=folder.rglob('*.json')
            record=read(path)
            self.assertEqual(record['id'],'foo__K')
            self.assertEqual(record['admitted'],2)
            self.assertGreater(record['duration_ns'],0)
    def test_no_live_bypass(self):
        for stage in ('audit','judge'):
            with self.assertRaises(AssertionError):meter.run([stage,'Mock','test','--run'])
        with self.assertRaises(AssertionError):meter.run(['all','Mock','test'])

if __name__=='__main__':unittest.main()
