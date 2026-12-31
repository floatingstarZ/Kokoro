import tempfile,unittest
from pathlib import Path
from allowance import Admission
class TestAdmission(unittest.TestCase):
    def test_cutoff(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'STOP'
            it=iter([21,20]);log=[]
            guard=Admission(['test'],lambda:dict(at='test',weekly=next(it)),path,log.append)
            guard.take()
            with self.assertRaisesRegex(RuntimeError,'20%'):guard.take()
            with self.assertRaises(RuntimeError):guard.take()
            self.assertTrue(path.exists())
            self.assertEqual([x['weekly'] for x in log],[21,20])
            self.assertEqual(guard.admitted,1)
    def test_already_below_cutoff(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'STOP'
            guard=Admission([],lambda:dict(at='test',weekly=19),path,lambda x:None)
            with self.assertRaisesRegex(RuntimeError,'20%'):guard.take()
            self.assertTrue(path.exists())
            self.assertEqual(guard.admitted,0)
    def test_notice(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'STOP'
            guard=Admission([],lambda:dict(at='test',weekly=70),path,lambda x:None)
            guard.take();path.touch()
            with self.assertRaises(RuntimeError):guard.take()
            self.assertEqual(guard.admitted,1)
    def test_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            guard=Admission([],lambda:dict(at='test',weekly=None),Path(d)/'STOP',lambda x:None)
            with self.assertRaises(RuntimeError):guard.take()
            self.assertEqual(guard.admitted,0)
if __name__=='__main__':unittest.main()
