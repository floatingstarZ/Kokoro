"""Offline tests of the independent, post-run Weekly receipt comparison."""
import unittest
from reconcile import capacity,parse_runs,check_windows,ts

AT='2026-12-30T22:35:00+08:00'
LATER='2026-12-30T22:35:20+08:00'


class Reconciliation(unittest.TestCase):
    def test_headroom(self):
        self.assertEqual([capacity(n) for n in (None,0,19,20,21,22,23,28,29,50)],
                         [0,0,0,0,1,8,24,24,64,64])

    def test_denied_initial_then_resume(self):
        logs=[f'Weekly {AT} None remaining % 0 calls admitted',
              f'Weekly {LATER} 48 remaining % 0 calls admitted','Admitted 2']
        r=parse_runs(logs)
        self.assertEqual([x['attempts'] for x in check_windows(r,[ts(LATER)]*2)],[0,2])

    def test_no_permission_after_cutoff(self):
        r=[([(AT,21,0),(LATER,20,1)],1)]
        check_windows(r,[ts(AT)])
        for remaining in (None,19,20):
            with self.assertRaises(AssertionError):
                check_windows([([(AT,remaining,0)],1)],[ts(AT)])
        with self.assertRaises(AssertionError):
            check_windows([([(AT,21,0)],2)],[ts(AT)]*2)

    def test_observation_clock_and_missing_receipt(self):
        r=[([(AT,40,0)],1)]
        for starts in ([],[ts(AT)-1],[ts(AT)+153],[ts(AT)]*2):
            with self.assertRaises(AssertionError):
                check_windows(r,starts)
        self.assertEqual(check_windows(r,[ts(AT)+15])[0]['last_start_s'],15)

    def test_one_check_per_attempt_close_to_stop(self):
        lines=[f'Weekly {AT} 21 remaining % 0 calls admitted',
               f'Weekly {LATER} 21 remaining % 1 calls admitted','Admitted 2']
        windows=check_windows(parse_runs(lines),[ts(AT),ts(LATER)])
        self.assertEqual([r['attempts'] for r in windows],[1,1])


if __name__=='__main__':
    unittest.main()
