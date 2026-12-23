"""Doctor policies use only observed state, never future service requirements."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Rules:
    early: float = 15
    grace: float = 10
    first_weight: int = 2
    return_weight: int = 1
    k: int = 2
    delay: float = 10
    max_calls: int = 3
    protection: float = 30

    def __post_init__(self):
        if min(self.first_weight, self.return_weight, self.max_calls) < 1 or min(
                self.k, self.grace, self.early, self.delay, self.protection) < 0:
            raise ValueError("Invalid policy settings")


def late(patient, rules):
    return patient.appointment is not None and patient.arrival > patient.appointment + rules.grace


class DoctorQueue:
    def __init__(self, policy, rules):
        if policy not in ("Q0","Q1","Q2","Q3","Q4"):
            raise ValueError("Unknown policy")
        self.policy, self.rules = policy, rules
        self.cycle = [False]*rules.first_weight + [True]*rules.return_weight
        self.cursor = 0
        self.line = []

    def eligible_at(self, p, now):
        if self.policy != "Q0" and p.appointment is not None:
            return max(now,p.appointment-self.rules.early)
        return now

    def put(self, p, recheck=False):
        # Reinsert after K currently eligible peers of the same visit type and punctuality.
        if recheck and self.policy in ("Q3","Q4"):
            peers = [i for i,v in enumerate(self.line) if v.returning == p.returning
                     and late(v,self.rules) == late(p,self.rules)]
            if self.rules.k < len(peers):
                self.line.insert(peers[self.rules.k],p)
                return
        self.line.append(p)

    def pop(self, now, entered):
        q = self.line
        if self.policy == "Q0":
            return q.pop(0)
        if self.policy == "Q1":
            idx = min(range(len(q)),key=lambda i:(late(q[i],self.rules),
                      q[i].appointment if q[i].appointment is not None else q[i].arrival))
            return q.pop(idx)
        if self.policy == "Q4":
            first = min(range(len(q)),key=lambda i:(entered[q[i].pid],q[i].pid))
            if now-entered[q[first].pid] >= self.rules.protection:
                return q.pop(first)
        # One WRR turn per call, including misses. Empty classes are skipped.
        for _ in self.cycle:
            group = self.cycle[self.cursor]
            self.cursor = (self.cursor+1)%len(self.cycle)
            idx = next((i for i,v in enumerate(q) if v.returning==group and not late(v,self.rules)),None)
            if idx is None:
                idx = next((i for i,v in enumerate(q) if v.returning==group),None)
            if idx is not None:
                return q.pop(idx)
        raise RuntimeError("Empty doctor queue")
