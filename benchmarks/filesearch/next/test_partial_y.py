import unittest
from copy import deepcopy
from partial_y import records,KEY


class Abstention(unittest.TestCase):
    def setUp(self):
        turn = dict(content='partial',role='user',has_answer=True)
        self.history = dict(question_id=KEY,question_type='multi-session',question='both?',
            answer='The information provided is not enough.',answer_session_ids=['a','b'],
            haystack_sessions=[[] for _ in range(48)])
        self.history['haystack_sessions'][22] = [turn]
        self.groups = {(23,1):[dict(role='user',body='par'),dict(role='user',body='tial')]}

    def test_preserve(self):
        original = deepcopy(self.history)
        self.assertEqual(records(KEY,'both?',self.history,48,self.groups),([],[]))
        self.assertEqual(self.history,original)

    def test_wrong_history(self):
        for key,value in [('answer','a'),('question','other?'),('question_type','single-session'),
                          ('question_id','other_abs'),('answer_session_ids',['one'])]:
            with self.subTest(key=key),self.assertRaises(AssertionError):
                records(KEY,'both?',{**self.history,key:value},48,self.groups)
        for change in (dict(has_answer=False),dict(role='assistant'),dict(content='different')):
            with self.subTest(change=change),self.assertRaises(AssertionError):
                h = deepcopy(self.history)
                h['haystack_sessions'][22][0].update(change)
                records(KEY,'both?',h,48,self.groups)
        with self.assertRaises(AssertionError):
            records(KEY,'both?',self.history,48,{**self.groups,(3,5):[]})
