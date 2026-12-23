"""Phase 4 adapters. Minutes since 08:00. No writes outside phase4/."""
from collections import deque
from dataclasses import dataclass, replace
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import simpy

from phase2 import experiments as ex, simulator as sim
from phase2.simulator import ROLES, Shift, ensure
from phase3 import experiments as prior
from phase3.shifts import (PaidWorker, ledger, cost_parts, pool, eligible, legal, coverage,
                          CFG as LABOR)

HERE = Path(__file__).resolve().parent
OUT = HERE/"results"
CFG = json.loads((HERE/"config.json").read_text("utf8"))
TEAM = {e.name:e for e in pool()}
PLANS = ("B0","B1","B4")


def frozen():
    path = prior.OUT/"freeze.json"
    doc = json.loads(path.read_text("utf8"))
    ensure(prior.digest(path)==(prior.OUT/"validation_lock.txt").read_text().split()[0]
           and doc["sources"]==prior.hashes() and doc["ids"]["B4"]=="S185","Phase 3 lock failed")
    return {k:prior.decode(doc["rosters"][k]) for k in PLANS}


def clock(t):
    if not np.isfinite(t):
        return ""
    minutes = int(round(t))+480
    return (f"+{minutes//1440}d " if minutes>=1440 else "")+f"{minutes//60%24:02}:{minutes%60:02}"


def validate_staff(staff,absent=None):
    names = [s.staff for s in staff]
    ensure(len(set(names))==len(names) and absent not in names,"Overlap or absent worker")
    for s in staff:
        e = TEAM[s.staff]
        ensure(legal(s) and eligible(e,s) and (not s.clears or e.closer),"Shift or skill violation")
    c = coverage(staff)
    ensure(np.all(c<=np.array(LABOR["role_limits"])[:,None]),"Capacity ceiling")
    ensure(np.all(c[:2]>=1),"Upstream must stay open")
    for r in ROLES:
        n = sum(s.clears for s in staff if s.role==r)
        ensure(n==1 or (r=="doctor" and n==0 and absent is not None),"Invalid closer count")


@dataclass(frozen=True)
class Dispatch:
    alert: int | None = None
    shift: Shift | None = None
    reason: str = "none"


@dataclass(frozen=True)
class Tick:
    minute: int
    queue: int
    longest: float


def snapshots(events):
    """Sensor stream: finish all same-time events before the snapshot. No patient attributes."""
    line = deque()
    cursor = 0
    for now in range(0,601,CFG["period"]):
        while cursor<len(events) and events[cursor]["minute"]<=now:
            e = events[cursor]
            cursor += 1
            if e["role"]=="doctor":
                if e["event"]=="enter":
                    line.append(e["minute"])
                elif e["event"]=="start":
                    line.popleft()
        yield Tick(now,len(line),now-line[0] if line else 0.)


def trigger(ticks,threshold,age):
    """Pure stopping rule, no calls after first threshold crossing."""
    high = False
    for x in ticks:
        if (high and x.queue>=threshold) or x.longest>=age:
            return x.minute
        high = x.queue>=threshold
    return None


def available(staff,absent,alert,start,duration,*,clears=False,breaks=(),reserve=None):
    if start+duration>600:
        return Dispatch(alert,None,"too_late")
    name = reserve or CFG["backup"]
    if name not in TEAM or name==absent or any(s.staff==name for s in staff):
        return Dispatch(alert,None,"reserve_unavailable")
    s = Shift(name,"doctor",start,start+duration,breaks,clears)
    if not eligible(TEAM[name],s) or not legal(s) or (clears and not TEAM[name].closer):
        return Dispatch(alert,None,"unqualified_or_unavailable")
    if np.max(coverage(staff+(s,))[2])>LABOR["role_limits"][2]:
        return Dispatch(alert,None,"role_limit")
    return Dispatch(alert,s,"executed")


def reactive(ticks,staff,absent,rule,lead):
    alert = trigger(ticks,*rule)
    if alert is None:
        return Dispatch(reason="no_alert")
    ensure(lead>0,"No instantaneous dispatch")
    start = ((alert+lead+29)//30)*30
    return available(staff,absent,alert,start,CFG["shift_length"])


def replacement(staff,missing,action):
    """D04 covers ordinary work. Only a separate D05 assignment restores lost authorization."""
    notice = missing.start-CFG["notice"]
    lag = CFG["delay"] if action=="Late" else CFG["base_lead"]
    start = max(missing.start,((notice+lag+29)//30)*30)
    offset = start-missing.start
    protect = action=="Guard"
    ensure(not protect or missing.clears,"Unnecessary clearance guard")
    breaks = tuple((a+offset,b+offset) for a,b in missing.breaks)
    return available(staff,missing.staff,notice,start,missing.end-missing.start,
                     breaks=breaks,clears=protect,reserve=CFG["protected"] if protect else CFG["backup"])


@patch.object(sim,"Worker",PaidWorker)
def full_day(people,staff):
    result = sim.run(people,staff,"Q0",ex.NO_MISS,trace=True)
    ensure(not result.reasons,"Unexpected refusal in the appointment or pre-close increment")
    return result


def finite_doctor(upstream,staff):
    """The frozen engine requires a closer. For a lost authorization replay only its
    terminal Q0 station with finite shifts, using the upstream event stream unchanged.
    Stop after close, the last upstream release and the last in-service completion.
    """
    team = [PaidWorker(s) for s in staff if s.role=="doctor"]
    ensure(not any(w.shift.clears for w in team),"Use the full engine when a closer exists")
    people = upstream.people
    row = {p.pid:i for i,p in enumerate(people)}
    clocks = upstream.clocks.copy()
    clocks[:,7:] = np.nan
    workers = [w for w in upstream.staff if w["role"]!="doctor"]
    ensure([w["staff"] for w in workers]==[s.staff for s in staff if s.role!="doctor"],"Upstream mismatch")
    events = [e for e in upstream.events if e["role"]!="doctor"]
    env = simpy.Environment()
    line = deque()
    batch = []

    def wake(at,kind="wake",i=None,w=None):
        env.timeout(at-env.now,(kind,i,w)).callbacks.append(lambda ev:batch.append(ev.value))

    for event in upstream.events:
        if event["role"]=="doctor" and event["event"]=="enter":
            wake(event["minute"],"enter",row[event["sim_id"]])
    for at in {600}|{t for w in team for t in (w.shift.start,w.shift.end,*[b[0] for b in w.shift.breaks])}:
        wake(at)
    while env.peek()!=float("inf"):
        t = env.peek()
        batch.clear()
        while env.peek()==t:
            env.step()
        for kind,i,w in sorted(batch,key=lambda item:item[0]!="finish"):
            if kind=="wake":
                continue
            if kind=="finish":
                ensure(w.current==i,"Doctor completion mismatch")
                w.current,w.last_end,w.served = None,t,w.served+1
                clocks[i,8] = t
            else:
                line.append(i)
            events.append(dict(minute=t,event=kind,role="doctor",staff=w.shift.staff if w else "",sim_id=people[i].pid))
        for w in team:
            if not w.ready(t,wake) or not line:
                continue
            i = line.popleft()
            ensure(t<w.shift.end and np.isnan(clocks[i,7]),"Illegal start after shift")
            clocks[i,7] = t
            duration = people[i].times[4]
            w.current = i
            w.busy += duration
            w.open_busy += max(0,min(t+duration,600)-t)
            events.append(dict(minute=t,event="start",role="doctor",staff=w.shift.staff,sim_id=people[i].pid))
            wake(t+duration,"finish",i,w)
    ensure(len(line)+sum(w.served for w in team)==len(people),"Finite station imbalance")
    workers += [w.summary(env.now) for w in team]
    reasons = {people[i].pid:"no_authorized_closer" for i in line}
    return SimpleNamespace(people=people,clocks=clocks,events=sorted(events,key=lambda e:e["minute"]),
                           staff=workers,reasons=reasons,cutoff=env.now)


def execute(people,staff,reference=None):
    if any(s.clears and s.role=="doctor" for s in staff):
        return full_day(people,staff)
    ensure(reference is not None and people is reference.people,"Missing paired upstream path")
    return finite_doctor(reference,staff)


def paid_hours(result,staff,extra=None):
    accounting = result
    if result.reasons:
        # The Phase 3 ledger checks delivered work. Unfinished visits received both upstream services.
        delivered = tuple(replace(p,times=(*p.times[:4],0)) if p.pid in result.reasons else p
                          for p in result.people)
        accounting = SimpleNamespace(staff=result.staff,events=result.events,people=delivered,reasons={})
    hours,individual = ledger(accounting)
    costs = cost_parts(staff,hours)
    clearing = np.zeros(3)
    emergency = np.zeros(3)
    for s in staff:
        j = ROLES.index(s.role)
        if s.clears:
            clearing[j] += individual[s.staff][11]
        if s==extra:
            emergency[j] += individual[s.staff][7]
    ensure(np.allclose(hours[:,2]+hours[:,5],hours[:,8]) and
           np.allclose(hours[:,0]+hours[:,14],hours[:,7]) and
           np.all(hours[:,14]>=clearing-1e-8),"Payroll split failure")
    return np.column_stack((hours,clearing,hours[:,14]-clearing,emergency,costs[:,0],costs[:,1],costs[:,4]))


def exposure(result,start):
    a,b = result.clocks[:,::3],result.clocks[:,1::3]
    accrued = np.maximum(0,np.fmin(start,b)-a).sum(0)
    return accrued.sum(),accrued[2]


def prefix_check(control,intervention,start):
    def prefix(r):
        # Within a timestamp, independent finish / queue-entry log lines may interleave.
        return sorted((e["minute"],e["event"],e["sim_id"],e["staff"]) for e in r.events
                      if e["minute"]<start and e["role"]=="doctor" and e["event"] in ("enter","start","finish"))
    ensure(prefix(control)==prefix(intervention),"Intervention changed pre-arrival history")
