"""Replay the unchanged holdout once and verify every case. No policy selection here."""
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phase4 import experiments as exp
from phase4.adapter import clock, ensure, OUT, prior, frozen


def verify():
    lock = OUT/"policy_lock.json"
    doc = json.loads(lock.read_text("utf8"))
    ensure(doc["hashes"]==exp.hashes() and
           prior.digest(lock)==(OUT/"validation_lock.txt").read_text("utf8").split()[0],
           "Freeze check failed")
    dates = pd.read_csv(OUT/"dates.csv")
    groups = exp.run_panel(dates,"validation",frozen(),doc["selected"])
    dates = dates.loc[dates.split=="validation","date"]
    reference = pd.read_csv(OUT/"stress_summary.csv").fillna({"absent":""}).set_index(
        ["scene","plan","absent","action"])
    ensure(set(reference.index)==set(groups),"Replay lost cases")
    decisions,finished = [],[]
    for key,rows in groups.items():
        p,_ = exp.scores(rows)
        for col,v in p.items():
            if isinstance(v,str):
                continue
            np.testing.assert_allclose(reference.at[key,col],v,rtol=1e-9,atol=1e-9,equal_nan=True)
        case = exp.record(key)
        scene,plan,missing,action = key
        if scene=="S2" and p["no_closer"]==0:
            for dt,(_,_,stats,_) in zip(dates,rows):
                for rep,day in enumerate(stats):
                    values = dict(zip(exp.DAY,day))
                    ensure(values["unfinished"]==0 and np.isfinite(values["clear"]),"Clearance failed")
                    finished.append(dict(**case,date=dt,rep=rep,clear_minute=values["clear"],
                                         clear_time=clock(values["clear"]),backlog18=values["backlog18"],
                                         doctor_queue18=values["doctor_q18"],unfinished=0))
        if not action.startswith("A2"):
            continue
        data = dict(zip(exp.DAY,np.vstack([r[2] for r in rows]).T))
        executed = np.isfinite(data["start"])
        alerts = np.isfinite(data["alert"])
        lag = data["start"][executed]-data["alert"][executed]
        lead = int(action.split("_")[1])
        ensure(np.all((lag>=lead)&(lag<lead+30)) and
               np.all(data["start"][executed]<=360) and
               np.all(data["added_plan"]==4*executed),"Illegal support shift")
        before = data["alert"][executed]
        decisions.append(dict(**case,alerts=alerts.sum(),executions=executed.sum(),
                           too_late=p["too_late"],unavailable=p["reserve_unavailable"],
                           mean_alert_all=p["alert_time"],mean_alert_executed=clock(exp.average(before)),
                           mean_start_executed=p["start_time"],mean_lag=exp.average(lag),
                           pre_wait=p["pre_wait"],pre_doctor=p["pre_doctor"]))
    exp.write("dispatch_audit",decisions)
    exp.write("authorized_absence_paths",finished)
    print("Replay matched",len(groups),"cases and",len(finished),"authorized absence paths")


if __name__=="__main__":
    verify()
