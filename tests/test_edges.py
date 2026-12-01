import unittest

from framesift.core import Agent, BACKGROUND, Case, FormatError, Segment, project
from .test_agent import case


class InputAndDecisionTests(unittest.TestCase):
    def test_invalid_case_shapes(self):
        for raw in [None, [], 5, {}, {"frames": 12}]:
            with self.subTest(raw=raw), self.assertRaises(FormatError):
                Case.parse(raw)

    def test_invalid_fields(self):
        bad = [{"frames": False}, {"frames": 0}, {"frames": 10000001},
               {"offsets": [1]}, {"offsets": [0, 31]}, {"rates_bp": [100]},
               {"rates_bp": [10000, 0]}, {"segments": []}, {"segments": [None]},
               {"offsets": "all"}, {"rates_bp": [True, 10000]},
               {"segments": [{"start": 2, "end": 2, "label": "x"}]},
               {"segments": [{"start": 1, "end": 31, "label": "x"}]}]
        for change in bad:
            with self.subTest(change=change), self.assertRaises(FormatError):
                case(**change)

    def test_invalid_labels(self):
        for label in ["", "@other", "x ", "a\nb", "x"*81, 1]:
            with self.subTest(label=label), self.assertRaises(FormatError):
                case(segments=[dict(start=0, end=5, label=label)])

    def test_interval_order_and_overlap(self):
        for start in [1, 8]:
            with self.subTest(start=start), self.assertRaises(FormatError):
                case(segments=[dict(start=5, end=10, label="a"), dict(start=start, end=15, label="b")])

    def test_grid_limit_and_budgets(self):
        with self.assertRaises(FormatError):
            case(frames=300, segments=[dict(start=i, end=i+1, label="x") for i in range(300)],
                 offsets=list(range(101)))
        for budget in [0, 257, True]:
            with self.subTest(budget=budget), self.assertRaises(FormatError):
                Agent(case(), budget)

    def test_canonical_merge(self):
        c = case(segments=[dict(start=2, end=5, label="é"), dict(start=5, end=7, label="é")])
        self.assertEqual(project(c, 0, 10000), (Segment(2, 7, "é"),))

    def test_inadequate_fresh_frames(self):
        a = Agent(case(frames=1, offsets=[0], segments=[dict(start=0,end=1,label="x")]))
        a.observe("x")
        self.assertEqual(a.report()["status"], "insufficient_evidence")
        self.assertIsNone(a.next())
        self.assertNotIn("proposed_segments", a.report())

    def test_wrong_verification_with_known_label(self):
        a = Agent(case(offsets=[0]))
        a.observe(BACKGROUND)
        self.assertEqual(a.report()["status"], "inconsistent")
        with self.assertRaises(FormatError):
            a.observe("grab")

    def test_skipping_all_frames_never_confirms(self):
        a = Agent(case(), budget=100)
        while a.next():
            a.observe(None)
        frames = [r["frame"] for r in a.history]
        self.assertEqual(len(frames), len(set(frames)))
        self.assertEqual(a.report()["status"], "insufficient_evidence")

    def test_long_sparse_clip(self):
        a = Agent(case(frames=10000000), budget=20)
        while step := a.next():
            a.observe("grab" if 7 <= step["frame"] < 14 else BACKGROUND)
        self.assertEqual(a.report()["explanations"], [{"offset": 2, "rate_bp": 10000}])
