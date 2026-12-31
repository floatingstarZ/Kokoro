from unittest import TestCase
from defer_rule import uncertainty


class Deferral(TestCase):
    def test_explicit(self):
        for v in ("I can’t tell.", "The time wasn't recorded.", "The record does not explicitly show that.",
                  "Insufficient details.", "There is no clear mention.", "I don't know.", "Not enough context"):
            self.assertTrue(uncertainty(v),v)
    def test_negative(self):
        for v in ("No.", "b", "Yes, yesterday.", "I have enough information.", "The appointment was cancelled."):
            self.assertFalse(uncertainty(v),v)
    def test_type(self):
        with self.assertRaises(TypeError):
            uncertainty({'question':'x','answer':'no','score':0})
