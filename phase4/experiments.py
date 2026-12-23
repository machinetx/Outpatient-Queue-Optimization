"""python -B -m phase4.experiments [audit|pilot|develop|validate|figures|all]."""
from concurrent.futures import ProcessPoolExecutor
from collections import defaultdict
from pathlib import Path
import json
import sys
from time import perf_counter
from unittest.mock import patch

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phase4.adapter import (HERE,OUT,CFG,PLANS,ex,prior,sim,PaidWorker,ROLES,ensure,
                           frozen,validate_staff,clock,coverage,Dispatch,execute,
                           available,reactive,replacement,snapshots,paid_hours,exposure,prefix_check)
from phase3.shifts import LEDGER, PRICE, vector

ROOT = HERE.parent
SEED = CFG["seed"]
LAB = LEDGER+("clearing_ot","other_ot","emergency_paid","regular_cost","ot_cost","cost")
DAY = ("arrived","unfinished","backlog18","doctor_q18","cutoff","clear","alert","start",
       "added_plan","accrued_wait","accrued_doctor","before10","observed_wait_failure",
       "unfinished_doctor_lb","max_unfinished_lb","afterclose","no_closer","rejected",
       "unfinished_reg","unfinished_vitals","served_in_progress18")
REASONS = ("none","no_alert","executed","too_late","reserve_unavailable","unqualified_or_unavailable","role_limit")


def write(name,rows):
    OUT.mkdir(exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT/(name+".csv"),index=False,encoding="utf-8-sig",float_format="%.12g")


def audit():
    plans = frozen()
    for s in plans.values():
        validate_staff(s)
    people = ex.cohort(ex.calendars()[1][0],0)
    args = people,ex.demo_shifts(),"Q4",ex.RULES
    before = ex.run(*args,trace=True)
    with patch.object(sim,"Worker",PaidWorker):
        after = ex.run(*args,trace=True)
    prior.ledger(after)
    ensure(before.events==after.events,"Dispatch changed")
    rows = []
    for a,b in zip(before.staff,after.staff):
        rows.append(dict(staff=a["staff"],old_open_staff=a["open_staff"],correct_open_staff=b["open_staff"],
                         old_util=a["open_busy"]/a["open_staff"],correct_util=b["open_busy"]/b["open_staff"],
                         same_events=True))
    ensure(all(s.end==600 for team in ex.RESOURCES.values() for s in team),"Review Phase 2 exposure")
    write("handoff_audit",rows)
    rate = PRICE["rates"][2]
    r = pd.read_csv(prior.OUT/"resource_returns.csv").set_index("label")
    d,v = r.loc["extra_doctor"],r.loc["extra_vitals"]
    ratio = d.mean_wait_saved/v.mean_wait_saved
    threshold = rate+(ratio*v.delta_cost-d.delta_cost)/(d.doctor_rate_slope-ratio*v.doctor_rate_slope)
    ensure(abs(threshold-pd.read_csv(prior.OUT/"break_even.csv").threshold.iloc[-1])<1e-7,"Cost audit failed")
    write("cost_audit",[dict(wait_ratio=ratio,per_registration=threshold,per_vitals=threshold/PRICE["rates"][1])])
    print("Lock, ledger and handoff verified",ratio,threshold,threshold/PRICE["rates"][1])


def split_dates():
    d = pd.read_csv(ROOT/"phase1/calendar_daily.csv",usecols=["date","historical"])
    d["weekday"] = pd.to_datetime(d.date).dt.weekday
    exclude = set()
    for path in [prior.OUT/"dates.csv",ex.OUT/"dates.csv",ROOT/"inputs/excluded_dates.csv"]:
        exclude.update(pd.read_csv(path).date)
    d = d[d.historical & (d.date>=prior.CFG["development_start"]) & ~d.date.isin(exclude)]
    rng = np.random.default_rng(SEED)
    sets = []
    for phase,key in [("development","dev"),("validation","val")]:
        use = d[(d.date<prior.CFG["cutoff"])==(key=="dev")]
        for weekday,days in use.groupby("weekday"):
            chosen = rng.choice(days.index,CFG[key+"_per_weekday"],replace=False)
            for i in chosen:
                sets.append(dict(split=phase,date=d.loc[i,"date"],weekday=weekday,calendar_index=int(i),
                                 reps=CFG[key+"_reps"],seed=SEED))
    return pd.DataFrame(sets).sort_values("date").reset_index(drop=True)


def generate(dates,phase):
    """Reuse Phase 3 training and Phase 2 generation. Redirect development output to Phase 4."""
    daily = pd.read_csv(ROOT/"phase1/calendar_daily.csv")
    mean = daily.loc[daily.historical,"attended"].mean()
    cohort = ex.cohort

    def panel(roster,rep):
        inputs = {s:cohort((*roster[:-1],float(mean)),rep,scenario=mode)
                  for s,mode in [("S0","D0"),("S1","D1"),("S3","D3")]}
        base = inputs["S0"]
        ensure(base==inputs["S1"][:len(base)],"Increment changed original patients")
        ensure(len(base)==len(inputs["S3"]) and all(
            a.pid==b.pid and a.times==b.times and b.arrival<=a.arrival for a,b in zip(base,inputs["S3"])),
            "Concentration changed daily volume or services")
        return inputs
    with patch.object(prior,"OUT",OUT),patch.object(prior,"SEED",SEED),patch.object(ex,"cohort",panel):
        return prior.inputs(dates,phase)


def measures(r,staff,dispatch,reference):
    x = r.clocks
    done = np.isfinite(x[:,8])
    failed = ~done
    ensure(len(r.reasons)==failed.sum() and np.isfinite(x[:,:7]).all(),"Unexpected exit")
    end = float(x[done,8].max(initial=0))
    cutoff = getattr(r,"cutoff",max(600,end))
    waits = np.where(np.isfinite(x[:,1::3]),x[:,1::3],cutoff)-x[:,::3]
    total = waits.sum(1)
    lead = np.where(done,x[:,8],cutoff)-x[:,0]
    requirements = np.asarray([p.times for p in r.people],float)
    requirements[failed,4] = 0
    ensure((waits>=-1e-7).all() and np.allclose(lead,total+requirements.sum(1),rtol=0,atol=1e-6),
           "Waiting lower bound or time imbalance")
    inside = (x[:,0]<=600)&(failed|(x[:,8]>600))
    queue = (x[:,6]<=600)&(~np.isfinite(x[:,7])|(x[:,7]>600))
    active = (x[:,7]<=600)&(x[:,8]>600)
    shift = dispatch.shift
    start = shift.start if shift else np.nan
    if shift:
        prefix_check(reference,r,start)
    cost_wait = exposure(reference,start) if shift else (np.nan,np.nan)
    day = [len(x),failed.sum(),inside.sum(),queue.sum(),cutoff,end if done.all() else np.nan,
           np.nan if dispatch.alert is None else dispatch.alert,start,
           sum(vector(shift))/2 if shift else 0,*cost_wait,(x[:,0]<120).sum(),((total>30)|failed).sum(),
           waits[failed,2].sum(),total[failed].max(initial=0),(x[:,0]>=600).sum(),
           int(not any(s.role=="doctor" and s.clears for s in staff)),0,0,0,active.sum()]
    return (np.column_stack((waits,total,lead,done)),paid_hours(r,staff,shift),day,dispatch.reason)


def one_date(task):
    """Evaluate fixed and responsive staffing on one date of paired inputs."""
    date,group,plans,policy = task
    records = defaultdict(list)
    dev = policy is None
    for panel in group:
        for scene in (["S1","S3"] if dev else ["S0","S1","S3"]):
            people = panel[scene]
            for name in (["B4"] if dev else PLANS):
                original = plans[name]
                reference = execute(people,original)
                missing_list = [None]
                if scene=="S0":
                    missing_list.extend(s for s in original if s.role=="doctor")
                for missing in missing_list:
                    scenario = "S2" if missing else scene
                    absent = missing.staff if missing else ""
                    staff = tuple(s for s in original if s!=missing)
                    control = execute(people,staff,reference) if missing else reference
                    cache = {None:control}
                    key = scenario,name,absent
                    records[key+("A0",)].append(measures(control,staff,Dispatch(),control))
                    if name!="B4":
                        continue
                    choices = {}
                    for t in (CFG["fixed"] if dev else [policy["fixed"]]):
                        choices[f"A1_{t}" if dev else "A1"] = available(staff,absent,-60,t,CFG["shift_length"])
                    rules = CFG["thresholds"] if dev else [policy["rule"]]
                    leads = [CFG["base_lead"]] if dev or missing else CFG["leads"]
                    for rule in rules:
                        for lead in leads:
                            label = f"A2_{rule[0]}_{rule[1]}" if dev else f"A2_{lead}"
                            choices[label] = reactive(snapshots(control.events),staff,absent,rule,lead)
                    if missing:
                        for label in (["Replace","Late","Guard"] if missing.clears else ["Replace","Late"]):
                            choices[label] = replacement(staff,missing,label)
                    for label,call in choices.items():
                        extra = call.shift
                        assigned = staff+(extra,) if extra else staff
                        replace_slot = extra and label in ("Replace","Late","Guard")
                        if replace_slot:
                            assigned = tuple(extra if s==missing else s for s in original)
                        cache_key = (extra,"substitute") if replace_slot else extra
                        if cache_key not in cache:
                            validate_staff(assigned,absent)
                            cache[cache_key] = execute(people,assigned,reference)
                        records[key+(label,)].append(measures(cache[cache_key],assigned,call,control))
    result = {}
    for key,days in records.items():
        patients,staff,day,reasons = zip(*days)
        result[key] = (np.vstack(patients),np.mean(staff,axis=0),np.asarray(day,float),
                       np.array([reasons.count(r) for r in REASONS]))
    return date,result


def absence_table(plans):
    rows = []
    for name,team in plans.items():
        for s in team:
            if s.role!="doctor":
                continue
            residual = tuple(w for w in team if w!=s)
            validate_staff(residual,s.staff)
            c = coverage(residual)[2]
            def windows(mask):
                changes = np.flatnonzero(np.diff(np.r_[0,mask,0]))
                return " | ".join(f"{clock(a*30)}-{clock(b*30)}" for a,b in changes.reshape(-1,2))
            rows.append(dict(plan=name,absent=s.staff,notification=clock(s.start-CFG["notice"]),
                             lost_hours=sum(vector(s))/2,lost_slots=windows(vector(s)),
                             zero_doctor=windows(c==0),zero_hours=(c==0).sum()/2,
                             lost_clearance=s.clears,remaining=" ".join(map(str,c))))
    return rows


def average(x):
    valid = np.asarray(x)
    return valid[np.isfinite(valid)].mean() if np.isfinite(valid).any() else np.nan


def scores(arrays):
    x,hours,days,reasons = zip(*arrays)
    patients = np.vstack(x)
    worker = np.stack(hours)
    counts = dict(zip(REASONS,np.sum(reasons,axis=0)))
    info = dict(zip(DAY,np.vstack(days).T))
    n = len(patients)
    reps = len(info["arrived"])
    ok = patients[:,5].astype(bool)
    complete = patients[ok]
    missed = patients[~ok]
    ensure(int(info["arrived"].sum())==n and int(info["unfinished"].sum())==len(missed),
           "Patient balance")
    total = complete[:,3]
    avg_hours = worker.mean(0)
    cost = avg_hours[:,21].sum()
    q50,q95,q99 = np.quantile(total,[.50,.95,.99]) if len(total) else [np.nan]*3
    rate = info["observed_wait_failure"].sum()/n
    trigger = np.isfinite(info["alert"])
    activated = np.isfinite(info["start"])
    t = average(info["alert"])
    arrival = average(info["start"])
    clear = average(info["clear"])
    def qtime(values):
        a = values[np.isfinite(values)]
        return np.quantile(a,.95) if len(a) else np.nan
    result = dict(paths=reps,arrivals=n,daily_arrivals=n/reps,before10_share=info["before10"].sum()/n,
                  afterclose_arrivals=info["afterclose"].sum(),completed=len(total),
                  unfinished=len(missed),rejected=info["rejected"].sum(),completion=len(total)/n,
                  days_incomplete=(info["unfinished"]>0).sum(),unfinished_day=len(missed)/reps,
                  mean=average(total),median=q50,p95=q95,p99=q99,
                  registration=average(complete[:,0]),vitals=average(complete[:,1]),doctor=average(complete[:,2]),
                  gt30=average(total>30),gt60=average(total>60),doctor_gt30=average(complete[:,2]>30),
                  lead=average(complete[:,4]),failure_rate=rate,all_mean_lower=patients[:,3].mean(),
                  unfinished_wait_lower=average(missed[:,3]),unfinished_doctor_lower=average(missed[:,2]),
                  max_unfinished_wait_lower=missed[:,3].max(initial=0),unserved_queue=len(missed),
                  close_backlog=info["backlog18"].mean(),doctor_queue18=info["doctor_q18"].mean(),
                  in_service18=info["served_in_progress18"].mean(),no_closer=info["no_closer"].mean(),
                  clear_minute=clear,clear_time=clock(clear),clear_p95=clock(qtime(info["clear"])),
                  last_clear=clock(info["clear"][np.isfinite(info["clear"])].max(initial=-np.inf)),
                  cutoff_mean=clock(info["cutoff"].mean()),
                  planned=avg_hours[:,0].sum(),actual_paid=avg_hours[:,7].sum(),overtime=avg_hours[:,14].sum(),
                  cost=cost,cost_per_completion=cost*reps/len(total) if len(total) else np.nan,
                  point_pass=bool(not len(missed) and rate<=prior.CFG["sla"] and q95<=prior.CFG["p95_limit"]),
                  trigger_prob=trigger.mean(),executed_prob=activated.mean(),
                  success_given_trigger=activated.sum()/trigger.sum() if trigger.sum() else np.nan,
                  alert_minute=t,alert_time=clock(t),start_minute=arrival,start_time=clock(arrival),
                  response_lag=average(info["start"]-info["alert"]),added_hours=info["added_plan"].mean(),
                  emergency_paid=avg_hours[:,18].sum(),pre_wait=average(info["accrued_wait"]),
                  pre_doctor=average(info["accrued_doctor"]),**counts)
    return result,avg_hours


def run_panel(dates,phase,plans,policy):
    groups = generate(dates,phase)
    names = dates.loc[dates.split==phase,"date"]
    inputs = [(dt,g,plans,policy) for dt,g in zip(names,groups)]
    grouped = defaultdict(list)
    tic = perf_counter()
    with ProcessPoolExecutor(CFG["workers"]) as pool:
        for index,(dt,rows) in enumerate(pool.map(one_date,inputs),1):
            for k,row in rows.items():
                grouped[k].append(row)
            if index%10==0:
                print(phase,index,len(rows),"cases per date",round(perf_counter()-tic,2),"seconds",flush=True)
    return grouped


def record(key):
    return dict(zip(["scene","plan","absent","action"],key))


def pilot():
    dates = split_dates().iloc[:2].copy()
    dates.reps = 4
    groups = generate(dates,"development")
    plans = frozen()
    tic = perf_counter()
    trial = dict(rule=CFG["thresholds"][0],fixed=CFG["fixed"][0])
    results = [one_date((date,g,plans,trial)) for date,g in zip(dates.date,groups)]
    elapsed = perf_counter()-tic
    print("Pilot: 8 panels,",len(results[0][1]),"cases each, seconds",elapsed)
    write("pilot",[dict(panels=8,cases=len(results[0][1]),seconds=elapsed,
                        serial_estimate_1500=elapsed*1500/8)])


def choose(points):
    def key(label):
        pair = [points[scene,"B4","",label] for scene in ("S1","S3")]
        return (sum(not r["point_pass"] for r in pair),np.mean([r["failure_rate"] for r in pair]),
                np.mean([r["cost"] for r in pair]),np.mean([r["mean"] for r in pair]))
    return dict(fixed=min(CFG["fixed"],key=lambda t:key(f"A1_{t}")),
                rule=min(CFG["thresholds"],key=lambda q:key(f"A2_{q[0]}_{q[1]}")))


def hashes():
    paths = [HERE/"config.json",HERE/"adapter.py",HERE/"experiments.py",prior.OUT/"freeze.json",
             prior.OUT/"dates.csv",ROOT/"phase3/experiments.py",ROOT/"phase1/calendar_daily.csv",
             ROOT/"phase2/config.json",OUT/"dates.csv",OUT/"development.csv"]
    return {p.relative_to(ROOT).as_posix():prior.digest(p) for p in paths}


def development():
    plans = frozen()
    write("absence_coverage",absence_table(plans))
    dates = split_dates()
    write("dates",dates)
    trials = run_panel(dates,"development",plans,None)
    points = {k:scores(v)[0] for k,v in trials.items()}
    selected = choose(points)
    write("development",[{**record(k),**x} for k,x in points.items()])
    doc = dict(selected=selected,hashes=hashes(),protocol=CFG["selection"])
    (OUT/"policy_lock.json").write_text(json.dumps(doc,indent=2),"utf8")
    print("Frozen",selected,prior.digest(OUT/"policy_lock.json"))


def samples(rows,weights):
    patient,h,days,_ = zip(*rows)
    n = weights@np.array([len(x) for x in patient])
    total = [x[x[:,5]==1,3] for x in patient]
    failed = weights@np.array([np.sum(x[:,5]==0) for x in patient])
    done = n-failed
    mean = weights@np.array([x.sum() for x in total])/done
    cost = weights@np.array([x[:,21].sum() for x in h])/len(rows)
    p95 = ex.quantile_by_date(total,weights) if min(map(len,total)) else np.full(len(weights),np.nan)
    return dict(mean=mean,p95=p95,gt30=(weights@np.array([(x>30).sum() for x in total]))/done,
                failure_rate=(weights@np.array([(x>30).sum() for x in total])+failed)/n,
                all_mean_lower=(weights@np.array([x[:,3].sum() for x in patient]))/n,
                completion=done/n,cost=cost,overtime=weights@np.array([x[:,14].sum() for x in h])/len(rows))


def publish(dates,groups):
    """Summarize date clusters and distinguish unfinished visits from completed waits."""
    m = len(dates)
    weights = np.random.default_rng([SEED,4]).multinomial(m,np.ones(m)/m,size=CFG["bootstrap"])
    points,draws = {},{}
    hours,bydate,failures = [],[],[]
    for k,rows in groups.items():
        info = record(k)
        result,h = scores(rows)
        draws[k] = samples(rows,weights)
        upper = {key+"_upper95":np.quantile(draws[k][key],.95) for key in ("gt30","p95","failure_rate")}
        result.update(upper)
        result["upper_pass"] = bool(result["unfinished"]==0 and upper["gt30_upper95"]<=prior.CFG["sla"]
                                    and upper["p95_upper95"]<=prior.CFG["p95_limit"])
        points[k] = result
        for j,role in enumerate(ROLES):
            a = h[j]
            hours.append(dict(**info,role=role,**dict(zip(LAB,a)),idle=a[3]+a[6],
                              open_util=a[12]/a[13],paid_util=a[8]/a[7]))
        for dt,(patients,staff,days,reasons) in zip(dates,rows):
            day = dict(zip(DAY,days.T))
            bydate.append(dict(**info,date=dt,n=len(patients),unfinished=day["unfinished"].sum(),
                               failure_count=day["observed_wait_failure"].sum(),cost=staff[:,21].sum(),
                               triggers=np.isfinite(day["alert"]).sum(),executed=np.isfinite(day["start"]).sum(),
                               sum_wait_lower=patients[:,3].sum(),close_backlog=day["backlog18"].mean()))
            if k[0]=="S2" and (day["no_closer"]>0).any():
                for i in range(len(days)):
                    failures.append(dict(**info,date=dt,rep=i,arrivals=day["arrived"][i],
                                waiting_at_cutoff=day["unfinished"][i],backlog18=day["backlog18"][i],
                                doctor_queue18=day["doctor_q18"][i],in_service18=day["served_in_progress18"][i],
                                stop_minute=day["cutoff"][i],clear_minute=day["clear"][i],
                                unfinished_doctor_wait_lb=day["unfinished_doctor_lb"][i],
                                max_unfinished_total_wait_lb=day["max_unfinished_lb"][i]))
    actions,comparisons = [],[]
    for k,p in points.items():
        s,b,missing,action = k
        if action!="A0":
            base = (s,b,missing,"A0")
            label = action
        elif s!="S2" and b!="B4":
            base = (s,"B4","","A0")
            label = "A3_"+b
        else:
            base = ("S0",b,"","A0")
            label = "A0"
        control = points[base]
        if label!="A0":
            actions.append(dict(**record(k),response=label,
                     timing="day_ahead" if label.startswith("A3") or label=="A1" else "in_day_or_notice",
                     **{field:p[field] for field in ("cost","failure_rate","mean","p95","point_pass","upper_pass",
                     "trigger_prob","alert_time","start_time","executed_prob","success_given_trigger","response_lag",
                     "added_hours","emergency_paid","pre_wait","pre_doctor",*REASONS)},
                     extra_cost=p["cost"]-control["cost"],extra_plan=p["planned"]-control["planned"],
                     extra_paid=p["actual_paid"]-control["actual_paid"]))
        for metric,values in draws[k].items():
            lo,hi = np.quantile(values,[.025,.975])
            dlo,dhi = np.quantile(values-draws[base][metric],[.025,.975])
            comparisons.append(dict(**record(k),response=label,control="/".join(base),metric=metric,
                               estimate=p[metric],lo95=lo,hi95=hi,delta=p[metric]-control[metric],
                               delta_lo=dlo,delta_hi=dhi))
    write("stress_summary",[{**record(k),**v} for k,v in points.items()])
    write("responses",actions)
    write("paired_intervals",comparisons)
    write("role_hours",hours)
    write("by_date",bydate)
    write("closure_paths",failures)
    base = points["S0","B4","","A0"]
    write("demand",[dict(scene=s,arrivals=p["arrivals"],daily=p["daily_arrivals"],
                         realized_increase=p["arrivals"]/base["arrivals"]-1,before10_share=p["before10_share"])
                    for (s,b,m,a),p in points.items() if s!="S2" and b=="B4" and a=="A0"])


def validation():
    """Verify the decision lock before running any held-out cases."""
    path = OUT/"policy_lock.json"
    frozen_policy = json.loads(path.read_text("utf8"))
    ensure(frozen_policy["hashes"]==hashes(),"Input or policy lock changed")
    print("Checking locked policy",prior.digest(path),flush=True)
    dates = pd.read_csv(OUT/"dates.csv")
    pd.testing.assert_frame_equal(dates,split_dates())
    groups = run_panel(dates,"validation",frozen(),frozen_policy["selected"])
    publish(dates.loc[dates.split=="validation","date"],groups)
    (OUT/"validation_lock.txt").write_text(prior.digest(path)+"  policy_lock.json\n","utf8")


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("stage",nargs="?",default="all",
                        choices=["audit","pilot","develop","validate","figures","all"])
    stage = parser.parse_args().stage
    for key,fn in [("audit",audit),("pilot",pilot),("develop",development),("validate",validation)]:
        if stage in (key,"all"):
            fn()
    if stage in ("figures","all"):
        from phase4.figures import draw
        draw()


if __name__=="__main__":
    main()
