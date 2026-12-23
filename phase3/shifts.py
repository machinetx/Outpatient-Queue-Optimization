"""Single-day templates, employee constraints and paid-time ledger. All times in minutes."""
from dataclasses import dataclass, replace
from pathlib import Path
import json
from math import isclose

import numpy as np
from phase2.simulator import ROLES, Shift, Worker, ensure

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CFG = json.loads((HERE/"config.json").read_text(encoding="utf8"))
PRICE = CFG["prices"]


class PaidWorker(Worker):
    """Keep Phase 2 dispatch. Split off a non-preempted service crossing an early shift end."""
    def summary(self,node_end):
        over = max(0,min(self.last_end,600)-self.shift.end)
        # Only a current service can carry beyond a non-closing worker's shift.
        regular = replace(self,open_busy=self.open_busy-over)
        row = Worker.summary(regular,node_end)
        row["open_busy"] += over
        row["open_staff"] += over
        ensure(0<=row["open_busy"]<=row["open_staff"]+1e-7,"Opening exposure imbalance")
        return row


def clock(t):
    return f"{8+t//60:02d}:{t%60:02d}"


@dataclass(frozen=True)
class Employee:
    name: str
    role: str
    skills: tuple
    unavailable: tuple = ()
    closer: bool = True


def pool():
    staff = []
    for role,n in zip(ROLES,CFG["headcounts"]):
        for i in range(n):
            name = f"{role[0].upper()}{i+1:02d}"
            staff.append(Employee(name,role,tuple(CFG["staff_skills"].get(name,[role])),
                          tuple(map(tuple,CFG["unavailable"].get(name,[]))),name not in CFG["non_closers"]))
    return staff


def eligible(e,s):
    return (e.role==s.role and s.role in e.skills and
            not any(a<s.end and b>s.start for a,b in e.unavailable))


def vector(s):
    return tuple(int(s.start<=t<s.end and not any(a<=t<b for a,b in s.breaks))
                 for t in range(0,600,30))


def coverage(roster):
    c = np.zeros((3,20),dtype=int)
    for s in roster:
        c[ROLES.index(s.role)] += vector(s)
    return c


def legal(s,cfg=CFG):
    spans = [s.start]+[t for ab in s.breaks for t in ab]+[s.end]
    work = [b-a for a,b in zip(spans[::2],spans[1::2])]
    length,limit = sum(work),cfg["max_continuous_hours"]*60
    return (cfg["min_net_hours"]*60 <= length <= cfg["max_net_hours"]*60
            and max(work)<=limit and len(s.breaks)==int(length>limit)
            and (not s.breaks or (s.breaks[0][1]-s.breaks[0][0]==cfg["break_minutes"]
                                  and min(work)>=cfg["min_break_side_hours"]*60)))


def templates(cfg=CFG):
    """Enumerate shifts on the half-hour grid and retain only legal work and break spans."""
    pause = cfg["break_minutes"]
    ensure(pause in (30,60),"Configure a 30 or 60 minute break")
    output = []
    for role in ROLES:
        for a in range(0,600,30):
            for b in range(a+30,601,30):
                for z in [None,*range(a+30,b-pause,30)]:
                    breaks = () if z is None else ((z,z+pause),)
                    name = f"{role[0].upper()}-{a:03}-{b:03}-"+("N" if z is None else str(z))
                    shift = Shift(name,role,a,b,breaks)
                    if legal(shift,cfg):
                        output.append(shift)
    ensure(len({s.staff for s in output})==len(output),"Duplicate template")
    return output


def scheduled(s,price=PRICE):
    hours = sum(vector(s))*.5
    regular = hours*price["rates"][ROLES.index(s.role)]
    premium = regular*price["premium"] if hours<=CFG["short_hours"] else 0
    return regular,premium,price["fixed"]


def detail(s,price=PRICE):
    v = vector(s)
    return dict(role=s.role,start_time=clock(s.start),end_time=clock(s.end),
                break_start=clock(s.breaks[0][0]) if s.breaks else "",
                break_end=clock(s.breaks[0][1]) if s.breaks else "",
                net_work_hours=sum(v)/2,paid_hours=sum(v)/2,coverage_vector=" ".join(map(str,v)),
                scheduled_cost=sum(scheduled(s,price)),clearance_eligibility=s.end==600)


def verify(roster,demand,employees):
    """Validate employee assignments, coverage limits and closing authorization."""
    staff = {e.name:e for e in employees}
    ensure(len(set(s.staff for s in roster))==len(roster),"More than one shift per employee")
    for s in roster:
        e = staff[s.staff]
        ensure(legal(s) and eligible(e,s) and (not s.clears or e.closer),"Illegal employee shift")
    for j,r in enumerate(ROLES):
        ensure(sum(s.clears for s in roster if s.role==r)==1,"Expected one authorized closer")
    c = coverage(roster)
    ensure(np.all(c>=np.maximum(demand,1)) and np.all(c<=np.asarray(CFG["role_limits"])[:,None]),
           "Invalid coverage")


LEDGER = ("scheduled_paid","scheduled_available","regular_busy","regular_idle","break_hours",
          "ot_busy","ot_idle","actual_paid","total_busy","delay","lost_rest","extension",
          "open_busy","open_staff","overtime","late_breaks")


def ledger(result):
    """Separate work past personal shift end from work during opening hours.
    For one delayed/truncated unpaid break, the lost rest is paid as extra busy time.
    """
    workers = result.staff
    extra = {w["staff"]:0. for w in workers}
    ends = {w["staff"]:w["end"] for w in workers}
    active = {}
    for event in result.events:
        kind = event["event"]
        if kind not in ("start","finish"):
            continue
        who,t = event["staff"],event["minute"]
        if kind=="start":
            ensure(who not in active,"Overlapping services")
            active[who] = t
        else:
            extra[who] += max(0,t-max(active.pop(who),ends[who]))
    ensure(not active and (result.events or not result.people),"Use trace=True for time accounting")
    totals = np.zeros((3,len(LEDGER)))
    individual = {}
    for w in workers:
        e = w["staff"]
        planned = w["scheduled"]
        otb = extra[e]+w["lost_rest"]
        oti = w["overtime"]-otb
        rb = w["busy"]-otb
        ri = planned-rb
        ensure(min(rb,ri,otb,oti)>=-1e-6 and
               isclose(ri+oti,w["idle"],abs_tol=1e-6) and
               isclose(rb+ri+otb+oti,w["actual"],abs_tol=1e-6) and
               isclose(w["busy"],rb+otb,abs_tol=1e-6),"Time ledger mismatch")
        values = np.array([planned,planned,rb,ri,w["rest"],otb,oti,w["actual"],w["busy"],
                         w["delayed"],w["lost_rest"],w["extension"],w["open_busy"],w["open_staff"],
                         w["overtime"],60*int(w["delayed"]>0 or w["lost_rest"]>0)])/60
        totals[ROLES.index(w["role"])] += values
        individual[e] = values
    for j in range(3):
        work = sum(p.times[j*2] for p in result.people if p.pid not in result.reasons)
        ensure(abs(work-60*totals[j,8])<1e-6,"Service vs. busy time mismatch")
    return totals,individual


def cost_parts(roster,hours,price=PRICE):
    """One row per role: regular, overtime, short premium, attendance, total."""
    result = np.zeros((3,5))
    for s in roster:
        result[ROLES.index(s.role),[0,2,3]] += scheduled(s,price)
    result[:,1] = hours[:,LEDGER.index("overtime")]*np.asarray(price["rates"])*price["overtime"]
    result[:,4] = result[:,:4].sum(axis=1)
    return result
