import unittest

from framesift.core import Agent, Case, FormatError, Segment, project


def case(**changes):
    raw = dict(frames=30, segments=[dict(start=5, end=12, label="grab")],
               offsets=[-2, 0, 2], rates_bp=[10000])
    return Case.parse(raw | changes)


class ProjectionTests(unittest.TestCase):
    def test_negative_offset_clips_at_zero(self):
        self.assertEqual(project(case(), -8, 10000), (Segment(0, 4, "grab"),))

    def test_positive_offset_clips_at_end(self):
        self.assertEqual(project(case(), 22, 10000), (Segment(27, 30, "grab"),))

    def test_half_frame_rounds_up(self):
        self.assertEqual(project(case(), 0, 5000), (Segment(3, 6, "grab"),))

    def test_collapsed_segment_disappears(self):
        self.assertEqual(project(case(), 0, 100), ())


class AgentTests(unittest.TestCase):
    def test_next_query_minimizes_largest_bucket(self):
        a = Agent(case(), budget=8)
        step = a.next()
        self.assertEqual(step["kind"], "diagnose")
        self.assertEqual(sorted(step["predictions"].values()), [1, 2])

    def test_bad_answer_rejected_without_spending_budget(self):
        a = Agent(case(), budget=2)
        original = a.next()
        with self.assertRaises(FormatError):
            a.observe("typo")
        self.assertEqual(a.next(), original)
        self.assertEqual(a.history, [])

    def test_budget_hides_patch(self):
        a = Agent(case(), budget=1)
        a.observe(None)
        self.assertEqual(a.report()["status"], "budget_exhausted")
        self.assertNotIn("proposed_segments", a.report())

    def test_other_action_contradicts_all(self):
        a = Agent(case(), budget=8)
        a.observe("@other")
        self.assertEqual(a.report()["status"], "inconsistent")
        self.assertNotIn("proposed_segments", a.report())

    def test_equivalent_explanations_preserved(self):
        a = Agent(case(offsets=[0], rates_bp=[9999, 10000]), budget=8)
        while step := a.next():
            f = step["frame"]
            a.observe("grab" if 5 <= f < 12 else "@background")
        result = a.report()
        self.assertEqual(result["status"], "confirmed")
        self.assertEqual(len(result["explanations"]), 2)
        self.assertFalse(result["changed"])
        self.assertEqual(len(a.history), 2)
