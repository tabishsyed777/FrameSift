"""Run reproducible audits with an independent, dense per-frame reference."""
import json
import random
from collections import Counter
from fractions import Fraction
from itertools import product
from math import floor
from statistics import median

from framesift.__main__ import EXAMPLES
from framesift.core import Agent, BACKGROUND, Case, OTHER


def dense_reference(case, offset, rate):
    labels = [BACKGROUND] * case.frames
    for s in case.segments:
        # Intentionally independent of the sparse projection used by the agent.
        lo, hi = (floor(Fraction(t * rate, 10000) + Fraction(1, 2)) + offset
                  for t in (s.start, s.end))
        for f in range(max(0, lo), min(hi, case.frames)):
            labels[f] = s.label
    return tuple(labels)


def run_case(case, truth, budget=24):
    a = Agent(case, budget)
    while step := a.next():
        a.observe(truth[step["frame"]])
    return a.report()


def exact(report, truth):
    if report["status"] != "confirmed":
        return False
    labels = [BACKGROUND] * len(truth)
    for s in report["proposed_segments"]:
        labels[s["start"]:s["end"]] = [s["label"]] * (s["end"] - s["start"])
    return tuple(labels) == truth


def fixture():
    return Case.parse(json.loads((EXAMPLES / "pick_place.json").read_text()))


def seeded_cases(count=240):
    rng = random.Random(14259)
    for _ in range(count):
        n = rng.randint(55, 140)
        pts = sorted(rng.sample(range(1, n), 10))
        rows = [dict(start=l, end=r, label=rng.choice(["grasp", "carry", "release"]))
                for l, r in zip(pts[::2], pts[1::2])]
        case = Case.parse(dict(frames=n, segments=rows, offsets=[-6, -3, 0, 3, 6],
                               rates_bp=[9000, 9500, 10000, 10500, 11000]))
        offset, rate = rng.choice(case.offsets), rng.choice(case.rates_bp)
        yield case, dense_reference(case, offset, rate)


def summarize(cases):
    results = Counter()
    reviews = []
    for case, truth in cases:
        report = run_case(case, truth)
        status = report["status"]
        outcome = ("exact" if exact(report, truth) else "wrong") if status == "confirmed" else status
        results[outcome] += 1
        reviews.append(len(report["history"]))
    return dict(outcomes=dict(results), cases=len(reviews), median_reviews=median(reviews),
                max_reviews=max(reviews))


def localized_errors():
    case = fixture()
    base = dense_reference(case, 5, 11000)
    outcomes = Counter()
    for f in range(case.frames):
        truth = base[:f] + (OTHER,) + base[f+1:]
        report = run_case(case, truth)
        outcomes[report["status"]] += 1
    return dict(outcomes)


def evaluate():
    case = fixture()
    grid = ((case, dense_reference(case, off, rate)) for off, rate in product(case.offsets, case.rates_bp))
    return dict(demo_grid=summarize(grid), seeded_clips=summarize(seeded_cases()),
                isolated_one_frame_errors=localized_errors())


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
