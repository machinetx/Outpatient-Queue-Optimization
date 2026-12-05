"""Time-based hypothetical staffing costs and shift construction for Phase 4."""

from dataclasses import dataclass
from importlib import import_module
from math import isfinite

import numpy as np

engine = import_module("05_build_queue_simulator")


@dataclass(frozen=True)
class Coefficients:
    labor: float
    waiting: float
    overtime: float

    def __post_init__(self):
        assert all(isfinite(x) and x >= 0 for x in (self.labor, self.waiting, self.overtime))

    def total(self, planned_hours, patient_wait_hours, extension_hours):
        return (self.labor * planned_hours + self.waiting * patient_wait_hours
                + self.overtime * extension_hours)


def build_shifts(edges, counts):
    """Keep one clearing clinician and merge contiguous hours at each staffing level."""
    assert len(edges) == len(counts) + 1 and len(counts)
    assert edges[0] == 0 and all(isfinite(edge) for edge in edges)
    assert all(left < right for left, right in zip(edges, edges[1:]))
    assert all(type(count) is int and 1 <= count <= 4 for count in counts)
    # The Phase 3 engine infers its completion-tracking dtype from shift ends.
    edges = tuple(map(float, edges))
    shifts = [engine.Shift(edges[0], edges[-1], True)]
    for level in range(2, max(counts) + 1):
        active = [count >= level for count in counts]
        boundaries = [edge for edge, before, after in zip(edges, [False, *active], [*active, False])
                      if before != after]
        shifts.extend(engine.Shift(start, stop, stop == edges[-1])
                      for start, stop in zip(boundaries[::2], boundaries[1::2]))
    check_hours(edges, counts, shifts)
    return tuple(shifts)


def check_hours(edges, counts, shifts):
    assert np.isclose(sum(shift.end - shift.start for shift in shifts), np.dot(np.diff(edges), counts))
    for start, stop, count in zip(edges, edges[1:], counts):
        middle = (start + stop) / 2
        assert sum(s.start <= middle < s.end for s in shifts) == count


def day_metrics(ids, arrivals, durations, shifts):
    perceived, operational, _, _, planned, _, overtime, extension = engine.simulate_day(
        ids, arrivals, durations, shifts)
    np.testing.assert_allclose(perceived - operational, np.maximum(-arrivals, 0), atol=1e-8)
    assert extension >= overtime - 1e-8
    return planned / 60, perceived.sum() / 60, extension / 60, (perceived > 30).sum(), overtime / 60


def self_check():
    engine.self_check()
    shifts = build_shifts((0, 60, 180, 240), (1, 4, 2))
    values = day_metrics(np.array([1]), np.array([-5.]), np.array([250.]), shifts)
    np.testing.assert_allclose(values, (11, 5/60, 10/60, 0, 10/60))
    assert Coefficients(2, 3, 6).total(11, 5/60, 10/60) == 23.25


if __name__ == "__main__":
    self_check()
