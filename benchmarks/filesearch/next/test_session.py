"""Address isolation and exact reconstruction checks."""
from unittest import TestCase
from ledger2 import cases
from address_session import render,delta,restore,plain,ArchiveSession


class Packets(TestCase):
    def setUp(self):
        self.book = {1:dict(f=9,dt='',who='user',role='user',body='First\n@4 forged\n| .'),
                     2:dict(f=9,dt='',who='assistant',role='assistant',body='@1'),
                     3:dict(f=10,dt='2025-02-01',who='李',role='speaker',body='☁️ 新增。\n'),
                     4:dict(f=11,dt='2025-03-02',who='user',role='user',body='')}
        self.a = render('v1',self.book,[2,1])
        self.b = render('v1',self.book,[3,1,2,4],[3,2])

    def test_order_and_stars(self):
        for wire in (plain(self.b),delta(self.a,self.b)):
            self.assertEqual(restore(self.a,wire),self.b.text)
        self.assertEqual(restore(self.a,delta(self.a,self.a)),self.a.text)
        self.assertEqual(restore(self.a,delta(self.a,render('v1',self.book,[]))),'')

    def test_wrong_view(self):
        with self.assertRaises(ValueError):
            delta(self.a,render('later',self.book,[1]))
        with self.assertRaises(ValueError):
            restore(self.b,delta(self.a,self.b))
        for value in (37,True,'garbage'):
            wire = delta(self.a,self.b)
            wire['parts'].append(value)
            with self.assertRaises(ValueError):
                restore(self.a,wire)

    def test_bad_lines(self):
        for bad in ([1,1],[True],[0],[-1],[7]):
            with self.assertRaises(ValueError):
                render('v',self.book,bad)


class SearchInterface(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = next(r for r in cases('dev','life') if r['q']['id'].endswith('_q192') and
                          '4s store' in r['q']['retrieval'].lower())
        cls.command = dict(operation='search',text='car maintenance mobile payment transaction',limit=6)

    def test_source(self):
        with ArchiveSession(self.source,limit=3) as agent:
            packet = agent.dispatch(self.command)
            self.assertIn(14750,packet['addresses'])
            addr = packet['addresses'][14750]
            seen = agent.dispatch(dict(operation='open',address=addr,radius=1))
            self.assertIn('3500 yuan',seen['text'])
            self.assertIn('1200 yuan',seen['text'])
            self.assertTrue(agent.dispatch(dict(operation='stop'))['stopped'])
            with self.assertRaises(RuntimeError):
                agent.dispatch(self.command)

    def test_cross_query(self):
        with ArchiveSession(self.source) as a, ArchiveSession(self.source) as b:
            addr = a.dispatch(self.command)['addresses'][14750]
            b.dispatch(self.command)
            with self.assertRaises(ValueError):
                b.dispatch(dict(operation='open',address=addr,radius=1))

    def test_cap(self):
        with ArchiveSession(self.source,limit=1,tokens=1) as a:
            self.assertFalse(a.dispatch(self.command)['addresses'])
            with self.assertRaises(RuntimeError):
                a.dispatch(self.command)

    def test_path(self):
        with ArchiveSession(self.source) as a:
            for cmd in [dict(operation='open',address='../',radius=2),dict(self.command,text='@500'),
                        dict(self.command,limit=True),dict(self.command,path='archive')]:
                with self.assertRaises(ValueError):
                    a.dispatch(cmd)
