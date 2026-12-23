"""Phase 1: appointment exposure and RFID calibration. No queue simulation."""
from collections import Counter
import json
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd
from scipy import stats

import phase0_audit as base

ROOT = Path(__file__).resolve().parent
SEED, DRAWS = 20261221, 4000
CUTOFF = "2025-12-01"
NODES = base.NODES
WAITS = [k + "_wait" for k in NODES]
SERVICES = base.SERVICES
MOVES = ["registration_to_vitals", "vitals_to_doctor"]
STEPS = [WAITS[0], SERVICES[0], MOVES[0], WAITS[1], SERVICES[1], MOVES[1], WAITS[2], SERVICES[2]]
INPUTS = [k for k in STEPS if k not in WAITS]
FIELDS = STEPS + ["wait_sum", "service_sum", "transfer_sum", "total"]
MODELS = ("Empirical", "Gamma", "Lognormal", "Exponential")
DISTS = {"Gamma":stats.gamma, "Lognormal":stats.lognorm, "Exponential":stats.expon}
GRID = np.arange(241)
check = base.require


def save(out, name, rows):
    pd.DataFrame(rows).to_csv(out / (name+".csv"), index=False, encoding="utf-8-sig",
                              float_format="%.10g", mode="x")


def slot_table(slots, a):
    """Count records at slot grain before rolling up to days, including empty slots."""
    check(slots.slot_id.is_unique and a.slot_id.notna().all() and a.slot_id.isin(slots.slot_id).all(),
          "Invalid slot key")
    s = slots.set_index("slot_id")
    for key in ("appointment_date", "appointment_time"):
        check(a[key].eq(a.slot_id.map(s[key])).all(), "Appointment clock mismatch")
    check(a.status.isin(["cancelled","attended","did not attend","unknown","scheduled"]).all(),
          "Unknown status code")
    table = pd.crosstab(a.slot_id, a.status).reindex(index=s.index, columns=[
        "cancelled","attended","did not attend","unknown","scheduled"], fill_value=0)
    table = table.rename(columns={"did not attend":"no_show"})
    table["records"] = table.sum(axis=1)
    table["slots"] = 1
    table["ever_booked"] = table.records.gt(0)
    table["multi_record"] = table.records.gt(1)
    table["resolved"] = table.attended + table.no_show
    table["noncancelled"] = table.records - table.cancelled
    table["occupied"] = table.noncancelled.gt(0)
    table["multiple_active"] = table.noncancelled.gt(1)
    table["available_flag"] = s.is_available
    table["flag_mismatch"] = table.available_flag.eq(table.occupied)
    table["cancel_only"] = table.cancelled.gt(0) & ~table.occupied
    table["reused_after_cancel"] = table.cancelled.gt(0) & table.occupied
    dates = pd.to_datetime(a.scheduling_date)
    latest = dates[a.status.eq("cancelled")].groupby(a.slot_id).max()
    first_active = dates[a.status.ne("cancelled")].groupby(a.slot_id).min()
    table["later_booking_date"] = first_active.reindex(s.index).gt(latest.reindex(s.index))
    table["parallel_clock"] = s.duplicated(["appointment_date","appointment_time"],keep=False)
    return table.assign(date=s.appointment_date)


def capacity(out):
    """Audit the slot calendar and estimate weekday and period attendance inputs."""
    keys = {"slot_id":str}
    slots = pd.read_csv(ROOT/"slots.csv", dtype=keys)
    a = pd.read_csv(ROOT/"appointments.csv", dtype=keys,
                    usecols=["slot_id","appointment_time","appointment_date","status",
                             "scheduling_date","check_in_time"])
    t = slot_table(slots, a)
    check(not t[["multiple_active","parallel_clock","flag_mismatch"]].any().any(), "Review calendar")
    check(a.check_in_time.notna().eq(a.status.eq("attended")).all(), "Check-in status mismatch")
    daily = t.groupby("date").sum().reset_index()
    daily["historical"] = daily.date.lt(CUTOFF)
    daily["occupied_fraction"] = daily.occupied / daily.slots
    daily["attended_fraction"] = (daily.attended / daily.slots).where(daily.historical)
    save(out, "calendar_daily", daily)
    rows = []
    for scope, d in [("all",daily), ("historical",daily[daily.historical]), ("future",daily[~daily.historical])]:
        for k in daily.columns.drop(["date","historical"]):
            x = d[k]
            rows.append(dict(scope=scope,days=len(x),metric=k,total=x.sum() if "fraction" not in k else None,
                             mean=x.mean(),std=x.std(),min=x.min(),p50=x.median(),p95=x.quantile(.95),max=x.max()))
    save(out, "calendar_summary", rows)
    h = daily[daily.historical]
    # Use resolved, non-cancelled rosters only. These rates are scenario inputs, not validation estimates.
    valid = a[a.appointment_date.lt(CUTOFF) & a.status.isin(["attended","did not attend"])].copy()
    valid["weekday"] = pd.to_datetime(valid.appointment_date).dt.weekday
    valid["period"] = np.searchsorted([12,15], valid.appointment_time.str[:2].astype(int), side="right")
    valid["offset_sec"] = (pd.to_timedelta(valid.check_in_time) -
                           pd.to_timedelta(valid.appointment_time)).dt.total_seconds()
    cells = []
    for (weekday,period), g in valid.groupby(["weekday","period"]):
        offsets = g.offset_sec.dropna().astype(int)
        cells.append(dict(weekday=int(weekday), period=int(period), n=len(g),
                          p_show=len(offsets)/len(g), offset_seconds_counts=counts(offsets)))
    return dict(source="Medscheduler synthetic", calendar_daily="calendar_daily.csv",
                source_roster="../appointments.csv", historical_before=CUTOFF,
                historical_days=len(h), slots_per_day=int(h.slots.iloc[0]), slot_interval_min=15,
                replay="Sample one historical slot day, keep attended only, use check_in_time on appointment_date. No thinning.",
                stochastic="Sample one historical day, retain attended and did not attend rows at booked times. Draw show once per row. If present add a sampled offset in seconds. No extra cancellation.",
                unresolved="exclude unknown and scheduled; never impute as no-show",
                time_origin="08:00 local; retain preopening check-ins", weekday_0="Monday",
                period_start_hours=[8,12,15], cells=cells,
                warning="All historical dates pooled for calibration only. No held-out performance claim.")


def counts(s):
    return [[int(k),int(v)] for k,v in sorted(Counter(s).items())]


def samples():
    # Frozen derivatives intentionally contain no dates. Recover registration date in memory only.
    """Cross-check local duration samples against the workbook before date grouping."""
    raw = pd.read_excel(base.EXT / "rfid/RFID data.xlsx")
    t = raw.iloc[:,1:].apply(base.parse_time)
    d = base.times(t)
    masks = base.rfid_masks(raw,t,d)
    result = {}
    for name in ("B","C"):
        frame = pd.read_csv(ROOT / "phase0/private" / f"RFID_{name}.csv")
        dated = d.loc[masks[name]].assign(year=t.iloc[:,0].dt.year.astype("int64"))
        check(dated.reset_index(drop=True).equals(frame), "Frozen RFID mismatch")
        frame["date"] = t.loc[masks[name]].iloc[:,0].dt.normalize().to_numpy()
        for k, cols in [("wait_sum",WAITS),("service_sum",SERVICES),("transfer_sum",MOVES)]:
            frame[k] = frame[cols].sum(axis=1)
        check(frame[STEPS].ge(0).all().all() and frame[STEPS].sum(axis=1).eq(frame.total).all(),
              "Invalid visit trajectory")
        result[name] = frame
    return result


def tail_mask(x):
    return x >= np.quantile(x, .90)


def describe_groups(sample, frame, acc):
    for year, data in [("all",frame), *frame.groupby("year")]:
        tag = dict(sample=sample,year=str(year),days=data.date.nunique())
        tail = tail_mask(data.total)
        for group, sub in [("all",data),("top",data[tail]),("rest",data[~tail])]:
            for key in FIELDS:
                x = sub[key]
                ref = sub.wait_sum if key in WAITS else sub.total
                acc["flow"].append(dict(**tag,group=group,n=len(x),metric=key,zero=x.eq(0).sum(),
                    mean=x.mean(),std=x.std(),cv=x.std()/x.mean() if x.mean()>0 else None,
                    min=x.min(),p25=x.quantile(.25),median=x.median(),p75=x.quantile(.75),
                    p90=x.quantile(.9),p95=x.quantile(.95),p99=x.quantile(.99),max=x.max(),
                    total_minutes=x.sum(),share_of_flow=x.sum()/sub.total.sum(),
                    share_of_group_wait=x.sum()/ref.sum() if key in WAITS else None,
                    fraction_of_all_minutes_for_metric=x.sum()/data[key].sum()))
            for node in NODES:
                w,s,r,p = base.stage_metrics(sub,node)
                acc["stages"].append(dict(**tag,group=group,n=len(sub),node=node,mean_wait=w,
                    mean_service=s,waiting_to_service=r,waiting_share=p))
        for k in FIELDS:
            a,b = data.loc[tail,k],data.loc[~tail,k]
            acc["long_flow"].append(dict(**tag,metric=k,threshold=data.total.quantile(.9),
                top_n=len(a),rest_n=len(b),top_mean=a.mean(),rest_mean=b.mean(),
                difference=a.mean()-b.mean(),share_of_excess_total=(a.mean()-b.mean())/
                (data.loc[tail,"total"].mean()-data.loc[~tail,"total"].mean()),
                top_share_of_all_wait=a.sum()/data.wait_sum.sum() if k in WAITS+["wait_sum"] else None))
        corr = data[STEPS].corr(method="spearman")
        for i, left in enumerate(STEPS):
            for right in STEPS[i+1:]:
                acc["spearman"].append(dict(**tag,left=left,right=right,rho=corr.at[left,right],
                     both_inputs=left in INPUTS and right in INPUTS))


def date_weights(dates, draws, seed):
    """Draw whole dates with replacement within each year; a selected day keeps all visits."""
    days, idx = np.unique(np.asarray(dates,dtype="datetime64[D]"),return_inverse=True)
    years = pd.DatetimeIndex(days).year
    rng = np.random.default_rng(seed)
    weights = np.zeros((draws,len(days)),dtype=np.int32)
    for y in np.unique(years):
        which = np.flatnonzero(years==y)
        n = len(which)
        weights[:,which] = rng.multinomial(n,np.full(n,1/n),size=draws)
    return weights[:,idx]


def bootstrap(sample, frame, acc):
    """Resample whole collection days for uncertainty intervals."""
    w = date_weights(frame.date,DRAWS,SEED)
    def record(group,metric,stat,estimate,values):
        lo,hi = np.nanquantile(values,[.025,.975])
        acc["cluster_intervals"].append(dict(sample=sample,year=group,metric=metric,statistic=stat,
            estimate=estimate,lower95=lo,upper95=hi,draws=len(values),
            valid_draws=int(np.isfinite(values).sum())))
    means = {}
    for group, use in [("all",np.ones(len(frame),bool)),("2019",frame.year.eq(2019).to_numpy()),
                       ("2021",frame.year.eq(2021).to_numpy())]:
        g = frame.loc[use]
        wg = w[:,use]
        n = wg.sum(axis=1)
        x = g[FIELDS].to_numpy()
        mu = (wg.astype(float) @ x) / n[:,None]
        sd = np.sqrt(np.maximum(0, (wg.astype(float) @ (x*x) - n[:,None]*mu**2)/(n[:,None]-1)))
        means[group] = mu
        for j,k in enumerate(FIELDS):
            record(group,k,"mean",x[:,j].mean(),mu[:,j])
            cv = np.divide(sd[:,j],mu[:,j],out=np.full(len(n),np.nan),where=mu[:,j]>0)
            record(group,k,"cv",g[k].std()/g[k].mean(),cv)
            order = np.argsort(x[:,j])
            cumulative = np.cumsum(wg[:,order],axis=1,dtype=np.int32)
            for p in (.5,.9,.95):
                pos = p*(n-1)
                i = (cumulative <= np.floor(pos)[:,None]).sum(axis=1)
                h = (cumulative <= np.ceil(pos)[:,None]).sum(axis=1)
                q = x[order[i],j] + (pos-np.floor(pos))*(x[order[h],j]-x[order[i],j])
                record(group,k,f"p{int(p*100)}",np.quantile(x[:,j],p),q)
                if k=="total" and p==.9:
                    # Re-estimate the tail boundary in every resample; retain all ties.
                    top = wg * (x[:,j] >= q[:,None])
                    waits = g[WAITS].to_numpy()
                    top_waits = top.astype(float) @ waits
                    observed = waits[tail_mask(x[:,j])].sum(axis=0)
                    for l,key in enumerate(WAITS):
                        record(group,key,"top_wait_composition",observed[l]/observed.sum(),
                               top_waits[:,l]/top_waits.sum(axis=1))
                    record(group,"wait_sum","tail_capture",observed.sum()/waits.sum(),
                           top_waits.sum(axis=1)/(wg.astype(float) @ waits.sum(axis=1)))
        for node in NODES:
            _,_,ratio,share = base.stage_metrics(g,node)
            a,b = (mu[:,FIELDS.index(node+s)] for s in ["_wait","_service"])
            record(group,node,"wait_service",ratio,a/b)
            record(group,node,"wait_share",share,a/(a+b))
    for j,k in enumerate(FIELDS):
        a,b = [frame.loc[frame.year.eq(y),k] for y in (2019,2021)]
        diff = means["2021"][:,j] - means["2019"][:,j]
        record("2021-2019",k,"mean_diff",b.mean()-a.mean(),diff)
        acc["year_comparison"].append(dict(sample=sample,metric=k,mean_2019=a.mean(),mean_2021=b.mean(),
             difference=b.mean()-a.mean(),lower95=np.quantile(diff,.025),upper95=np.quantile(diff,.975),
             median_2019=a.median(),median_2021=b.median(),p95_2019=a.quantile(.95),p95_2021=b.quantile(.95),
             ks_distance=stats.ks_2samp(a,b,method="asymp").statistic))
    # Cluster uncertainty for all dependency pairs, with mid-ranks recomputed after each draw.
    x = frame[STEPS].to_numpy()
    corr = np.empty((DRAWS,len(STEPS),len(STEPS)))
    for i,weights in enumerate(w):
        ranks = stats.rankdata(np.repeat(x,weights,axis=0),axis=0)
        corr[i] = np.corrcoef(ranks,rowvar=False)
    for row in acc["spearman"]:
        if row["sample"]==sample and row["year"]=="all":
            column = corr[:,STEPS.index(row["left"]),STEPS.index(row["right"])]
            row["lower95"], row["upper95"] = np.quantile(column,[.025,.975])

def fit_models(values):
    """Fit the prespecified marginals to positive observations with separate zero mass."""
    x = np.asarray(values,dtype=float)
    positive = x[x>0]
    check(np.isfinite(x).all() and (x>=0).all() and np.ptp(positive)>0,"Need variable positive times")
    p0 = float(np.mean(x==0))
    fits = {"Empirical":{"minute_counts":counts(x)}}
    for name,dist in DISTS.items():
        params = dist.fit(positive,floc=0)
        fits[name] = dict(p_zero=p0,shape=float(params[0]) if len(params)==3 else None,
                          loc=0,scale=float(params[-1]))
    return fits


def frozen(name,params):
    shape = [] if params["shape"] is None else [params["shape"]]
    return DISTS[name](*shape,loc=0,scale=params["scale"])


def grid_cdf(name,params):
    if name=="Empirical":
        val,freq = np.array(params["minute_counts"]).T
        return np.cumsum(np.bincount(val,weights=freq,minlength=len(GRID)))[:len(GRID)] / freq.sum()
    # Observed minute bins: zero atom, positive component rounded to nearest minute, minimum 1.
    cdf = frozen(name,params).cdf(GRID+.5)
    cdf[0] = 0
    return params["p_zero"] + (1-params["p_zero"])*cdf


def validation_splits(dates):
    dates = np.asarray(dates)
    for date in np.unique(dates):
        test = dates==date
        yield pd.Timestamp(date).date().isoformat(), ~test, test


def compare_fits(sample,frame,acc):
    result = {}
    for key in INPUTS:
        x = frame[key].to_numpy()
        fits = fit_models(x)
        result[key] = fits
        for name,par in fits.items():
            row = dict(sample=sample,metric=key,model=name,n=len(x),n_positive=int((x>0).sum()),
                       p_zero=float((x==0).mean()))
            if name!="Empirical":
                positive = x[x>0]
                ll = frozen(name,par).logpdf(positive).sum()
                k = 1 if name=="Exponential" else 2
                row.update(**par,positive_loglik=ll,positive_aic=2*k-2*ll,
                           positive_bic=np.log(len(positive))*k-2*ll)
            row["cdf_gap_in_sample"] = np.max(np.abs(grid_cdf(name,par)-grid_cdf("Empirical",fits["Empirical"])))
            acc["fit_parameters"].append(row)
        for day,train,test in validation_splits(frame.date):
            fit = fit_models(x[train])
            observed = x[test]
            binary = observed[:,None]<=GRID
            for name,par in fit.items():
                cdf = grid_cdf(name,par)
                # Ranked probability score for recorded minutes. No test-derived bins.
                scores = ((binary-cdf)**2).sum(axis=1)
                acc["date_folds"].append(dict(sample=sample,metric=key,date=day,model=name,
                    train_n=int(train.sum()),test_n=int(test.sum()),rps=scores.mean(),
                    ks_grid=np.max(np.abs(binary.mean(axis=0)-cdf)),
                    mae_cdf_sum=np.abs(binary.mean(axis=0)-cdf).sum(),
                    pred_mean_capped=(1-cdf).sum(),obs_mean_capped=np.minimum(observed,241).mean(),
                    p95_abs_error=abs(np.searchsorted(cdf,.95)-np.quantile(np.minimum(observed,241),.95))))
    joint = Counter(tuple(map(int,row)) for row in frame[INPUTS].to_numpy())
    return dict(n=len(frame),dates=int(frame.date.nunique()),marginals=result,
                joint_values_and_frequency=[[*key,n] for key,n in sorted(joint.items())])


def aggregate_scores(folds):
    scores = []
    for (sample,metric,model),g in pd.DataFrame(folds).groupby(["sample","metric","model"]):
        scores.append(dict(sample=sample,metric=metric,model=model,folds=len(g),n=g.test_n.sum(),
            visit_rps=np.average(g.rps,weights=g.test_n),day_rps=g.rps.mean(),
            day_ks=g.ks_grid.mean(),day_cdf_abs_sum=g.mae_cdf_sum.mean(),
            day_mean_mae=(g.obs_mean_capped-g.pred_mean_capped).abs().mean(),
            day_p95_mae=g.p95_abs_error.mean()))
    df = pd.DataFrame(scores)
    df["rank"] = df.groupby(["sample","metric"]).visit_rps.rank(method="min")
    return df.sort_values(["sample","metric","rank"])


def external_reference(groups):
    quality = pd.read_csv(ROOT/"phase0/data_quality_summary.csv")
    na = quality.loc[quality.source.eq("NAMCS")]
    cols = ["n","mean","std","cv","median","p90","p95","p99"]
    rows = []
    for group in ["reported","reported.SPECCAT=1","including_imputed"]:
        ref = na.loc[na["sample"].eq(group)].set_index("metric").value
        rows.append(dict(source="NAMCS",group=group,**{c:float(ref["TIMEMD."+c]) for c in cols}))
    for tag,g in groups.items():
        x = g.doctor_service
        rows.append(dict(source="RFID",group=tag,n=len(x),mean=x.mean(),std=x.std(),cv=x.std()/x.mean(),
                         median=x.median(),p90=x.quantile(.9),p95=x.quantile(.95),p99=x.quantile(.99)))
    return pd.DataFrame(rows)


def calibrate(out):
    """Build local calibration tables and the private joint empirical parameter file."""
    acc = {k:[] for k in ["flow","stages","long_flow","year_comparison","cluster_intervals",
                          "spearman","fit_parameters","date_folds"]}
    config = dict(schema_version=1,time_unit="minutes",seed=SEED,bootstrap_draws=DRAWS,
        demand=capacity(out), primary="B",sensitivity="C",
        routing=["registration","vitals","doctor"],columns=INPUTS,
        default_sampling="Draw one joint row per visit with probability last_column / n. Use first five values in columns order. Do not sample waits.",
        joint_last_column="frequency", source="External RFID observed minutes, zero values retained",
        independent_sensitivity="Draw each Empirical minute_counts pair with probability count / n independently.",
        continuous_sensitivity="Draw zero with p_zero, else scipy gamma(a=shape), lognorm(s=shape), or expon with supplied scale, loc=0. For comparison to recorded minutes round positives to nearest minute, minimum one.",
        limitations="No staffing, queue discipline, actual clinic arrivals or validated capacity inferred. Use separate synthetic demand scenarios.",
        samples={})
    groups = samples()
    for name,data in groups.items():
        describe_groups(name,data,acc)
        bootstrap(name,data,acc)
        config["samples"][name] = compare_fits(name,data,acc)
    for key,rows in acc.items():
        save(out,key,rows)
    scores = aggregate_scores(acc["date_folds"])
    save(out,"fit_validation",scores)
    save(out,"namcs_reference",external_reference(groups))
    with (out/"phase2_parameters.json").open("x",encoding="utf-8") as f:
        json.dump(config,f,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    return groups,acc,scores


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true",help="Rebuild in a temporary directory and compare tables and JSON")
    args = parser.parse_args()
    target = ROOT/"phase1"
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        out = Path(tmp)/"phase1"
        out.mkdir()
        calibrate(out)
        if args.verify:
            for path in out.iterdir():
                if path.suffix in (".json",".csv"):
                    check(path.read_bytes()==(target/path.name).read_bytes(),"Mismatch "+path.name)
            print("Tables and JSON verified")
        else:
            check(not target.exists(),"phase1 exists. Use --verify for a read-only rerun.")
            out.rename(target)
            print("Created phase1")


if __name__=="__main__":
    main()
