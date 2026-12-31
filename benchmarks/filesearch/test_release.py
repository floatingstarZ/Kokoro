"""In-memory counterexamples for report checks. No model, service or production data."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pin_report
from cost_plot import point


class CheckPacket(unittest.TestCase):
    def setUp(self):
        self.run_row=dict(split='confirm',arm='A',polls=[dict(attempts=1,remaining=21)])
        self.usage=dict(final=True,stop=20,trials=[self.run_row],total=dict(attempts=1),attempts_by_slot={'7':1})
        self.prior=dict(all_rpc='h',formal={'A/confirm':[2,30]},logical={'judge':1,'reader':1})
        self.ledger=dict(all_sealed=True,folders=['A/confirm'],first_reference={'A/confirm':{'logical':2}},
                         logical=self.prior['logical'],sha='h')
        self.cell=dict(with_judge_calls={'sum':2},with_judge_totalTokens={'sum':30})
        self.tables={'confirm':{'methods':{'A':{'costs':{'all':self.cell}}}}}

    def validate(self):
        self.prior['usage']=pin_report.canon(self.usage)
        pin_report.audit_calls(self.ledger,self.prior,self.usage,self.tables)

    def test_boundary_and_disabled_gate(self):
        self.validate()
        for value in [20,19,None]:
            self.run_row['polls'][0]['remaining']=value
            with self.assertRaises(AssertionError):self.validate()
        self.run_row['polls'][0]['remaining']=21
        self.usage['stop']=10
        with self.assertRaises(AssertionError):self.validate()

    def test_mismatched_physical_calls(self):
        self.usage['attempts_by_slot']={'8':1}
        with self.assertRaises(AssertionError):self.validate()
        self.usage['attempts_by_slot']={'0':2}
        with self.assertRaises(AssertionError):self.validate()

    def test_mismatched_cost_and_raw_hash(self):
        self.cell['with_judge_totalTokens']['sum']=29
        with self.assertRaises(AssertionError):self.validate()
        self.cell['with_judge_totalTokens']['sum']=30
        self.ledger['sha']='changed'
        with self.assertRaises(AssertionError):self.validate()

    def test_partial_replay_cannot_pass(self):
        with TemporaryDirectory() as d,patch.object(pin_report,'OUT',Path(d)):
            logs=Path(d)/'logs'
            logs.mkdir()
            (logs/'replay-control.log').write_text('t test F8 replayed\n')
            other=logs/'replay-all.log'
            other.write_text('t confirm A replay\n')
            tasks=[self.run_row,dict(split='test',arm='F8')]
            with self.assertRaises(AssertionError):pin_report.replay_proofs(tasks)
            other.write_text('t confirm A replayed\n')
            self.assertEqual(len(pin_report.replay_proofs(tasks)),2)

    def test_plot_uses_per_suite_cost(self):
        def cost(n):
            return dict(cases=n,search={},reader={'calls':n},judge={'calls':1},
                        with_judge_calls={'sum':n+1},with_judge_totalTokens={'mean':n+4},
                        answer_totalTokens={'mean':n+3},answer_wall={'p95':n+2},memory={'mean':n+1})
        m=dict(scores={'core':.75,'beam':.5},costs={'all':cost(10),'beam':cost(2)})
        self.assertEqual(point(m,'core')['n'],10)
        self.assertEqual(point(m,'beam'),dict(score=50,total=6,inference=5,p95=4,window=3,calls=[0,2,1],n=2))
        m['costs']['beam']['judge']['calls']=2
        with self.assertRaises(AssertionError):point(m,'beam')


if __name__=='__main__':unittest.main()
