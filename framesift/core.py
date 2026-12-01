"""Discrete active diagnosis for frame-indexed action spans."""
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from itertools import product

BACKGROUND = "@background"
OTHER = "@other"


class FormatError(ValueError):
    pass


def integer(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise FormatError(f"{name} must be an integer in [{low}, {high}]")
    return value


@dataclass(frozen=True, order=True)
class Segment:
    start: int
    end: int
    label: str


@dataclass(frozen=True)
class Case:
    frames: int
    segments: tuple
    offsets: tuple
    rates_bp: tuple

    @classmethod
    def parse(cls, data):
        keys = {"frames", "segments", "offsets", "rates_bp"}
        if not isinstance(data, dict) or set(data) != keys:
            raise FormatError("Expected exactly frames, segments, offsets, rates_bp")
        frames = integer(data["frames"], "frames", 1, 10_000_000)
        rows = data["segments"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= 2000:
            raise FormatError("Provide 1 to 2000 segments")
        segments = []
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"start", "end", "label"}:
                raise FormatError("Each segment needs start, end and label")
            start = integer(row["start"], "start", 0, frames - 1)
            end = integer(row["end"], "end", start + 1, frames)
            label = row["label"]
            if (not isinstance(label, str) or not label or len(label) > 80
                    or label != label.strip() or label.startswith("@") or not label.isprintable()):
                raise FormatError("Invalid label (leading @ is reserved)")
            if segments and start < segments[-1].end:
                raise FormatError("Segments must be ordered and non-overlapping")
            segments.append(Segment(start, end, label))

        def options(key, low, high):
            values = data[key]
            if not isinstance(values, list) or not 1 <= len(values) <= 129:
                raise FormatError(f"{key} needs 1 to 129 values")
            return tuple(sorted({integer(x, key, low, high) for x in values}))

        offsets = options("offsets", -frames, frames)
        rates = options("rates_bp", 1, 100_000)
        if 0 not in offsets or 10000 not in rates:
            raise FormatError("Include offset 0 and rate 10000 to test unchanged timing")
        if len(offsets) * len(rates) * len(segments) > 30000:
            raise FormatError("Search grid exceeds 30000 transform/segment pairs")
        return cls(frames, tuple(segments), offsets, rates)


def project(case, offset, rate):
    """Map source boundaries to video frames, clip and merge identical neighbors."""
    def boundary(frame):
        value = (frame * rate + 5000) // 10000 + offset
        return min(case.frames, max(0, value))

    result = []
    for row in case.segments:
        start, end = boundary(row.start), boundary(row.end)
        if start == end:
            continue
        if result and result[-1].end == start and result[-1].label == row.label:
            start = result.pop().start
        result.append(Segment(start, end, row.label))
    return tuple(result)


@dataclass
class Candidate:
    spans: tuple
    starts: tuple
    explanations: list

    def at(self, frame):
        index = bisect_right(self.starts, frame) - 1
        if index >= 0 and frame < self.spans[index].end:
            return self.spans[index].label
        return BACKGROUND


class Agent:
    def __init__(self, case, budget=12):
        self.case = case
        self.budget = integer(budget, "budget", 1, 256)
        groups = defaultdict(list)
        for offset, rate in product(case.offsets, case.rates_bp):
            groups[project(case, offset, rate)].append({"offset": offset, "rate_bp": rate})
        self.live = [Candidate(spans, tuple(s.start for s in spans), reasons)
                     for spans, reasons in groups.items()]
        self.initial = len(self.live)
        self.labels = sorted({s.label for s in case.segments} | {BACKGROUND, OTHER})
        self.history = []
        self._plan()

    def _intervals(self):
        # All surviving timelines have constant predictions between event boundaries.
        events = defaultdict(Counter)
        cuts = {0, self.case.frames}
        for h in self.live:
            for s in h.spans:
                events[s.start].update({BACKGROUND: -1, s.label: 1})
                events[s.end].update({s.label: -1, BACKGROUND: 1})
        used = {entry["frame"] for entry in self.history}
        for f in used:
            cuts.update((f, f + 1))
        cuts.update(events)
        cuts = sorted(cuts)
        counts = Counter({BACKGROUND: len(self.live)})
        for start, end in zip(cuts, cuts[1:]):
            counts.update(events.get(start, {}))
            if start not in used:
                yield start, end, {k: v for k, v in counts.items() if v}

    def _plan(self):
        self.pending = None
        checked = {e["answer"] for e in self.history
                   if e["kind"] == "verify" and e["answer"] is not None}
        checks = sum(e["kind"] == "verify" and e["answer"] is not None for e in self.history)
        if not self.live:
            self.status = "inconsistent"
            return
        if checks >= 2 and len(self.live) == 1:
            self.status = "confirmed"
            return
        if len(self.history) >= self.budget:
            self.status = "budget_exhausted"
            return

        best = None
        verifying = len(self.live) == 1
        for start, end, counts in self._intervals():
            width = end - start
            if verifying:
                label = next(iter(counts))
                score = (label in checked, label == BACKGROUND, -width, start)
            elif len(counts) > 1:
                # Minimize worst-case survivors, then expected survivors under a
                # uniform prior over distinct timelines. Prefer stable interiors.
                score = (max(counts.values()), sum(n*n for n in counts.values()), -width, start)
            else:
                continue
            if best is None or score < best:
                best = score
                self.pending = dict(kind="verify" if verifying else "diagnose",
                                    frame=(start + end - 1)//2, predictions=counts)
        self.status = "reviewing" if self.pending else "insufficient_evidence"

    def next(self):
        if self.pending:
            return dict(self.pending, predictions=dict(self.pending["predictions"]))
        return None

    def observe(self, answer):
        if self.pending is None:
            raise FormatError("Review has ended")
        if answer is not None and answer not in self.labels:
            raise FormatError("Unknown label. Use @other for an unlisted action")
        step = self.next()
        before = len(self.live)
        if answer is not None:
            self.live = [h for h in self.live if h.at(step["frame"]) == answer]
        self.history.append(dict(**step, answer=answer, before=before, after=len(self.live)))
        self._plan()

    def report(self):
        result = dict(status=self.status, budget=self.budget, initial_timelines=self.initial,
                      remaining_timelines=len(self.live), history=self.history.copy())
        if self.status == "confirmed":
            candidate = self.live[0]
            result.update(proposed_segments=[asdict(s) for s in candidate.spans],
                          explanations=list(candidate.explanations),
                          changed=candidate.spans != project(self.case, 0, 10000))
        return result
