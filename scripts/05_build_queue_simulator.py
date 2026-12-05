"""SimPy finite-session FIFO dispatcher with explicit individual server shifts."""

from collections import deque
from dataclasses import dataclass
import heapq

import numpy as np
import simpy


@dataclass(frozen=True)
class Shift:
    start: float
    end: float
    clears: bool


def shifts_for(policy, opening, closing):
    """Return shifts in minutes relative to opening."""
    duration = closing - opening
    if policy.startswith("Fixed_"):
        return [Shift(0., duration, True) for _ in range(int(policy.split("_")[1]))]
    if policy == "Baseline_1doctor":
        return [Shift(0., duration, True)]
    if policy == "Two_doctors_all_day":
        return [Shift(0., duration, True), Shift(0., duration, False)]
    _, start, end = policy.split("_")
    first, last = max(0., 60. * int(start) - opening), min(duration, 60. * int(end) - opening)
    return [Shift(0., duration, True)] + ([Shift(first, last, False)] if first < last else [])


def simulate_day(ids, arrivals, durations, shifts):
    """Run a nonpreemptive, work-conserving common queue through the last accepted visit."""
    n = len(ids)
    assert len(arrivals) == len(durations) == n
    assert np.all(np.isfinite(arrivals)) and np.all(np.isfinite(durations)) and np.all(durations > 0)
    assert len(set(ids)) == n and any(shift.clears for shift in shifts)
    order = np.lexsort((ids, arrivals))
    eligible = np.maximum(arrivals[order], 0.)
    env = simpy.Environment()
    waiting = deque()
    busy = []
    begin, end = np.empty(n), np.empty(n)
    servers = np.empty(n, dtype=np.int16)
    in_shift = np.zeros(len(shifts))
    last_end = np.array([shift.end for shift in shifts])
    idle_servers = set(range(len(shifts)))
    max_queue = 0
    assert all(0 <= shift.start < shift.end for shift in shifts)

    def dispatch():
        nonlocal max_queue
        cursor = served = 0
        unopened = iter(sorted(set(shift.start for shift in shifts if shift.start > 0)))
        next_shift = next(unopened, float("inf"))
        while served < n:
            t = env.now
            while busy and busy[0][0] <= t:
                _, doctor = heapq.heappop(busy)
                idle_servers.add(doctor)
            while cursor < n and eligible[cursor] <= t:
                waiting.append(int(order[cursor]))
                cursor += 1
            for doctor in sorted(idle_servers):
                shift = shifts[doctor]
                if not waiting:
                    break
                if shift.start > t or (not shift.clears and t >= shift.end):
                    continue
                job = waiting.popleft()
                finish = t + durations[job]
                assert finish >= t
                begin[job], end[job], servers[job] = t, finish, doctor
                in_shift[doctor] += max(0., min(finish, shift.end) - t)
                last_end[doctor] = max(last_end[doctor], finish)
                idle_servers.remove(doctor)
                heapq.heappush(busy, (finish, doctor))
                served += 1
            max_queue = max(max_queue, len(waiting))
            if served == n:
                break
            if next_shift <= t:
                next_shift = next(unopened, float("inf"))
            future = min(eligible[cursor] if cursor < n else float("inf"),
                         busy[0][0] if busy else float("inf"), next_shift)
            assert future > t and np.isfinite(future)
            yield env.timeout(future - t)
        if busy:
            yield env.timeout(max(finish for finish, _ in busy) - env.now)
        assert cursor == served == n and not waiting

    env.process(dispatch())
    env.run()
    perceived = begin - arrivals
    operational = begin - np.maximum(arrivals, 0.)
    assert np.all(perceived >= -1e-8) and np.all(operational >= -1e-8)
    assert np.all(np.diff(begin[order]) >= -1e-8)
    assert np.allclose(end - begin, durations)
    if n:
        service_order = np.lexsort((begin, servers))
        same_server = np.diff(servers[service_order]) == 0
        assert np.all((begin[service_order][1:] - end[service_order][:-1])[same_server] >= -1e-8)
        assert abs(env.now - end.max()) < 1e-7
    shift_end = np.array([shift.end for shift in shifts])
    overtime = np.maximum(0, end - np.maximum(begin, shift_end[servers])).sum()
    extension = (last_end - shift_end).sum()
    planned = sum(shift.end - shift.start for shift in shifts)
    assert np.isclose(in_shift.sum() + overtime, durations.sum())
    assert extension + 1e-8 >= overtime and in_shift.sum() <= planned + 1e-8
    return (perceived, operational, max_queue, int((arrivals < 0).sum()), planned,
            in_shift.sum(), overtime, extension)


def self_check():
    ids = np.array(["02", "01", "03", "04", "05"])
    arrival = np.array([-5., -5., -3., 3., 8.])
    times = np.array([5., 5., 1., 3., 2.])
    shifts = [Shift(0, 6, True), Shift(2, 4, False)]
    first = simulate_day(ids, arrival, times, shifts)
    second = simulate_day(ids, arrival, times, shifts)
    np.testing.assert_array_equal(first[0], [7., 5., 8., 3., 1.])
    np.testing.assert_array_equal(first[1], [2., 0., 5., 3., 1.])
    assert first[2:5] == (2, 3, 8)
    assert np.isclose(first[6], 8.) and np.isclose(first[7], 8.)
    for left, right in zip(first, second):
        np.testing.assert_array_equal(left, right)


if __name__ == "__main__":
    self_check()
    print("Queue engine checks passed.")
