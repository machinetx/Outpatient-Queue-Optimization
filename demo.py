"""Small, fictional, single-day example. No research data, fitting or roster search."""
from pathlib import Path
import csv

import numpy as np

from phase2.simulator import Patient, Shift
from phase3.optimizer import Planner
from phase3.shifts import clock, cost_parts, ledger, verify, pool
from phase4.adapter import full_day

ROOT = Path(__file__).resolve().parent
# Hand-written teaching examples, in minutes. These are not observed RFID rows.
# Registration, walk to vitals, vitals, walk to physician, physician.
EXAMPLES = ((3.5, 2, 5.5, 1, 14), (6.5, 1, 9, 3, 19),
            (4.5, 0, 8, 2, 26), (2.5, 1, 7, 3, 11))


def minute(text):
    """Convert a planned local time to minutes after 08:00."""
    h,m = map(int,text.split(":"))
    return 60*(h-8)+m


def published_rosters():
    """Load only the published employee templates used in data-free regression tests."""
    teams = {}
    with (ROOT/"results/optimization/rosters.csv").open(encoding="utf-8-sig",newline="") as f:
        for row in csv.DictReader(f):
            rest = ((minute(row["break_start"]),minute(row["break_end"])),) if row["break_start"] else ()
            teams.setdefault(row["label"],[]).append(Shift(
                row["employee"],row["role"],minute(row["start_time"]),minute(row["end_time"]),
                rest,row["clears"]=="True"))
    return {k:tuple(v) for k,v in teams.items()}


def example():
    """Solve one illustrative coverage request, then run those shifts through SimPy."""
    demand = np.ones((3,20),dtype=int)
    demand[2,6:14] = 2
    planner = Planner()
    shifts = planner.solve(demand,"fictional example")
    if shifts is None:
        raise RuntimeError("The example coverage could not be solved. Check SciPy and HiGHS.")
    verify(shifts,demand,pool())
    # 32 fictional bookings, with deterministic arrival offsets and no missed calls.
    patients = tuple(Patient(i+1,slot+(-6,1,-11,2)[i%4],slot,EXAMPLES[i%4])
                     for i,slot in enumerate(range(0,576,18)))
    result = full_day(patients,shifts)
    hours,_ = ledger(result)
    wait = result.waits()
    totals = wait.sum(axis=1)
    return shifts,dict(completed=len(patients)-len(result.reasons),
                       planned_hours=hours[:,0].sum(),paid_hours=hours[:,7].sum(),
                       cost=cost_parts(shifts,hours)[:,4].sum(),mean=totals.mean(),
                       p95=np.quantile(totals,.95),over30=(totals>30).mean(),
                       by_station=wait.mean(axis=0))


def main():
    """Print aggregate results only. Never write into the frozen result folders."""
    shifts,k = example()
    print("SYNTHETIC DEMO ONLY  |  One illustrative day  |  No research estimates")
    print("MILP shift assignment (local time)")
    for s in shifts:
        rest = ", ".join(clock(a)+"-"+clock(b) for a,b in s.breaks) or "-"
        print(f"{s.staff}  {s.role:12}  {clock(s.start)}-{clock(s.end)}  break {rest:12} "
              f"{'authorized closer' if s.clears else ''}")
    print(f"Completed {k['completed']}/32   |   Planned {k['planned_hours']:.1f} h   |   "
          f"Paid {k['paid_hours']:.2f} h   |   Cost {k['cost']:.2f} relative units")
    print("Mean wait (min)   Registration %.2f  >  Vitals %.2f  >  Physician %.2f"%tuple(k['by_station']))
    print(f"Total wait (min)  Mean {k['mean']:.2f}   P95 {k['p95']:.2f}   Above 30 min {k['over30']:.2%}")


if __name__=="__main__":
    main()
