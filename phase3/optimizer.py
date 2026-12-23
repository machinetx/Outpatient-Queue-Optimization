"""Employee-template MILP. Dedicated pools allow exact separation by role."""
from dataclasses import replace
from time import perf_counter

import numpy as np
from scipy.optimize import milp, Bounds, LinearConstraint
from .shifts import (CFG,PRICE,ROLES,ensure,templates,pool,vector,scheduled,eligible,verify)


class Planner:
    def __init__(self,employees=None,options=None):
        self.staff = pool() if employees is None else employees
        ensure(len({e.name for e in self.staff})==len(self.staff),"Duplicate employee")
        self.options = templates() if options is None else options
        self.log,self.cache = [],{}

    def solve(self,request,label,price=PRICE):
        """Solve the three dedicated pools and verify the combined employee schedule."""
        d = np.maximum(1,np.asarray(request))
        ensure(d.shape==(3,20) and np.all(d==d.astype(int)),"Expected 3 x 20 integer demand")
        roster = []
        for j,r in enumerate(ROLES):
            key = r,tuple(d[j]),price["rates"][j],price["premium"],price["fixed"]
            if key not in self.cache:
                self.cache[key] = self.solve_role(j,d[j],label,price)
            part = self.cache[key]
            if part is None:
                return None
            roster.extend(part)
        verify(roster,d,self.staff)
        return tuple(roster)

    def solve_role(self,j,d,label,price):
        role = ROLES[j]
        team = sorted((e for e in self.staff if e.role==role),key=lambda e:e.name)
        choices = [(i,s) for i,e in enumerate(team) for s in self.options if eligible(e,s)]
        n,m = len(choices),len(team)
        record = dict(label=label,role=role,demand=" ".join(map(str,d)),variables=n,
                      constraints=m+21,rate=price["rates"][j],premium=price["premium"],
                      fixed=price["fixed"],time_limit=False)
        self.log.append(record)
        if not n:
            record.update(status="no eligible variables",seconds=0.)
            return None
        a = np.zeros((m+21,n))
        costs = np.empty(n)
        for k,(i,s) in enumerate(choices):
            a[i,k] = 1
            a[m:-1,k] = vector(s)
            a[-1,k] = int(s.end==600 and team[i].closer)
            costs[k] = sum(scheduled(s,price))
        # Exact lexicographic cost, then minimum attendance, for prices on a 1e-4 grid.
        units = np.rint(costs*10000)
        ensure(np.max(abs(costs*10000-units))<1e-6,"Price precision exceeds four decimals")
        obj = units*(m+1)+1
        constraints = LinearConstraint(a,np.r_[np.zeros(m),d,1],
                                        np.r_[np.ones(m),np.full(20,CFG["role_limits"][j]),np.inf])
        tic = perf_counter()
        res = milp(obj,integrality=1,bounds=Bounds(0,1),constraints=constraints,
                   options={"mip_rel_gap":0.,"time_limit":CFG["time_limit"]})
        record.update(status=res.message,seconds=perf_counter()-tic,objective=res.fun,
                      best_bound=res.mip_dual_bound,gap=res.mip_gap,time_limit=res.status==1)
        if not res.success:
            return None
        selected = [choices[k] for k in np.flatnonzero(res.x>.5)]
        record["planned_cost"] = costs[res.x>.5].sum()
        # Canonicalize interchangeable staff and dispatch order without changing shifts.
        groups = {}
        for i,e in enumerate(team):
            groups.setdefault((e.skills,e.unavailable,e.closer),[]).append(i)
        assigned = []
        for indices in groups.values():
            shifts = sorted([s for i,s in selected if i in indices],key=lambda s:s.staff)
            assigned.extend(zip(indices,shifts))
        assigned.sort(key=lambda z:(z[1].start,z[1].end,z[1].staff,z[0]))
        closer = next(i for i,s in assigned if team[i].closer and s.end==600)
        return [replace(s,staff=team[i].name,clears=i==closer) for i,s in assigned]


def workload(groups):
    """Uncongested downstream entry, carry in minutes under each sample path."""
    paths = [day for group in groups for day in group]
    incoming = np.zeros((len(paths),3,20))
    counts,tail = np.zeros_like(incoming),np.zeros_like(incoming)
    for i,patients in enumerate(paths):
        for p in patients:
            t = p.arrival
            for j in range(3):
                k = max(0,min(19,int(t//30)))
                work = p.times[2*j]
                incoming[i,j,k] += work
                counts[i,j,k] += 1
                if t>=600:
                    tail[i,j,k] += work
                if j<2:
                    t = max(0,t)+work+p.times[2*j+1]
    carry = np.zeros_like(incoming)
    d = np.empty((3,20),int)
    for k in range(20):
        load = carry[:,:,k]+incoming[:,:,k]
        need = np.ceil(load.mean(0)/(30*np.array(CFG["targets"])))
        d[:,k] = np.clip(need,1,CFG["role_limits"])
        if k<19:
            carry[:,:,k+1] = np.maximum(0,load-d[:,k]*30)
    return d,dict(arrivals=counts.mean(0),work=incoming.mean(0),carry=carry.mean(0),
                  postclose_work=tail.mean(0),initial=d)


def pareto(data):
    x = np.asarray(data)
    return np.array([not np.any(np.all(x<=p,axis=1)&np.any(x<p,axis=1)) for p in x])
