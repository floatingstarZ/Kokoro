import copy
import json
import unittest

from kokoro.core import research_rsi


class ResearchRSITests(unittest.TestCase):
    def setUp(self):
        self.policy, self.method = research_rsi.initial()

    def test_functions_do_not_mutate_inputs(self):
        item = {"question": "合成问题", "evidence": [{"id": "syn-1", "text": "合成原句", "role": "user"}]}
        feedback = [{"item": item, "answer": "合成答案", "prediction": None}]
        before = copy.deepcopy((self.policy, self.method, item, feedback))
        research_rsi.choose(self.policy, item)
        research_rsi.propose(self.policy, self.method, 2)
        research_rsi.learn(self.method, feedback)
        self.assertEqual((self.policy, self.method, item, feedback), before)

    def test_initial_and_outputs_round_trip_as_json(self):
        policy, method = json.loads(json.dumps((self.policy, self.method), ensure_ascii=False))
        self.assertEqual((policy, method), (self.policy, self.method))
        proposed = research_rsi.propose(policy, method, 2)
        feedback = [{"item": {"question": "合成题", "evidence": []}, "answer": None, "prediction": None}]
        learned = research_rsi.learn(method, feedback)
        self.assertEqual(json.loads(json.dumps(proposed, ensure_ascii=False)), proposed)
        self.assertEqual(json.loads(json.dumps(learned, ensure_ascii=False)), learned)

    def test_zero_candidates_and_deduplication(self):
        self.assertEqual(research_rsi.propose(self.policy, self.method, 0), [])
        candidates = research_rsi.propose(self.policy, self.method, 8)
        serialized = [json.dumps(x, ensure_ascii=False, sort_keys=True) for x in candidates]
        self.assertLessEqual(len(candidates), 8)
        self.assertEqual(len(serialized), len(set(serialized)))

    def test_evidence_text_and_ids_do_not_leak_into_policy_or_method(self):
        sentinel_text = "synthetic-private-phrase-zebra-482"
        sentinel_id = "synthetic-id-cobalt-731"
        item = {
            "question": "合成查询",
            "evidence": [{"id": sentinel_id, "text": sentinel_text, "role": "user"}],
        }
        feedback = [{"item": item, "answer": "合成答复", "prediction": sentinel_id}]
        learned = research_rsi.learn(self.method, feedback)
        outputs = [self.policy, self.method, learned, *research_rsi.propose(self.policy, self.method, 4)]
        encoded = json.dumps(outputs, ensure_ascii=False)
        self.assertNotIn(sentinel_text, encoded)
        self.assertNotIn(sentinel_id, encoded)

    def test_empty_evidence_returns_no_source(self):
        self.assertIsNone(research_rsi.choose(research_rsi.note(), {"question": "合成问题", "evidence": []}))

    def test_explicit_same_task_retraction_supersedes_old_instruction(self):
        item = {
            "question": "今晚订位怎么选？",
            "evidence": [
                {"id": "old-seat", "text": "以后订位选靠窗。", "role": "user"},
                {"id": "retract-seat", "text": "我撤回刚才那条：以后订位不要靠窗。", "role": "user"},
            ],
        }
        result = research_rsi.choose(research_rsi.note(), item)
        self.assertNotEqual(result, "old-seat")

    def test_other_task_retraction_does_not_cancel_seat_instruction(self):
        item = {
            "question": "今晚订位怎么选？",
            "evidence": [
                {"id": "seat-rule", "text": "以后订位不要靠窗。", "role": "user"},
                {"id": "art-retract", "text": "我撤回海报配色要用蓝色的要求。", "role": "user"},
            ],
        }
        self.assertEqual(research_rsi.choose(research_rsi.note(), item), "seat-rule")

    def test_assistant_suggestion_is_not_user_evidence(self):
        item = {
            "question": "帮我订位。",
            "evidence": [{"id": "assistant-guess", "text": "你一直喜欢靠窗。", "role": "assistant"}],
        }
        self.assertNotEqual(research_rsi.choose(research_rsi.note(), item), "assistant-guess")


if __name__ == "__main__":
    unittest.main()
