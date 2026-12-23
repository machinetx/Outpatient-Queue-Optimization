"""Run via python -B -m phase2.experiments [pilot|theory|full|figures|verify]."""
import argparse
import json
import math
import tempfile
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import fields
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import simpy
from scipy import stats, special

if not __package__:  # PyCharm Run File from any working directory
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phase2.simulator import ROLES, Patient, Shift, Rules, from_counts, run, ensure
from phase2.policies import late

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE/"results"
CFG = json.loads((HERE/"config.json").read_text("utf8"))
PARAM_FILE = ROOT/"phase1/phase2_parameters.json"
PARAM = json.loads(PARAM_FILE.read_text("utf8")) if PARAM_FILE.is_file() else None
SEED = CFG["seed"]
ASSUME = CFG["assumed"]
RULES = Rules(**{f.name:ASSUME[f.name] for f in fields(Rules)})
# Capacity isolates resource effects with no missed calls. Business experiments use RULES.
NO_MISS = Rules(max_calls=1)
POLICIES = ["Q0","Q1","Q2","Q3","Q4"]
RESOURCES = {k:from_counts(v) for k,v in CFG["resources"].items()}
MODES = ["B","C","independent","recommended","exponential"]
GROUPS = ("all","first","return","on_time","late","missed","upstream_late")
KPI = ("reg_wait","vitals_wait","doctor_wait","total_wait","total_service","total_transfer","lead")
HOURS = ("scheduled","actual","busy","idle","overtime","extension","open_busy","open_staff")


def stream(day,rep,source):
    return np.random.default_rng(np.random.SeedSequence([SEED,day,rep,source]))


def lookup(rows):
    x = np.asarray(rows)
    return x[:,:-1],np.cumsum(x[:,-1])/x[:,-1].sum()


def pick(table,u):
    values,cdf = table
    return values[np.searchsorted(cdf,u,side="right")]


if PARAM is not None:
    JOINT = {s:lookup(g["joint_values_and_frequency"]) for s,g in PARAM["samples"].items()}
    MARG = PARAM["samples"]["B"]["marginals"]
    ORDER = PARAM["columns"]
    ensure(ORDER==["registration_service","registration_to_vitals","vitals_service",
                   "vitals_to_doctor","doctor_service"],"Unexpected Phase 1 input order")
    EMP = [lookup(MARG[key]["Empirical"]["minute_counts"]) for key in ORDER]
    CELLS = {(c["weekday"],c["period"]):(c["p_show"],lookup(c["offset_seconds_counts"]))
             for c in PARAM["demand"]["cells"]}


def durations(day,rep,size,mode):
    """Sample private calibration data only when local inputs have been prepared."""
    ensure(PARAM is not None,"Run Phase 0 and Phase 1 first. See docs/reproducibility.md")
    if mode in JOINT:
        # Services and transfers share one joint index by construction.
        return pick(JOINT[mode],stream(day,rep,10).random(size))
    ensure(mode in MODES,"Invalid time model")
    result = np.empty((size,5))
    for i,key in enumerate(ORDER):
        u = stream(day,rep,20+i).random(size)
        model = "Empirical"
        if mode=="recommended":
            model = ["Empirical","Empirical","Lognormal","Empirical","Gamma"][i]
        if mode=="exponential":
            model = "Exponential"
        if model=="Empirical":
            result[:,i] = pick(EMP[i],u).ravel()
        else:
            par = MARG[key][model]
            nonzero = stream(day,rep,30+i).random(size)>=par["p_zero"]
            if model=="Gamma":
                positive = special.gammaincinv(par["shape"],u)*par["scale"]
            elif model=="Lognormal":
                positive = np.exp(special.ndtri(u)*par["shape"])*par["scale"]
            else:
                positive = -np.log1p(-u)*par["scale"]
            result[:,i] = np.where(nonzero,np.maximum(1,np.floor(positive+.5)),0)
    return result


def calendars():
    """Build the historical panel from locally generated input files."""
    ensure(PARAM is not None,"Run Phase 0 and Phase 1 first. See docs/reproducibility.md")
    path = ROOT/"phase1"
    d = pd.read_csv(path/PARAM["demand"]["calendar_daily"])
    d = d[d.historical].copy()
    d["weekday"] = pd.to_datetime(d.date).dt.weekday
    chosen = []
    for w,week in d.groupby("weekday"):
        ordered = week.sort_values(["resolved","date"]).index.to_numpy()
        for band,dates in enumerate(np.array_split(ordered,3)):
            for index in stream(int(w),band,101).choice(dates,CFG["dates_per_stratum"],replace=False):
                chosen.append((index,band))
    sample = d.loc[[i for i,_ in chosen],["date","weekday","resolved","attended"]].copy()
    sample["band"] = [band for _,band in chosen]
    sample = sample.sort_values("date")
    a = pd.read_csv(path/PARAM["demand"]["source_roster"],usecols=[
        "appointment_date","appointment_time","status","check_in_time"])
    a = a[a.appointment_date.isin(sample.date)&a.status.isin(["attended","did not attend"])].copy()
    for col in ("appointment_time","check_in_time"):
        a[col] = pd.to_timedelta(a[col]).dt.total_seconds()/60-480
    rosters = []
    for index,r in sample.iterrows():
        part = a[a.appointment_date.eq(r.date)].sort_values("appointment_time")
        checkins = part.check_in_time.to_numpy()
        ensure(len(part)==r.resolved and part.appointment_time.is_unique and
               np.isfinite(checkins).sum()==r.attended,"Roster mismatch")
        rosters.append((int(index),r.date,int(r.weekday),part.appointment_time.to_numpy(),checkins,
                        float(d.attended.mean())))
    return sample,rosters


def cohort(roster,rep,demand="B",scenario="D0",mode="B"):
    """Generate paired patient inputs from independent day, replication and source streams."""
    day,date,w,booked,checkins,mean = roster
    n = len(booked)
    if demand=="A":
        arrival = checkins.copy()
    else:
        ensure(demand=="B","Unknown demand")
        show = stream(day,rep,1).random(n)
        offset = stream(day,rep,2).random(n)
        periods = np.searchsorted([240,420],booked,side="right")
        arrival = np.full(n,np.nan)
        for period in range(3):
            rate,bank = CELLS[w,period]
            idx = (periods==period)&(show<rate)
            arrival[idx] = booked[idx]+pick(bank,offset[idx]).ravel()/60
    keep = np.flatnonzero(np.isfinite(arrival))
    # Same base patients and same draws for all configurations and demand scenarios.
    if scenario=="D3":
        peak = stream(day,rep,5).random(n)<ASSUME["peak_fraction"]
        arrival[peak] = np.minimum(arrival[peak],arrival[peak]*ASSUME["peak_factor"])
    # Independent Poisson increments: D2 contains D1's entire first increment.
    chunks = [stream(day,rep,3+i) for i in range({"D0":0,"D1":1,"D2":2,"D3":0}[scenario])]
    extra = [v for rng in chunks for v in rng.uniform(0,600,rng.poisson(
        mean*CFG["scenarios"][scenario]/len(chunks)))]
    size = n+len(extra)
    x = durations(day,rep,size,mode)
    returning = stream(day,rep,6).random(size)<ASSUME["return_probability"]
    missed = stream(day,rep,7).random((size,RULES.max_calls-1))<ASSUME["miss_probability"]
    people = []
    for i in [*keep,*range(n,size)]:
        people.append(Patient(int(i)+1,float(arrival[i] if i<n else extra[i-n]),
            float(booked[i]) if i<n else None,tuple(x[i].tolist()),bool(returning[i]),tuple(missed[i].tolist())))
    return tuple(people)


def erlang(c,lam,mu):
    offered = lam/mu
    rho = offered/c
    ensure(0<rho<1,"Unstable")
    tail = offered**c/math.factorial(c)/(1-rho)
    pw = tail/(tail+sum(offered**i/math.factorial(i) for i in range(c)))
    wq = pw/(c*mu-lam)
    return dict(p_wait=pw,mean_wait=wq,Lq=lam*wq,L=lam*(wq+1/mu),utilization=rho)


def steady(task):
    c,rep = task
    cfg = CFG["theory"]
    warm,h,mu = cfg["warmup"],cfg["window"],cfg["mu"]
    lam = c*mu*cfg["load"]
    end = warm+h
    rng = stream(c,rep,99)
    env = simpy.Environment()
    desk = simpy.Resource(env,capacity=c)
    waits = []
    queue_area = busy_area = 0.
    def customer(arrival,duration):
        nonlocal queue_area,busy_area
        with desk.request() as request:
            yield request
            start = env.now
            if arrival>=warm:
                waits.append(start-arrival)
            queue_area += max(0,min(end,start)-max(warm,arrival))
            busy_area += max(0,min(end,start+duration)-max(warm,start))
            yield env.timeout(duration)
    def source():
        while True:
            dt = rng.exponential(1/lam)
            if env.now+dt>=end:
                break
            yield env.timeout(dt)
            env.process(customer(env.now,rng.exponential(1/mu)))
    env.process(source())
    env.run()
    return dict(c=c,rep=rep,p_wait=np.mean(np.array(waits)>0),mean_wait=np.mean(waits),
                Lq=queue_area/h,L=(queue_area+busy_area)/h,utilization=busy_area/(h*c),
                little_queue=len(waits)*np.mean(waits)/h)


def theory():
    cfg = CFG["theory"]
    tasks = [(c,r) for c in (1,3) for r in range(cfg["repetitions"])]
    with ProcessPoolExecutor(max_workers=CFG["workers"]) as pool:
        results = pd.DataFrame(pool.map(steady,tasks))
    rows = []
    for c,g in results.groupby("c"):
        targets = erlang(c,c*cfg["mu"]*cfg["load"],cfg["mu"])
        targets["little_queue"] = targets["Lq"]
        for metric,target in targets.items():
            estimate = g[metric].mean()
            half = stats.t.ppf(.975,len(g)-1)*g[metric].sem()
            rel = abs(estimate-target)/target
            rows.append(dict(servers=c,metric=metric,analytic=target,estimate=estimate,
                 low95=estimate-half,high95=estimate+half,relative_error=rel,
                 passed=rel<=cfg["relative_tolerance"]))
    return pd.DataFrame(rows)


def demo_shifts():
    return [Shift("desk1","registration",0,600,((240,300),),True),
            Shift("desk2","registration",210,330),Shift("triage1","vitals",0,600,((270,330),),True),
            Shift("doctorAM","doctor",0,300),Shift("doctorPM","doctor",270,600,((390,420),),True)]


def measurements(result):
    x = result.clocks
    ensure(not result.reasons,"Experiment excludes unbooked after-close arrivals")
    waits = result.waits()
    service = (x[:,2::3]-x[:,1::3]).sum(axis=1)
    transfer = x[:,3]-x[:,2]+x[:,6]-x[:,5]
    return np.column_stack((waits,waits.sum(axis=1),service,transfer,x[:,8]-x[:,0]))


def resource_metrics(result):
    rows = []
    for j,role in enumerate(ROLES):
        workers = [w for w in result.staff if w["role"]==role]
        values = [sum(w[k] for w in workers)/60 for k in HOURS]
        rows.append([*values,result.queue_max[j],result.queue_area[j],sum(w["served"] for w in workers)])
    return np.array(rows)


def classify(people,result):
    ret = np.array([p.returning for p in people],dtype=bool)
    delay = np.array([late(p,RULES) for p in people],dtype=bool)
    upstream = np.array([not late(p,RULES) and p.appointment is not None and
                         result.clocks[i,6]>p.appointment+RULES.grace for i,p in enumerate(people)],dtype=bool)
    return np.column_stack((np.ones(len(people),bool),~ret,ret,~delay,delay,result.calls>1,upstream))


def one_date(task):
    """Evaluate a common input panel for one synthetic date."""
    roster,repetitions = task
    cache = {}
    control = []
    for r in range(repetitions):
        def evaluate(key,people,schedule,policy="Q0",business=False):
            result = run(people,schedule,policy,RULES if business else NO_MISS)
            if key not in cache:
                cache[key] = [[],[],[],np.zeros((3,20,3)),0,0]
            visits,resources,groups,profile,_,_ = cache[key]
            visits.append(measurements(result))
            resources.append(resource_metrics(result))
            if business:
                groups.append(classify(people,result))
            profile += result.half_hours()
            cache[key][4] += int((result.calls>1).sum())
            cache[key][5] += int(np.maximum(result.calls-1,0).sum())
        for d in CFG["scenarios"]:
            people = cohort(roster,r,scenario=d)
            if d=="D0":
                base = people
            if d=="D3":
                ensure(len(people)==len(base),"D3 changed count")
            control.append([len(people),sum(p.arrival<120 for p in people)])
            for resource,schedule in RESOURCES.items():
                evaluate(("capacity",d,resource),people,schedule)
        for policy in POLICIES:
            evaluate(("policy",policy,"R0"),base,RESOURCES["R0"],policy,True)
        for mode in MODES[1:]:
            people = cohort(roster,r,mode=mode)
            for resource in ("R0","R3"):
                evaluate(("input",mode,resource),people,RESOURCES[resource])
        replay = cohort(roster,r,demand="A")
        evaluate(("replay","A","R0"),replay,RESOURCES["R0"])
    data = {}
    for key,(vis,res,groups,profile,misses,calls) in cache.items():
        data[key] = (np.concatenate(vis),np.stack(res),np.concatenate(groups) if groups else None,
                     profile,misses,calls)
    return data,np.asarray(control).reshape(repetitions,4,2)

def resample_dates(m):
    return stream(m,0,200).multinomial(m,np.full(m,1/m),size=CFG["bootstrap_draws"])


def quantile_by_date(arrays,weights,p=.95):
    """Exact pooled, linearly interpolated quantiles for date multiplicity vectors."""
    grid = np.unique(np.concatenate(arrays))
    counts = np.stack([np.searchsorted(np.sort(x),grid,side="right") for x in arrays],axis=1)
    size = weights @ counts[-1]
    ensure(size.min()>0,"Empty resample")
    pos = (size-1)*p
    def value(rank):
        lo = np.zeros(len(rank),dtype=int)
        hi = np.full(len(rank),len(grid)-1,dtype=int)
        while (lo<hi).any():
            mid = (lo+hi)//2
            lower = np.einsum("ij,ij->i",counts[mid],weights)>rank
            lo,hi = np.where(lower,lo,mid+1),np.where(lower,mid,hi)
        return grid[lo]
    a = value(np.floor(pos))
    return a+(pos-np.floor(pos))*(value(np.ceil(pos))-a)


def patient_summary(tag,visits,weights):
    x = np.concatenate(visits)
    row = dict(**tag,n=len(x))
    for i,k in enumerate(KPI):
        row[k+"_mean"] = x[:,i].mean()
        for q,v in zip([50,90,95,99],np.percentile(x[:,i],[50,90,95,99])):
            row[f"{k}_p{q}"] = v
    stats_by_date = []
    for a in visits:
        stats_by_date.append([*a[:,:4].sum(axis=0),np.sum(a[:,2]>30),
                              np.sum(a[:,3]>30),np.sum(a[:,3]>60)])
    names = [k+"_mean" for k in KPI[:4]]+["doctor_gt30","total_gt30","total_gt60"]
    z = np.array(stats_by_date)
    n = np.array(list(map(len,visits)))
    estimates = (weights @ z)/(weights @ n)[:,None]
    draws = {k:estimates[:,i] for i,k in enumerate(names)}
    for k,v in zip(names,z.sum(axis=0)/n.sum()):
        row[k] = v
    for i in (2,3):
        draws[KPI[i]+"_p95"] = quantile_by_date([a[:,i] for a in visits],weights)
    return row,draws


def summarize(results,sample,reps):
    """Pool visits, compute date-cluster intervals and preserve paired contrasts."""
    dates = [v[0] for v in results]
    controls = np.stack([v[1] for v in results])
    m = len(dates)
    weights = resample_dates(m)
    tables = defaultdict(list)
    paired = {}
    for i,d in enumerate(CFG["scenarios"]):
        arrivals = controls[:,:,i,0]
        for j,date in enumerate(sample.date):
            tables["demand"].append(dict(date=date,scenario=d,arrivals_mean=arrivals[j].mean(),
                    min_arrivals=arrivals[j].min(),max_arrivals=arrivals[j].max(),
                    before_1000=controls[j,:,i,1].mean(),replications=reps))
    for key in dates[0]:
        family,case,resource = key
        cells = [d[key] for d in dates]
        resources = np.stack([c[1] for c in cells])
        mean = resources.mean(axis=(0,1))
        profile = np.sum([c[3] for c in cells],axis=0)/(m*reps)
        meta = dict(family=family,case=case,resource=resource)
        for j,role in enumerate(ROLES):
            data = dict(zip(HOURS,mean[j]))
            tables["staff"].append(dict(**meta,role=role,**data,
                open_util=data["open_busy"]/data["open_staff"],all_util=data["busy"]/data["actual"],
                max_queue=int(resources[:,:,j,-3].max()),mean_daily_max=mean[j,-3],
                queue_minutes=mean[j,-2],throughput=mean[j,-1],open_mean_queue=profile[j,:,0].mean()))
            for h,(avg,backlog,present) in enumerate(profile[j]):
                tables["half_hours"].append(dict(**meta,role=role,from_min=30*h,to_min=30*(h+1),
                    time_weighted_queue=avg,waiting_before_end=backlog,unfinished_at_node_before_end=present))
        for gi,group in enumerate(GROUPS if family=="policy" else ["all"]):
            visits = [c[0] if gi==0 else c[0][c[2][:,gi]] for c in cells]
            row,draws = patient_summary(dict(**meta,group=group),visits,weights)
            if gi==0:
                row.update(days=m*reps,arrived=row["n"],completed=row["n"],unfinished=0,
                           daily_completed=row["n"]/(m*reps),missed_people=sum(c[4] for c in cells),
                           missed_calls=sum(c[5] for c in cells))
                for k,h in enumerate(HOURS):
                    row[h] = mean[:,k].sum()
                for h in ("overtime","actual"):
                    draws[h] = (weights @ resources[:,:,:,HOURS.index(h)].sum(axis=2).mean(axis=1))/m
            tables["kpi"].append(row)
            paired[key+(group,)] = (row,draws)
    # Reuse exact same B runs for the input comparison.
    for r in ("R0","R3"):
        original = paired[("capacity","D0",r,"all")]
        row = dict(original[0],family="input",case="B")
        paired["input","B",r,"all"] = row,original[1]
        tables["kpi"].append(row)
    def contrast(a,b,label):
        row,x = paired[a]
        other,y = paired[b]
        ensure(row["n"]==other["n"],"Pairing mismatch")
        for metric in x:
            delta = y[metric]-x[metric]
            low,high = np.quantile(delta,[.025,.975])
            tables["paired"].append(dict(family=b[0],case=b[1],resource=b[2],group=b[3],contrast=label,
                metric=metric,control=row[metric],test=other[metric],delta=other[metric]-row[metric],
                lower95=low,upper95=high))
    for d in CFG["scenarios"]:
        for ref,r in [("R0",r) for r in list(RESOURCES)[1:]]+[("R3","R4"),("R4","R5"),("R2","R4")]:
            contrast(("capacity",d,ref,"all"),("capacity",d,r,"all"),r+"-"+ref)
    for group in GROUPS:
        for q,policy in enumerate(POLICIES[1:]):
            for ref in dict.fromkeys(("Q0",POLICIES[q])):
                contrast(("policy",ref,"R0",group),("policy",policy,"R0",group),policy+"-"+ref)
    for mode in MODES:
        contrast(("input",mode,"R0","all"),("input",mode,"R3","all"),"R3-R0")
        if mode!="B":
            for r in ("R0","R3"):
                contrast(("input","B",r,"all"),("input",mode,r,"all"),mode+"-B")
    return {k:pd.DataFrame(v) for k,v in tables.items()}


def demo(roster):
    people = cohort(roster,0)
    logs,staff,rows = [],[],[]
    for name,schedule,q,rules in [("continuous",RESOURCES["R0"],"Q0",NO_MISS),
                                  ("handoff",demo_shifts(),"Q4",RULES)]:
        result = run(people,schedule,q,rules,trace=True)
        logs.extend(dict(example=name,**e) for e in result.events)
        staff.extend(dict(example=name,**v) for v in result.staff)
        rows.append(dict(example=name,n=len(people),mean_wait=measurements(result)[:,3].mean(),
                    queue_area=sum(result.queue_area),system_area=result.system_area,
                    misses=int(np.sum(result.calls>1)),unfinished=len(result.reasons)))
    return dict(example_events=pd.DataFrame(logs),example_staff=pd.DataFrame(staff),example_day=pd.DataFrame(rows))


def execute(command):
    if command=="pilot":
        _,rosters = calendars()
        start = perf_counter()
        for roster in rosters[:3]:
            one_date((roster,2))
        print("Pilot seconds",perf_counter()-start)
        return
    if command=="theory":
        frame = theory()
        ensure(frame.passed.all(),"Theory outside tolerance")
        OUT.mkdir(exist_ok=True)
        if (OUT/"theory.csv").exists():
            pd.testing.assert_frame_equal(frame,pd.read_csv(OUT/"theory.csv"))
        else:
            frame.to_csv(OUT/"theory.csv",index=False,mode="x")
        return
    if command=="figures":
        figures()
        return
    sample,rosters = calendars()
    if command=="full" and not (OUT/"theory.csv").exists():
        execute("theory")
    start = perf_counter()
    reps = CFG["replications"]
    with ProcessPoolExecutor(max_workers=CFG["workers"]) as pool:
        results = list(pool.map(one_date,[(r,reps) for r in rosters]))
    print("Day simulations finished",round(perf_counter()-start,2),flush=True)
    tables = summarize(results,sample,reps)
    tables.update(demo(rosters[0]))
    tables["dates"] = sample
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        for name,frame in tables.items():
            f = Path(temp)/(name+".csv")
            frame.to_csv(f,index=False,float_format="%.12g")
            if command=="verify":
                ensure(f.read_bytes()==(OUT/f.name).read_bytes(),"Changed "+name)
        if command=="full":
            ensure(not any((OUT/f.name).exists() for f in Path(temp).iterdir()),"Use verify; results exist")
            for f in Path(temp).iterdir():
                f.rename(OUT/f.name)
    print(command,"done in seconds",round(perf_counter()-start,2))


def figures():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
    from matplotlib.colors import LinearSegmentedColormap

    ink,muted,line = "#12304A","#4C6478","#D6E2EA"
    colors = ["#4680AD","#008576","#D35D32"]
    pale = "#F0F5F8"
    labels = ["Registration","Vitals","Doctor"]
    names = ["D0   Baseline","D1   +30%","D2   +60%","D3   AM peak"]
    kpi = pd.read_csv(OUT/"kpi.csv")
    cap = kpi[kpi.family=="capacity"]
    base = cap[cap.case=="D0"].set_index("resource")
    paired = pd.read_csv(OUT/"paired.csv")
    shifts = list(RESOURCES)
    folder = HERE/"figures"
    folder.mkdir(exist_ok=True)
    plt.rcParams.update({"font.family":"DejaVu Sans","text.color":ink,"axes.labelcolor":muted,
        "xtick.color":muted,"ytick.color":ink,"axes.edgecolor":line,"axes.axisbelow":True,
        "axes.spines.top":False,"axes.spines.right":False,"axes.spines.left":False,
        "axes.titleweight":"bold","axes.titlecolor":ink,"legend.frameon":False,
        "grid.color":line,"font.size":11})
    def page(num,title,sub):
        fig = plt.figure(figsize=(13,7.4))
        fig.text(.055,.94,f"OUTPATIENT OPERATIONS     /     PHASE 2                                          {num}    OF    04",
                 fontsize=10,weight="bold",color=colors[1])
        fig.text(.055,.853,title,fontsize=22,weight="bold")
        fig.text(.055,.798,sub,fontsize=12,color=muted)
        return fig
    def save(fig,name,note):
        fig.text(.055,.046,note,color=muted,fontsize=10)
        target = folder/(name+".png")
        with target.open("xb") as f:
            fig.savefig(f,format="png",dpi=160,facecolor="white")
        plt.close(fig)
    fig = page("01","Three queues, one patient journey",
               "Synthetic check-ins feed a non-preemptive system. The five duration inputs are sampled together.")
    ax = fig.add_axes([.05,.125,.90,.61])
    ax.set(xlim=(0,1),ylim=(0,1))
    ax.axis("off")
    for i,(label,col) in enumerate(zip(labels,colors)):
        x = .012+.373*i
        ax.add_patch(FancyBboxPatch((x,.45),.226,.47,boxstyle="round,pad=.008,rounding_size=.018",
                                    fc=pale,ec=line))
        ax.text(x+.012,.835,label,weight="bold",size=16,color=col)
        ax.text(x+.012,.735,["Check-in","Triage","Consultation"][i],fontsize=12)
        ax.text(x+.012,.63,["FIFO","FIFO","FIFO or Q1–Q4"][i],weight="bold")
        ax.text(x+.012,.515,"1 or 2 staff   •   R0–R5",color=muted)
        if i<2:
            center=x+.299
            ax.annotate("",xy=(center+.058,.675),xytext=(center-.058,.675),
                        arrowprops=dict(arrowstyle="->",color=ink,lw=1.8))
            ax.text(center,.734,"Transfer",ha="center",color=muted)
    for j,r in enumerate(shifts):
        x=.012+.165*j
        ax.text(x,.279,r,weight="bold",size=14)
        for i,n in enumerate(CFG["resources"][r]):
            ax.text(x+i*.043,.164,str(n),weight="bold",color=colors[i],size=16)
    ax.text(.012,.018,"Headcounts in pathway order    /    08:00 to 18:00    /    One authorized closer per station",
            color=muted)
    save(fig,"01_process","Visits enter at arrival and leave after consultation. Waiting is generated by the queues, never sampled from RFID.")
    fig = page("02","A second doctor cuts most of the baseline wait",
               "D0   /   FIFO   /   30 appointment dates × 30 replications   /   Minutes per completed visit")
    y = np.arange(6)
    ax = fig.add_axes([.12,.18,.42,.485])
    prev = np.zeros(6)
    for key,col,label in zip(KPI[:3],colors,labels):
        v=base[key+"_mean"].to_numpy()
        ax.barh(y,v,left=prev,color=col,height=.57,label=label)
        prev+=v
    for i,v in enumerate(prev):
        ax.text(v+.5,i,f"{v:.2f}",va="center",weight="bold")
    ax.set(xlim=(0,30),yticks=y,yticklabels=shifts,ylim=(5.6,-.6),xlabel="Mean total waiting (min)")
    ax.grid(axis="x")
    ax.set_title("Mean by station",loc="left",pad=14)
    fig.legend(*ax.get_legend_handles_labels(),loc="upper left",ncol=3,bbox_to_anchor=(.052,.78))
    ax = fig.add_axes([.635,.18,.305,.485])
    for i,v in enumerate(base.total_wait_p95):
        ax.plot([0,v],[i,i],color=line,lw=4)
        ax.plot(v,i,"o",color=ink,ms=8)
        ax.text(v+3,i,f"{v:.1f}",va="center",weight="bold")
    ax.set(xlim=(0,95),yticks=y,yticklabels=shifts,ylim=(5.6,-.6),xlabel="95th percentile (min)")
    ax.grid(axis="x")
    ax.set_title("Total waiting at the 95th percentile",loc="left",pad=14)
    save(fig,"02_waits","The right panel uses each visit’s total wait. Stage percentiles cannot be added. R3 adds one doctor to R0.")
    fig = page("03","The payoff from one more staff member",
               "Minutes of total waiting saved per visit relative to R0. Positive values favor the additional staff member.")
    p = paired[(paired.family=="capacity")&(paired.metric=="total_wait_mean")]
    for i,(label,col) in enumerate(zip(labels,colors)):
        ax=fig.add_axes([.137+.289*i,.195,.233,.47])
        g = p[p.contrast==f"R{i+1}-R0"].sort_values("case")
        v = -g.delta.to_numpy()
        ax.barh(np.arange(4),v,color=col,height=.42)
        ax.errorbar(v,np.arange(4),xerr=[v+g.upper95,-g.lower95-v],fmt="none",ecolor=ink,lw=1.7,capsize=5)
        limit = -g.lower95.min()*1.37
        for j,(_,z) in enumerate(g.iterrows()):
            ax.text(-z.lower95+.024*limit,j,f"{-z.delta:.2f}",va="center",size=11,weight="bold")
        ax.set(yticks=range(4),yticklabels=names if i==0 else [],ylim=(3.6,-.6),xlim=(0,limit),xlabel="Minutes saved")
        ax.set_title(f"R{i+1}   /   {label}",loc="left",color=col,pad=15)
        ax.grid(axis="x")
    save(fig,"03_marginal","Each panel uses its own scale. Whiskers show paired 95% date-cluster bootstrap intervals. Each change adds 10 scheduled staff-hours.")
    fig = page("04","Pressure moves downstream during a morning surge",
               "Mean waiting per visit (min). D3 keeps the same visit count as D0 and concentrates arrivals in the morning.")
    cmap=LinearSegmentedColormap.from_list("pressure",["#F1F6F8","#96CEC6","#007E77","#16334B"])
    for j,(key,label) in enumerate([("total_wait_mean","Total waiting"),("doctor_wait_mean","Doctor waiting")]):
        ax=fig.add_axes([.105+.473*j,.245,.352,.405])
        z=cap.pivot(index="resource",columns="case",values=key).to_numpy()
        ax.imshow(np.log1p(z),vmin=0,vmax=np.log(141),cmap=cmap,aspect="auto")
        ax.set(xticks=range(4),xticklabels=["D0","D1","D2","D3"],yticks=range(6),yticklabels=shifts)
        ax.xaxis.tick_top()
        ax.tick_params(length=0,pad=7)
        ax.set_title(label,loc="left",pad=16)
        for (a,b),v in np.ndenumerate(z):
            ax.text(b,a,f"{v:.1f}",weight="bold",color="white" if v>19 else ink,va="center",ha="center")
    fig.text(.106,.156,"D0  Baseline          D1  +30%          D2  +60%          D3  AM peak",weight="bold",size=12)
    save(fig,"04_pressure","Darker cells indicate longer waits on a common log(1 + minutes) scale. In D3, moving from R3 to R4 lowers total waiting but raises doctor waiting.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command",choices=("pilot","theory","full","verify","figures"))
    execute(parser.parse_args().command)


if __name__=="__main__":
    main()
