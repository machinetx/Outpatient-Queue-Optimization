"""Run pilot, develop, validate and figures in order. All files stay in phase3."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phase2 import experiments as ex, simulator
from phase3.shifts import PaidWorker
from phase2.simulator import run, from_counts, Shift, ROLES, ensure
from phase3.shifts import (CFG,PRICE,HERE,ROOT,LEDGER,detail,clock,coverage,
                           cost_parts,ledger,scheduled,verify,pool)
from phase3.optimizer import Planner,workload,pareto

OUT = HERE/"results"
SEED = CFG["seed"]
ONE = np.ones((3,20),int)


def write(name,rows):
    OUT.mkdir(exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT/(name+".csv"),index=False,float_format="%.12g",encoding="utf-8-sig")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def split_dates():
    d = pd.read_csv(ROOT/"phase1/calendar_daily.csv",usecols=["date","historical"])
    d["weekday"] = pd.to_datetime(d.date).dt.weekday
    used = set(pd.read_csv(ex.OUT/"dates.csv").date)|set(pd.read_csv(
        ROOT/"inputs/excluded_dates.csv").date)
    d = d[d.historical&~d.date.isin(used)&(d.date>=CFG["development_start"])]
    rng = np.random.default_rng(SEED)
    rows = []
    for phase,n in [("development",CFG["development_per_weekday"]),("validation",CFG["validation_per_weekday"])]:
        frame = d[(d.date<CFG["cutoff"])==(phase=="development")]
        for w,week in frame.groupby("weekday"):
            for i in rng.choice(week.index,n,replace=False):
                rows.append(dict(split=phase,date=week.loc[i,"date"],weekday=w,calendar_index=int(i),
                                 reps=CFG["dev_reps" if phase=="development" else "val_reps"],seed=SEED))
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True)


def inputs(dates,phase="development",pilot=False):
    """Estimate demand cells on the development period and generate common draws."""
    dates = dates[dates.split==phase]
    if pilot:
        dates = dates.iloc[:2]
    cols = ["appointment_date","status","appointment_time","check_in_time"]
    data = pd.read_csv(ROOT/"appointments.csv",usecols=cols)
    data = data[data.status.isin(["attended","did not attend"])]
    train = data[(data.appointment_date<CFG["cutoff"])&
                 (data.appointment_date>=CFG["development_start"])].copy()
    train["seconds"] = pd.to_timedelta(train.appointment_time).dt.total_seconds()
    train["period"] = np.searchsorted([12*3600,15*3600],train.seconds,side="right")
    train["weekday"] = pd.to_datetime(train.appointment_date).dt.weekday
    train["offset"] = pd.to_timedelta(train.check_in_time).dt.total_seconds()-train.seconds
    cells,stats = {},[]
    for (w,k),part in train.groupby(["weekday","period"]):
        values = part.loc[part.status=="attended","offset"]
        ensure(values.notna().all(),"Missing check-in")
        counts = values.value_counts().sort_index()
        cells[w,k] = len(values)/len(part),ex.lookup(list(counts.items()))
        stats.append(dict(weekday=w,period=k,resolved=len(part),attended=len(values),
                          p_show=len(values)/len(part),mean_offset_seconds=values.mean()))
    ensure(len(cells)==15,"Missing weekday/period")
    if phase=="development" and not pilot:
        write("demand_estimates",stats)
    groups = []
    with patch.object(ex,"CELLS",cells),patch.object(ex,"SEED",SEED):
        for row in dates.itertuples():
            part = data[data.appointment_date==row.date]
            times = np.sort(pd.to_timedelta(part.appointment_time).dt.total_seconds().to_numpy()/60-480)
            ensure(len(times)>0 and np.all(np.diff(times)>0),"Invalid booking calendar")
            roster = row.calendar_index,row.date,row.weekday,times,None,None
            groups.append([ex.cohort(roster,k) for k in range(4 if pilot else row.reps)])
    return groups


@patch.object(simulator,"Worker",PaidWorker)
def evaluate(roster,groups):
    """Run a roster on fixed visits and reconcile the employee ledger for each path."""
    days = sum(map(len,groups))
    bydate,waits,workers = [],[],{}
    signals = np.zeros((4,3,20))
    edges = np.arange(30,601,30)
    for group in groups:
        h = np.zeros((3,len(LEDGER)))
        samples = []
        for patients in group:
            result = run(patients,roster,"Q0",ex.NO_MISS,trace=True)
            ensure(not result.reasons,"Incomplete visits")
            hours,individual = ledger(result)
            h += hours
            for name,values in individual.items():
                workers[name] = workers.get(name,0)+values
            w = result.waits()
            samples.append(w)
            signals[:2] += result.half_hours()[:,:,:2].transpose(2,0,1)
            for j in range(3):
                a,b,c = result.clocks[:,3*j:3*j+3].T
                signals[2,j] += np.bincount(np.clip((a//30).astype(int),0,19),weights=c-b,minlength=20)
                signals[3,j] += (((a[:,None]<edges)&(b[:,None]>=edges))*(c-b)[:,None]).sum(0)
        bydate.append(h/len(group))
        waits.append(np.vstack(samples))
    return dict(waits=waits,hours=np.stack(bydate),staff={n:x/days for n,x in workers.items()},
                signals=signals/days,days=days)


def metrics(roster,res,price=PRICE):
    waits = np.vstack(res["waits"])
    total = waits.sum(1)
    hours = res["hours"].mean(0)
    parts = cost_parts(roster,hours,price)
    costs = parts.sum(0)
    avg = len(total)/res["days"]
    p95,p99 = np.quantile(total,[.95,.99])
    rate = (total>30).mean()
    return dict(n=len(total),throughput=avg,mean=total.mean(),p95=p95,p99=p99,sla=rate,
                doctor_mean=waits[:,2].mean(),doctor_gt30=(waits[:,2]>30).mean(),
                feasible=bool(rate<=CFG["sla"] and p95<=CFG["p95_limit"]),cost=costs[4],
                regular=costs[0],ot_cost=costs[1],premium_cost=costs[2],fixed_cost=costs[3],
                cost_per_visit=costs[4]/avg,scheduled=hours[:,0].sum(),doc_hours=hours[2,0],
                actual=hours[:,7].sum(),overtime=hours[:,14].sum(),doc_ot=hours[2,14],
                **{r+"_cost":parts[j,4] for j,r in enumerate(ROLES)},
                **{r+"_util":hours[j,8]/hours[j,7] for j,r in enumerate(ROLES)})


def role_rows(label,res):
    for role,h in zip(ROLES,res["hours"].mean(0)):
        yield dict(label=label,role=role,**dict(zip(LEDGER,h)),regular_util=h[2]/h[1],
                   open_util=h[12]/h[13],all_util=h[8]/h[7])


def pilot():
    dates = split_dates()
    write("dates",dates)
    planner = Planner()
    b0 = planner.solve(ONE*[[1],[1],[2]],"B0")
    ensure(b0 is not None,"B0 cannot be staffed")
    groups = inputs(dates,pilot=True)
    tic = perf_counter()
    r = evaluate(b0,groups)
    elapsed = perf_counter()-tic
    print("B0 pilot",metrics(b0,r),"seconds",elapsed,"per day",elapsed/r["days"])
    print("templates",len(planner.options),"B0 staff",len(b0))
    write("pilot",[dict(days=r["days"],seconds=elapsed,seconds_per_day=elapsed/r["days"],
                        estimate_serial_100_dev_10_validation_s=elapsed/r["days"]*(48000+15000),
                        **metrics(b0,r))])


def audit():
    _,cal = ex.calendars()
    groups = [[ex.cohort(r,k) for k in range(30)] for r in cal]
    rows = []
    ref = pd.read_csv(ex.OUT/"staff.csv")
    for tag in ("R0","R3"):
        roster = tuple(ex.RESOURCES[tag])
        res = evaluate(roster,groups)
        for row in role_rows(tag,res):
            old = ref[(ref.family=="capacity")&(ref.case=="D0")&(ref.resource==tag)&(ref.role==row["role"])].iloc[0]
            for a,b in (("open_util","open_util"),("total_busy","busy"),("all_util","all_util"),
                        ("actual_paid","actual"),("overtime","overtime")):
                ensure(abs(row[a]-old[b])<1e-8,"Phase 2 mismatch")
            row.update(throughput=old.throughput,work_minutes=row["total_busy"]*60)
            rows.append(row)
    write("phase2_reconciliation",rows)
    print("Phase 2: verified",len(rows),"role rows")


def init_worker(groups):
    global GROUPS
    GROUPS = groups


def simulate(roster):
    return evaluate(roster,GROUPS)


class Bank:
    """One CRN panel per split. Retain each distinct roster and its entire evaluation."""
    def __init__(self,executor):
        self.executor = executor
        self.jobs,self.ids,self.points = {},{},{}

    def submit(self,s):
        if s is not None and s not in self.jobs:
            self.ids[s] = f"S{len(self.jobs)+1:03d}"
            self.jobs[s] = self.executor.submit(simulate,s)
        return s

    def get(self,s):
        return self.jobs[s].result()

    def point(self,s):
        if s not in self.points:
            self.points[s] = metrics(s,self.get(s))
        return self.points[s]

    def best(self,choices):
        viable = [s for s in choices if s and self.point(s)["feasible"]]
        return min(viable,key=lambda s:(self.point(s)["cost"],self.point(s)["mean"],self.ids[s]),default=None)


def raw(d):
    return tuple(from_counts(d.tolist()))


def historical():
    data = pd.read_csv(ROOT/"inputs/policies.csv",
                       usecols=["policy","hourly_staff_08_to_18"]).drop_duplicates()
    ensure(len(data)==data.policy.nunique()==82,"Historical definitions changed")
    defs = {}
    for name,vector in data.itertuples(index=False):
        d = ONE.copy()
        d[2] = np.repeat(list(map(int,vector.split())),2)
        defs[name] = d
    return defs


def preflight(planner,bank):
    defs = historical()
    legal = {}
    for name in ["Fixed_2",*defs]:
        if name in legal:
            continue
        d = defs[name]
        legal[name] = bank.submit(planner.solve(d,name))
        if name=="Fixed_2":
            ensure(legal[name] is not None,"B0 infeasible or unsolved")
        bank.submit(raw(d))
        if len(legal)%10==0:
            print("screening",len(legal),"definitions",len(bank.jobs),"distinct trials",flush=True)
    return defs,legal


def neighbors(d,signals,feasible,roles):
    """Two-hour windows, edges and low-pressure blocks. Release work is observed at each node."""
    q,back,release,pending = signals
    pressure = 30*q+15*back+pending+np.maximum(release-30*d,0)
    pressure[:,:-1] += .5*pressure[:,1:]
    if not feasible:
        windows = [(pressure[j,t:t+2].sum(),j,t) for j in roles for t in range(19)
                   if np.any(d[j,t:t+2]<CFG["role_limits"][j])]
        for _,j,t in sorted(windows,reverse=True)[:3]:
            trial = d.copy()
            trial[j,t:t+2] = np.minimum(d[j,t:t+2]+1,CFG["role_limits"][j])
            yield trial,f"raise {ROLES[j]} {clock(t*30)}"
    else:
        for j in roles:
            extra = np.where(d[j]>1)[0]
            for width in [1,2,4,8]:
                if width>len(extra):
                    continue
                blocks = [extra[i:i+width] for i in range(len(extra)-width+1)]
                low = min(blocks,key=lambda x:pressure[j,x].sum())
                for slots in [blocks[0],blocks[-1],low,blocks[len(blocks)//2]]:
                    trial = d.copy()
                    trial[j,slots] -= 1
                    yield trial,f"reduce {ROLES[j]} "+",".join(clock(int(t)*30) for t in slots)


def stop_reason(iteration,duplicate=False,no_gain=False,feasible=False):
    if duplicate:
        return "repeated roster"
    if feasible and no_gain:
        return "no cheaper feasible neighbor"
    if iteration>=CFG["max_iterations"]:
        return "iteration limit"
    return ""


def feedback(d,planner,bank,label,roles,history,archive):
    """Evaluate deterministic capacity changes against the same simulation panel."""
    seen,visited = set(),{}
    current = bank.submit(planner.solve(d,label))
    action = "initial"
    for it in range(1,CFG["max_iterations"]+1):
        if not current:
            history.append(dict(branch=label,iteration=it,stop="infeasible or unsolved"))
            break
        seen.add(current)
        visited[current] = d
        m = bank.point(current)
        entry = dict(branch=label,iteration=it,id=bank.ids[current],action=action,**m)
        history.append(entry)
        entry["stop"] = stop_reason(it)
        if entry["stop"]:
            break
        proposals,keys = {},set()
        for new,desc in neighbors(d,bank.get(current)["signals"],m["feasible"],roles):
            if new.tobytes() in keys:
                continue
            keys.add(new.tobytes())
            s = bank.submit(planner.solve(new,f"{label}-{it} {desc}"))
            archive.append(dict(branch=label,iteration=it,action=desc,id=bank.ids.get(s),
                                repeated=s in seen or s in proposals,solved=bool(s)))
            if s and s not in seen:
                proposals.setdefault(s,(new,desc))
        entry["distinct_trials"] = len(proposals)
        if not proposals:
            entry["stop"] = stop_reason(it,duplicate=True) if any(
                a["solved"] for a in archive if a["branch"]==label and a["iteration"]==it
            ) else "infeasible or exhausted"
            break
        best = bank.best(proposals)
        if m["feasible"] and (best is None or bank.point(best)["cost"]>=m["cost"]-1e-8):
            entry["stop"] = stop_reason(it,no_gain=True,feasible=True)
            break
        if not best:
            best = min(proposals,key=lambda s:(bank.point(s)["sla"],bank.point(s)["p95"],bank.point(s)["cost"]))
        current = best
        d,action = proposals[best]
    chosen = bank.best(visited)
    return chosen,visited.get(chosen)


def price_cases():
    for name,key,v in [("base","overtime",1.5),("doctor2","rates",2),("doctor6","rates",6),
                       ("doctor8","rates",8),("ot1.25","overtime",1.25),("ot2","overtime",2),
                       ("short25","premium",.25),("short50","premium",.5)]:
        yield name,{**PRICE,key:[*PRICE["rates"][:2],v] if key=="rates" else v}


def sensitivity(bank,planner,chosen,d,legal):
    rows = []
    for tag,price in price_cases():
        scores = {s:metrics(s,bank.get(s),price) for s in legal if bank.point(s)["feasible"]}
        best = min(scores,key=lambda s:scores[s]["cost"])
        old = set(bank.jobs)
        # OT is not a planned cost. Use a fresh solver instance even for unchanged subproblems.
        other = Planner()
        solved = bank.submit(other.solve(d,"sensitivity "+tag,price))
        planner.log.extend(other.log)
        for method,s in [("fixed_B4",chosen),("reprice_candidates",best),("resolve_B4_d",solved)]:
            ensure(s is not None,"Price scenario infeasible")
            rows.append(dict(scenario=tag,method=method,id=bank.ids[s],rate=price["rates"][2],
                             ot_multiplier=price["overtime"],short=price["premium"],
                             reused=method!="resolve_B4_d" or s in old,
                             final_doctors=coverage(s)[2,-1],**metrics(s,bank.get(s),price)))
    write("cost_sensitivity",rows)


def roster_rows(label,s,res=None):
    for w in s:
        item = dict(label=label,employee=w.staff,clears=w.clears,**detail(w))
        if res:
            h = res["staff"][w.staff]
            ot = h[14]*PRICE["rates"][ROLES.index(w.role)]*PRICE["overtime"]
            item.update(expected_cost=item["scheduled_cost"]+ot,ot_hours=h[14],
                        rest_minutes=60*h[4],late_break_minutes=60*h[9],lost_minutes=60*h[10])
        yield item


def encode(s):
    return [asdict(w) for w in s]


def decode(records):
    return tuple(Shift(**{**w,"breaks":tuple(map(tuple,w["breaks"]))}) for w in records)


def hashes():
    paths = [HERE/"config.json",OUT/"dates.csv",HERE/"shifts.py",HERE/"optimizer.py",
             ROOT/"phase1/phase2_parameters.json",ROOT/"appointments.csv",
             ROOT/"phase2/simulator.py",ROOT/"phase2/experiments.py",ROOT/"phase2/policies.py",
             OUT/"demand_estimates.csv",OUT/"iteration_history.csv",OUT/"development.csv"]
    return {p.relative_to(ROOT).as_posix():digest(p) for p in paths}


def run_development(bank,groups):
    planner = Planner()
    write("shift_templates",[dict(shift_id=s.staff,**detail(s)) for s in planner.options])
    initial,load = workload(groups)
    print("Initial capacity",initial.tolist(),flush=True)
    write("workload",[dict(role=r,time=clock(30*t),**{k:v[j,t] for k,v in load.items()})
                      for j,r in enumerate(ROLES) for t in range(20)])
    defs,plans = preflight(planner,bank)
    tags = {"R0":"Fixed_1","B0":"Fixed_2","B1":"Periods_2_1_2"}
    for j,r in enumerate(ROLES[:2]):
        d = ONE.copy()
        d[j] = 2
        planner.solve(d,"full_day_check_"+r)
    # Matched marginal intervention: keep the legal R0 shifts intact.
    for j,r in enumerate(ROLES):
        s = plans["Fixed_1"]+(Shift(r[0].upper()+"03",r,120,360),)
        verify(s,ONE,pool())
        plans["extra_"+r] = bank.submit(s)
    b3 = bank.submit(planner.solve(initial,"B3"))
    hist,trials = [],[]
    b4,d4 = feedback(initial.copy(),planner,bank,"Joint",range(3),hist,trials)
    doctor = ONE.copy()
    doctor[2] = initial[2]
    doc,ddoc = feedback(doctor,planner,bank,"DoctorOnly",[2],hist,trials)
    write("iteration_history",hist)
    write("feedback_trials",trials)
    write("solver_log",planner.log)
    print("Feedback complete",len(hist),flush=True)
    b2 = bank.best(plans[k] for k in defs)
    ensure(b2 is not None,"No feasible historical candidate")
    tags["B2"] = next(k for k in defs if plans[k]==b2)
    raw_set = {raw(d) for d in defs.values()}
    mapping = []
    for name,d in defs.items():
        s = plans[name]
        actual = coverage(s)[2] if s else None
        mapping.append(dict(policy=name,id=bank.ids.get(s),raw_id=bank.ids[raw(d)],
                            requested=" ".join(map(str,d[2])),solved=bool(s),selected=name==tags["B2"],
                            coverage=" ".join(map(str,actual)) if s else "",
                            excess_hours=(actual-d[2]).sum()/2 if s else None))
    write("historical_mapping",mapping)
    rosters = {tag:plans[name] for tag,name in tags.items()}
    rosters.update(B3=b3,B4=b4,B4_DoctorOnly=doc)
    targets = {tag:defs[name] for tag,name in tags.items()}
    targets.update(B3=initial,B4=d4,B4_DoctorOnly=ddoc)
    main = [s for s in bank.jobs if s not in raw_set]
    best = bank.best(main)
    ensure(best is not None,"No feasible candidate")
    ensure(all(rosters.values()),"No feasible feedback solution, see iteration history")
    rosters["Recommended"] = best
    targets["Recommended"] = next((targets[t] for t in targets if rosters[t]==best),coverage(best))
    for tag,name in tags.items():
        rosters[tag+"_curve"] = raw(defs[name])
        targets[tag+"_curve"] = defs[name]
    for r in ROLES:
        tag = "extra_"+r
        rosters[tag] = plans[tag]
        targets[tag] = coverage(plans[tag])
    print("Dev selections",tags,[(k,bank.ids[v]) for k,v in rosters.items()],flush=True)
    sensitivity(bank,planner,b4,d4,main)
    write("solver_log",planner.log)
    write("development",[dict(id=idx,group="curve" if s in raw_set else "legal" if s in main else "price_only",
                              **bank.point(s)) for s,idx in bank.ids.items()])
    write("candidate_rosters",[w for s,i in bank.ids.items() if s not in raw_set for w in roster_rows(i,s)])
    costs = ["cost","mean","p95","sla"]
    frontier = pareto([[bank.point(s)[k] for k in costs] for s in main])
    write("pareto_frontier",[dict(id=bank.ids[s],frontier=ok,**bank.point(s)) for s,ok in zip(main,frontier)])
    checks = []
    for a,b in [(.05,30),(.1,45),(.15,60)]:
        ok = [s for s in main if bank.point(s)["sla"]<=a and bank.point(s)["p95"]<=b]
        winner = min(ok,key=lambda s:bank.point(s)["cost"],default=None)
        checks.append(dict(sla_limit=a,p95_limit=b,n_feasible=len(ok),id=bank.ids.get(winner),
                           **(bank.point(winner) if winner else {})))
    write("sla_sensitivity",checks)
    freeze = dict(sources=hashes(),historical=tags,ids={k:bank.ids[v] for k,v in rosters.items()},
                  rosters={k:encode(v) for k,v in rosters.items()},targets={k:v.tolist() for k,v in targets.items()})
    path = OUT/"freeze.json"
    path.write_text(json.dumps(freeze,indent=2),"utf8")
    print("Frozen",digest(path),flush=True)


def development():
    dates = pd.read_csv(OUT/"dates.csv")
    pd.testing.assert_frame_equal(dates,split_dates())
    groups = inputs(dates)
    with ProcessPoolExecutor(CFG["workers"],initializer=init_worker,initargs=(groups,)) as executor:
        run_development(Bank(executor),groups)


def bootstrap(s,res,weights):
    """Compute paired date-weighted costs, rates and pooled visit quantiles."""
    arrays = [x.sum(1) for x in res["waits"]]
    n = weights@np.array(list(map(len,arrays)))
    h = res["hours"]
    days = len(h)
    cost = np.array([cost_parts(s,x)[:,4].sum() for x in h])
    visits = n*days/res["days"]
    return dict(mean=(weights@np.array([x.sum() for x in arrays]))/n,
                sla=(weights@np.array([(x>30).sum() for x in arrays]))/n,
                p95=ex.quantile_by_date(arrays,weights),
                cost=(weights@cost)/days,cost_per_visit=(weights@cost)/visits,
                overtime=(weights@h[:,:,14].sum(1))/days,doc_hours=(weights@h[:,2,0])/days)


def intervals(points,samples):
    for name,point in points.items():
        for base in ["","B0","B1","B2","B3","B4","R0"]:
            if name==base:
                continue
            for key,values in samples[name].items():
                estimate = point[key]
                if base:
                    values = values-samples[base][key]
                    estimate -= points[base][key]
                lo,hi,upper = np.quantile(values,[.025,.975,.95])
                yield dict(label=name,minus=base,metric=key,estimate=estimate,lo95=lo,hi95=hi,upper95=upper)


def results(bank,frozen,rosters,dates):
    rng = np.random.default_rng([SEED,4000])
    m = len(dates)
    weights = rng.multinomial(m,np.ones(m)/m,size=CFG["bootstrap"])
    points,samples,seen = {},{},{}
    summary,roles,shifts,bytime,dayrows = [],[],[],[],[]
    for name,s in rosters.items():
        res = bank.get(s)
        if s not in seen:
            seen[s] = bootstrap(s,res,weights)
        samples[name] = seen[s]
        p = points[name] = bank.point(s)
        hi,tail = [np.quantile(samples[name][k],.95) for k in ("sla","p95")]
        summary.append(dict(label=name,id=frozen["ids"][name],kind="curve" if name.endswith("_curve") else "legal",
                            **p,sla_upper95=hi,p95_upper95=tail,sla_confident=hi<=CFG["sla"],
                            both_confident=hi<=CFG["sla"] and tail<=CFG["p95_limit"]))
        roles.extend(role_rows(name,res))
        if not name.endswith("_curve"):
            shifts.extend(roster_rows(name,s,res))
        planned = coverage(s)
        for j,r in enumerate(ROLES):
            for t in range(20):
                q,b,a,w = res["signals"][:,j,t]
                bytime.append(dict(label=name,role=r,time=clock(t*30),required=frozen["targets"][name][j][t],
                                   staff=planned[j,t],queue_mean=q,end_backlog=b,
                                   released_work=a,pending_work=w))
        for day,x,h in zip(dates,res["waits"],res["hours"]):
            total = x.sum(1)
            dayrows.append(dict(label=name,date=day,n=len(x),sum_wait=total.sum(),over30=(total>30).sum(),
                                daily_cost=cost_parts(s,h)[:,4].sum(),daily_ot=h[:,14].sum()))
    ensure(len({(p["n"],p["throughput"]) for p in points.values()})==1,"CRN throughput mismatch")
    write("validation_summary",list(intervals(points,samples)))
    write("baseline_comparison",summary)
    write("staff_hours",roles)
    write("selected_roster",shifts)
    write("coverage",bytime)
    write("validation_dates",dayrows)
    write("resource_returns",resource_returns(points))
    print(pd.DataFrame(summary)[["label","id","cost","mean","p95","sla","sla_upper95","doc_hours"]].to_string(index=False))


def resource_returns(points):
    base = points["R0"]
    for name in ["extra_registration","extra_vitals","extra_doctor","B0","B4","Recommended"]:
        p = points[name]
        gain = base["mean"]-p["mean"]
        cost = p["cost"]-base["cost"]
        yield dict(label=name,delta_cost=cost,mean_wait_saved=gain,
                   saved_per_cost=gain/cost if abs(cost)>1e-8 else None,
                   extra_doc_hours=p["doc_hours"]-base["doc_hours"],
                   doctor_rate_slope=(p["doctor_cost"]-base["doctor_cost"])/PRICE["rates"][2])


def break_even():
    """Post-process frozen evaluations only. Pairwise crossings need not be portfolio switches."""
    freeze = json.loads((OUT/"freeze.json").read_text("utf8"))
    dev = pd.read_csv(OUT/"development.csv").set_index("id")
    impacts = pd.read_csv(OUT/"resource_returns.csv").set_index("label")
    a,b = [dev.loc[freeze["ids"][tag]] for tag in ("B4","B2")]
    def short_base(tag):
        return sum(scheduled(s)[0] for s in decode(freeze["rosters"][tag])
                   if sum(coverage([s]).ravel())/2<=CFG["short_hours"])
    def cross(gap,slope,base):
        return base-gap/slope if abs(slope)>1e-10 else None
    cost_gap = a.cost-b.cost
    short = cross(cost_gap,short_base("B4")-short_base("B2"),PRICE["premium"])
    ot = cross(cost_gap,(a.ot_cost-b.ot_cost)/PRICE["overtime"],PRICE["overtime"])
    x,y = impacts.loc["extra_doctor"],impacts.loc["extra_vitals"]
    rate = cross(x.delta_cost*y.mean_wait_saved-y.delta_cost*x.mean_wait_saved,
                 x.doctor_rate_slope*y.mean_wait_saved-y.doctor_rate_slope*x.mean_wait_saved,
                 PRICE["rates"][2])
    write("break_even",[
        dict(split="development",comparison="fixed B4 vs B2 cost",factor="short_premium",threshold=short),
        dict(split="development",comparison="fixed B4 vs B2 cost",factor="ot_multiplier",threshold=ot),
        dict(split="validation",comparison="fixed extra doctor vs vitals minutes per cost",
             factor="doctor_hourly_rate",threshold=rate)])


def validate():
    path = OUT/"freeze.json"
    frozen = json.loads(path.read_text("utf8"))
    ensure(hashes()==frozen["sources"],"Input or selection changed")
    rosters = {name:decode(v) for name,v in frozen["rosters"].items()}
    for name,s in rosters.items():
        if not name.endswith("_curve"):
            verify(s,frozen["targets"][name],pool())
    dates = pd.read_csv(OUT/"dates.csv")
    valid = dates.loc[dates.split=="validation","date"].tolist()
    ensure(max(dates.loc[dates.split=="development","date"])<min(valid),"Temporal overlap")
    print("Validation locked",digest(path),flush=True)
    groups = inputs(dates,"validation")
    with ProcessPoolExecutor(CFG["workers"],initializer=init_worker,initargs=(groups,)) as executor:
        bank = Bank(executor)
        for s in rosters.values():
            bank.submit(s)
        results(bank,frozen,rosters,valid)
    (OUT/"validation_lock.txt").write_text(digest(path)+"  freeze.json\n","utf8")
    break_even()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage",choices=["pilot","audit","develop","validate","figures","all"],nargs="?",default="all")
    step = parser.parse_args().stage
    for key,fn in [("pilot",pilot),("audit",audit),("develop",development),("validate",validate)]:
        if step in (key,"all"):
            fn()
    if step in ("figures","all"):
        from phase3.figures import draw
        draw()


if __name__=="__main__":
    main()
