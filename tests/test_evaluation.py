import unittest
from collections import Counter
from itertools import product

from framesift.core import Agent
from .evaluation import dense_reference, evaluate, fixture, seeded_cases


class EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = evaluate()

    def test_every_demo_transform_recovers_exact_timeline(self):
        self.assertEqual(self.results["demo_grid"]["outcomes"], {"exact": 35})

    def test_seeded_clips_recover_exact_timeline(self):
        self.assertEqual(self.results["seeded_clips"]["outcomes"], {"exact": 240})

    def test_localized_error_detection_matches_actual_frame_coverage(self):
        result = self.results["isolated_one_frame_errors"]
        self.assertEqual(result, {"inconsistent": 5, "confirmed": 139})

    def test_sparse_policy_agrees_with_exhaustive_dense_minimax(self):
        for case, truth in seeded_cases(20):
            viable = {dense_reference(case, x, r) for x,r in product(case.offsets, case.rates_bp)}
            a = Agent(case, budget=24)
            used = set()
            while step := a.next():
                f = step["frame"]
                self.assertNotIn(f, used)
                self.assertEqual(step["predictions"], Counter(row[f] for row in viable))
                if step["kind"] == "diagnose":
                    def score(i):
                        c = Counter(row[i] for row in viable)
                        return (max(c.values()), sum(n*n for n in c.values()))
                    self.assertEqual(score(f), min(score(i) for i in range(case.frames) if i not in used))
                used.add(f)
                a.observe(truth[f])
                viable = {row for row in viable if row[f] == truth[f]}
                self.assertEqual(len(a.live), len(viable))

    def test_changing_answer_changes_the_next_question(self):
        a, b = Agent(fixture()), Agent(fixture())
        answers = list(a.next()["predictions"])
        a.observe(answers[0])
        b.observe(answers[1])
        self.assertNotEqual(a.next()["frame"], b.next()["frame"])
