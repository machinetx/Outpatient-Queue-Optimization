"""Finite day, minutes relative to 08:00. SimPy events batched at identical clocks."""
from dataclasses import dataclass, field
from collections import deque
from math import isfinite, isclose

import numpy as np
import simpy

from .policies import DoctorQueue, Rules

ROLES = ("registration","vitals","doctor")
CLOSE = 600
EPS = 1e-7


def ensure(ok, message):
    if not ok:
        raise ValueError(message)


@dataclass(frozen=True, slots=True)
class Patient:
    pid: int
    arrival: float
    appointment: float | None
    times: tuple
    returning: bool = False
    misses: tuple = ()

    def __post_init__(self):
        ensure(len(self.times)==5 and all(isfinite(x) and x>=0 for x in self.times),"Invalid durations")
        ensure(isfinite(self.arrival) and (self.appointment is None or isfinite(self.appointment)), "Invalid clock")


@dataclass(frozen=True)
class Shift:
    staff: str
    role: str
    start: int = 0
    end: int = CLOSE
    breaks: tuple = ()
    clears: bool = False

    def __post_init__(self):
        ensure(self.role in ROLES and 0<=self.start<self.end<=CLOSE,"Invalid shift")
        last = self.start
        for left,right in self.breaks:
            ensure(last<=left<right<=self.end and not (left%30 or right%30),"Invalid break")
            last = right
        ensure(not (self.start%30 or self.end%30) and (not self.clears or self.end==CLOSE),
               "Only closing shifts may clear")


def from_counts(counts):
    """Three scalar counts or three vectors of 20 half-hour headcounts, in ROLES order."""
    ensure(len(counts)==3,"Three roles required")
    shifts = []
    for role,vector in zip(ROLES,counts):
        v = [vector]*20 if isinstance(vector,int) else list(vector)
        ensure(len(v)==20 and all(isinstance(n,int) and n>=0 for n in v),"Invalid capacity")
        for level in range(1,max(v)+1):
            active = [False]+[n>=level for n in v]+[False]
            bounds = [30*i for i,(a,b) in enumerate(zip(active,active[1:])) if a!=b]
            for start,end in zip(bounds[::2],bounds[1::2]):
                shifts.append(Shift(f"{role[0]}{level}_{start}",role,start,end,(),level==1 and end==CLOSE))
    return shifts


@dataclass
class Worker:
    shift: Shift
    current: int | None = None
    last_end: float = 0
    busy: float = 0
    open_busy: float = 0
    rest_end: float = 0
    next_break: int = 0
    rests: list = field(default_factory=list)
    served: int = 0
    state: str = "off"

    def ready(self,t,wake):
        s = self.shift
        if self.current is not None:
            return False
        if t<s.start or (t>=s.end and not s.clears):
            self.state = "off"
            return False
        if t<self.rest_end:
            self.state = "break"
            return False
        if self.next_break<len(s.breaks) and s.breaks[self.next_break][0]<=t and t<s.end:
            a,b = s.breaks[self.next_break]
            self.next_break += 1
            self.rest_end = min(t+b-a,s.end)
            self.rests.append((t,self.rest_end))
            wake(self.rest_end)
            self.state = "break"
            return False
        self.state = "clearing" if t>=s.end else "idle"
        return True

    def summary(self,node_end):
        s = self.shift
        scheduled = s.end-s.start-sum(b-a for a,b in s.breaks)
        rest = sum(b-a for a,b in self.rests)
        extension = max(0,(node_end if s.clears else self.last_end)-s.end)
        opened = s.end-s.start-rest
        actual = opened+extension
        ensure(self.busy<=actual+EPS and self.open_busy<=opened+EPS,"Staff exposure imbalance")
        return dict(staff=s.staff,role=s.role,start=s.start,end=s.end,clears=s.clears,
                    breaks=s.breaks,actual_breaks=tuple(self.rests),rest=rest,
                    delayed=sum(r[0]-b[0] for r,b in zip(self.rests,s.breaks)),
                    lost_rest=opened-scheduled,scheduled=scheduled,actual=actual,
                    busy=self.busy,idle=max(0,actual-self.busy),overtime=actual-scheduled,
                    extension=extension,open_busy=self.open_busy,open_staff=opened,served=self.served)


@dataclass
class Result:
    people: tuple
    # columns: queue arrival, start, end at each of the three stages
    clocks: np.ndarray
    calls: np.ndarray
    reasons: dict
    staff: list
    queue_max: list
    queue_area: list
    system_area: float
    events: list

    def waits(self):
        return self.clocks[:,1::3]-self.clocks[:,::3]

    def half_hours(self):
        """Average waiting count and queue/node headcount just before each half-hour end."""
        edges = np.arange(30,CLOSE+1,30)[None,:]
        blocks = []
        admitted = self.clocks[np.isfinite(self.clocks[:,8])] if self.reasons else self.clocks
        for j in range(3):
            a,b,c = [admitted[:,j*3+i,None] for i in range(3)]
            area = np.maximum(0,np.minimum(b,edges)-np.maximum(a,edges-30)).sum(axis=0)
            blocks.append(np.stack((area/30,((a<edges)&(b>=edges)).sum(axis=0),
                                    ((a<edges)&(c>=edges)).sum(axis=0)),axis=1))
        return np.array(blocks)


def run(patients, shifts, policy="Q0", rules=Rules(), trace=False):
    """Accept booked patients after close, reject unbooked arrivals at/after close.
    A designated closer at each station is required, even for a zero-capacity opening.
    """
    people = tuple(patients)
    shifts = [s if isinstance(s,Shift) else Shift(**s) for s in shifts]
    ensure(len(set(s.staff for s in shifts))==len(shifts),"Duplicate employee")
    teams = [[Worker(s) for s in shifts if s.role==role] for role in ROLES]
    ensure(all(any(w.shift.clears for w in team) for team in teams),"Missing authorized closer")
    row = {p.pid:i for i,p in enumerate(people)}
    n = len(people)
    ensure(n==len(row),"Duplicate simulation ID")
    t = min(0,min((p.arrival for p in people),default=0))
    env = simpy.Environment(initial_time=t)
    clocks = np.full((n,9),np.nan)
    calls = np.zeros(n,dtype=int)
    reasons,entered,events = {},{},[]
    doctor = DoctorQueue(policy,rules)
    lines = [deque(),deque(),doctor.line]
    waiting,peak,areas,ends = [0]*3,[0]*3,[0.]*3,[0.]*3
    inside = completed = 0
    system_area = 0.

    bucket = []
    def collect(event):
        bucket.append(event.value)

    def send(when,kind="wake",j=0,p=None,w=None):
        env.timeout(when-env.now,(kind,j,p,w)).callbacks.append(collect)

    def log(kind,j,p,w=None):
        if trace:
            events.append(dict(minute=t,event=kind,role=ROLES[j],sim_id=p.pid,
                               staff=w.shift.staff if w else "",calls=calls[row[p.pid]]))

    for p in people:
        send(p.arrival,"arrive",0,p)
    for when in {v for s in shifts for v in (s.start,s.end,*[a for a,_ in s.breaks])}:
        send(when)
    while env.peek()!=float("inf"):
        now = env.peek()
        dt = now-t
        system_area += dt*inside
        for j in range(3):
            areas[j] += dt*waiting[j]
        t = now
        bucket.clear()
        while env.peek()==t:
            env.step()
        ready = []
        for kind,j,p,w in bucket:
            if kind=="finish":
                i = row[p.pid]
                ensure(w.current==p.pid,"Completion mismatch")
                w.current = None
                w.last_end = t
                w.served += 1
                ends[j] = t
                clocks[i,3*j+2] = t
                log("finish",j,p,w)
                if j==2:
                    inside -= 1
                    completed += 1
                    log("departure",j,p)
                else:
                    transfer = p.times[2*j+1]
                    if transfer:
                        send(t+transfer,"join",j+1,p)
                    else:
                        ready.append(("join",j+1,p))
            elif kind!="wake":
                ready.append((kind,j,p))
        for kind,j,p in sorted(ready,key=lambda entry:entry[2].pid):
            if kind=="arrive":
                log("arrival",0,p)
                if t>=CLOSE and (p.appointment is None or p.appointment>=CLOSE):
                    reasons[p.pid] = "closed_unbooked"
                    log(reasons[p.pid],0,p)
                    continue
                inside += 1
            if kind in ("join","arrive"):
                waiting[j] += 1
                clocks[row[p.pid],3*j] = t
                log("enter",j,p)
                if j<2:
                    lines[j].append(p)
                    continue
                entered[p.pid] = t
                release = doctor.eligible_at(p,t)
                if release>t:
                    send(release,"eligible",2,p)
                    continue
            doctor.put(p,kind=="recheck")
            log(kind if kind in ("eligible","recheck") else "eligible",2,p)
        for j,team in enumerate(teams):
            for w in team:
                if not w.ready(t,send):
                    continue
                while lines[j]:
                    p = lines[j].popleft() if j<2 else doctor.pop(t,entered)
                    i = row[p.pid]
                    if j==2:
                        calls[i] += 1
                        call = calls[i]
                        log("call",j,p,w)
                        if call<rules.max_calls and call<=len(p.misses) and p.misses[call-1]:
                            log("miss",j,p,w)
                            send(t+rules.delay,"recheck",2,p)
                            continue
                    ensure(w.last_end<=t and w.current is None and np.isnan(clocks[i,3*j+1]),
                           "Overlapping or duplicate service")
                    waiting[j] -= 1
                    clocks[i,3*j+1] = t
                    w.current,w.state = p.pid,"busy"
                    duration = p.times[2*j]
                    w.busy += duration
                    w.open_busy += max(0,min(t+duration,CLOSE)-t)
                    log("start",j,p,w)
                    send(t+duration,"finish",j,p,w)
                    break
        if env.peek()!=t:
            for j in range(3):
                peak[j] = max(peak[j],waiting[j])

    ensure(completed+len(reasons)==n and inside==0 and sum(waiting)==0,"Patients stranded")
    done = np.isfinite(clocks[:,8])
    x = clocks[done]
    times = np.array([p.times for p in people if p.pid not in reasons]).reshape(-1,5)
    differences = np.diff(x,axis=1)
    ensure((differences>=-EPS).all() and np.allclose(differences[:,[1,2,4,5,7]],times,atol=EPS,rtol=0),
           "Invalid event order or changed service/transfer input")
    waits = differences[:,[0,3,6]]
    lead = x[:,8]-x[:,0]
    ensure(np.allclose(lead,waits.sum(axis=1)+times.sum(axis=1),atol=EPS,rtol=0),"Lead time imbalance")
    ensure(np.allclose(waits.sum(axis=0),areas,atol=EPS,rtol=0) and
           isclose(lead.sum(),system_area,abs_tol=EPS),"Finite-day area imbalance")
    summary = [w.summary(ends[j]) for j,team in enumerate(teams) for w in team]
    ensure(all(sum(w.served for w in team)==completed for team in teams),"Throughput mismatch")
    return Result(people,clocks,calls,reasons,summary,peak,areas,system_area,events)
