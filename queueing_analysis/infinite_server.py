"""Empirical infinite-server offered load, analytical M/G/inf checks, and controlled comparison.

Run via:
    python -B -m queueing_analysis.infinite_server [theory|compare|figures|all]
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from phase2 import experiments as ex
from phase2.simulator import ROLES, CLOSE, ensure
from phase3 import experiments as p3
from phase3.optimizer import Planner, workload as phase3_workload
from phase3.shifts import CFG, PRICE, clock, coverage, pool, verify

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "results"
FIG = HERE / "figures"

EVAL_SEED = 20261225
SCENARIOS = ("D0", "D1", "D3")
SCENARIO_LABELS = {
    "D0": "Normal Demand (D0)",
    "D1": "+30% Demand (D1)",
    "D3": "Morning Peak (D3)",
}
SLOT_MINUTES = 30.0
N_SLOTS = 20
SLOT_EDGES = np.arange(0.0, CLOSE + 1.0, SLOT_MINUTES)


def write_csv(name: str, rows) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.csv"
    pd.DataFrame(rows).to_csv(path, index=False, float_format="%.12g", encoding="utf-8-sig")
    return path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# 1. Core Infinite-Server Offered Load Engine
# ---------------------------------------------------------------------------

def uncongested_intervals(patients, clinic_open: float | None = 0.0) -> np.ndarray:
    """Compute uncongested [start, end) intervals for Registration, Vitals, Doctor.

    Parameters
    ----------
    patients : sequence of Patient
        Patients with `.arrival` (minutes from 08:00) and `.times` =
        (s_reg, tr_rv, s_vit, tr_vd, s_doc).
    clinic_open : float or None
        Clinic opening minute (default 0.0 = 08:00). Pre-opening arrivals wait until
        `clinic_open` to become service-eligible. Pass None for unshifted theoretical streams.

    Returns
    -------
    np.ndarray of shape (n_patients, 3, 2)
        intervals[i, j, 0] = start_j, intervals[i, j, 1] = end_j.
    """
    n = len(patients)
    out = np.empty((n, 3, 2), dtype=float)
    for i, p in enumerate(patients):
        t = p.arrival if clinic_open is None else max(clinic_open, p.arrival)
        for j in range(3):
            s = float(p.times[2 * j])
            ensure(s >= 0.0, "Negative service duration")
            a = float(t)
            b = a + s
            out[i, j, 0] = a
            out[i, j, 1] = b
            if j < 2:
                tr = float(p.times[2 * j + 1])
                ensure(tr >= 0.0, "Negative transfer duration")
                t = b + tr
    return out


def interval_occupancy(
    starts: np.ndarray,
    ends: np.ndarray,
    slot_edges: np.ndarray = SLOT_EDGES,
    close_time: float = float(CLOSE),
) -> tuple[np.ndarray, float, float]:
    """Exact overlap occupancy minutes per slot plus post-close and pre-open residual minutes.

    For each service interval [a, b) and slot [L_k, R_k):
        overlap = max(0, min(b, R_k) - max(a, L_k))
    Post-close residual minutes cover [close_time, +inf).
    Pre-open residual minutes cover (-inf, slot_edges[0]).
    """
    a = np.asarray(starts, dtype=float)
    b = np.asarray(ends, dtype=float)
    ensure(a.shape == b.shape and np.all(b >= a - 1e-12), "Invalid interval endpoints")
    edges = np.asarray(slot_edges, dtype=float)
    left = edges[:-1]
    right = edges[1:]
    if a.size == 0:
        return np.zeros(len(left), dtype=float), 0.0, 0.0
    overlaps = np.maximum(0.0, np.minimum(b[:, None], right[None, :]) - np.maximum(a[:, None], left[None, :]))
    slot_minutes = overlaps.sum(axis=0)
    postclose = float(np.maximum(0.0, b - np.maximum(a, close_time)).sum())
    preopen = float(np.maximum(0.0, np.minimum(b, edges[0]) - a).sum())
    return slot_minutes, postclose, preopen


def pointwise_occupancy(starts: np.ndarray, ends: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """Compute N(t) = sum_i I(a_i <= t < b_i) on a sorted time grid."""
    a = np.asarray(starts, dtype=float)
    b = np.asarray(ends, dtype=float)
    t = np.asarray(grid, dtype=float)
    if a.size == 0:
        return np.zeros(len(t), dtype=float)
    s_sorted = np.sort(a)
    e_sorted = np.sort(b)
    entered = np.searchsorted(s_sorted, t, side="right")
    exited = np.searchsorted(e_sorted, t, side="right")
    return (entered - exited).astype(float)


def offered_load(
    groups,
    slot_minutes: float = SLOT_MINUTES,
    horizon: float = float(CLOSE),
    grid_step: float = 1.0,
    grid_end: float = 660.0,
    targets=None,
    role_limits=None,
    clinic_open: float | None = 0.0,
) -> tuple[np.ndarray, dict]:
    """Empirical Infinite-Server Offered Load across 3 tandem nodes and sample paths.

    No queueing delay or finite-capacity backlog carry-over is injected.
    Each patient's uncongested service interval [a, b) contributes exact overlap minutes
    to every 30-min slot it intersects, while post-close work (>= horizon) is recorded
    separately to preserve exact workload conservation:
        sum_k slot_work[r, k] + postclose_work[r] + preopen_work[r] == sum_i S_{i, r}.
    """
    paths = [day for group in groups for day in group]
    n_paths = len(paths)
    ensure(n_paths > 0, "At least one sample path is required")
    n_slots = int(round(horizon / slot_minutes))
    ensure(abs(n_slots * slot_minutes - horizon) < 1e-9, "Horizon must be a multiple of slot_minutes")
    edges = np.arange(0.0, horizon + 1e-9, slot_minutes)
    grid = np.arange(0.0, grid_end + 1e-9, grid_step)

    targets_arr = np.asarray(CFG["targets"] if targets is None else targets, dtype=float)
    limits_arr = np.asarray(CFG["role_limits"] if role_limits is None else role_limits, dtype=int)
    ensure(targets_arr.shape == (3,) and np.all(targets_arr > 0), "Invalid target utilization")
    ensure(limits_arr.shape == (3,) and np.all(limits_arr >= 1), "Invalid role limits")

    slot_work = np.zeros((n_paths, 3, n_slots), dtype=float)
    arrivals = np.zeros((n_paths, 3, n_slots), dtype=float)
    postclose_arrivals = np.zeros((n_paths, 3), dtype=float)
    postclose_work = np.zeros((n_paths, 3), dtype=float)
    preopen_work = np.zeros((n_paths, 3), dtype=float)
    total_service = np.zeros((n_paths, 3), dtype=float)
    point_sum = np.zeros((3, len(grid)), dtype=float)
    point_sq = np.zeros((3, len(grid)), dtype=float)
    max_conservation_err = 0.0

    for i, patients in enumerate(paths):
        intervals = uncongested_intervals(patients, clinic_open=clinic_open)
        for j in range(3):
            starts = intervals[:, j, 0]
            ends = intervals[:, j, 1]
            durations = ends - starts
            sw, post, pre = interval_occupancy(starts, ends, edges, close_time=horizon)
            slot_work[i, j] = sw
            postclose_work[i, j] = post
            preopen_work[i, j] = pre
            tot = float(durations.sum())
            total_service[i, j] = tot
            err = abs(float(sw.sum()) + post + pre - tot)
            if err > max_conservation_err:
                max_conservation_err = err
            # Uncongested entry counts per slot (strictly separating >= horizon arrivals)
            if starts.size:
                in_open = (starts >= 0.0) & (starts < horizon)
                if np.any(in_open):
                    idx = np.floor(starts[in_open] / slot_minutes).astype(int)
                    arrivals[i, j] = np.bincount(idx, minlength=n_slots)
                postclose_arrivals[i, j] = float(np.sum(starts >= horizon))
            nt = pointwise_occupancy(starts, ends, grid)
            point_sum[j] += nt
            point_sq[j] += nt * nt

    ensure(max_conservation_err < 1e-8, f"Workload conservation violated: {max_conservation_err}")
    m_point = point_sum / n_paths
    if n_paths > 1:
        var_point = np.maximum(0.0, (point_sq - n_paths * m_point * m_point) / (n_paths - 1))
    else:
        var_point = np.zeros_like(m_point)

    mean_slot_work = slot_work.mean(axis=0)
    m_interval = mean_slot_work / slot_minutes
    need = np.ceil(m_interval / targets_arr[:, None])
    d = np.clip(need, 1, limits_arr[:, None]).astype(int)

    info = dict(
        arrivals=arrivals.mean(axis=0),
        postclose_arrivals=postclose_arrivals.mean(axis=0),
        work_minutes=mean_slot_work,
        m_interval=m_interval,
        postclose_work=postclose_work.mean(axis=0),
        preopen_work=preopen_work.mean(axis=0),
        total_service=total_service.mean(axis=0),
        conservation_max_error=max_conservation_err,
        grid=grid,
        m_pointwise=m_point,
        var_pointwise=var_point,
        initial=d,
        n_paths=n_paths,
    )
    return d, info


# ---------------------------------------------------------------------------
# 2. Analytical M/M/inf and M/D/inf Verification (Strictly Separate from Bookings)
# ---------------------------------------------------------------------------

def mm_inf_analytic(t, lam: float, mu: float) -> np.ndarray:
    t_arr = np.asarray(t, dtype=float)
    return (lam / mu) * (1.0 - np.exp(-mu * np.maximum(0.0, t_arr)))


def mm_inf_interval_analytic(a: float, b: float, lam: float, mu: float) -> float:
    ensure(b > a >= 0.0, "Invalid interval")
    return (lam / mu) * (1.0 - (np.exp(-mu * a) - np.exp(-mu * b)) / (mu * (b - a)))


def md_inf_analytic(t, lam: float, s: float) -> np.ndarray:
    t_arr = np.asarray(t, dtype=float)
    return lam * np.minimum(np.maximum(0.0, t_arr), s)


def md_inf_interval_analytic(a: float, b: float, lam: float, s: float) -> float:
    ensure(b > a >= 0.0 and s >= 0.0, "Invalid interval or duration")
    if b <= s:
        return lam * 0.5 * (a + b)
    if a >= s:
        return lam * s
    part1 = 0.5 * (s * s - a * a)
    part2 = s * (b - s)
    return lam * (part1 + part2) / (b - a)


def simulate_poisson_infinite_server(
    lam: float,
    service_sampler,
    horizon: float = 300.0,
    slot_minutes: float = 30.0,
    n_reps: int = 3000,
    seed: int = EVAL_SEED,
    eval_points=None,
) -> dict:
    """Simulate homogeneous Poisson arrivals into an infinite-server system starting empty."""
    rng = np.random.default_rng(seed)
    edges = np.arange(0.0, horizon + 1e-9, slot_minutes)
    n_slots = len(edges) - 1
    grid = np.asarray([10.0, 20.0, 30.0, 45.0, 60.0, 90.0, 120.0, 180.0, 240.0, 299.0]
                      if eval_points is None else eval_points, dtype=float)

    slot_work = np.zeros((n_reps, n_slots), dtype=float)
    postclose = np.zeros(n_reps, dtype=float)
    total_service = np.zeros(n_reps, dtype=float)
    point_vals = np.zeros((n_reps, len(grid)), dtype=float)
    max_cons_err = 0.0

    for r in range(n_reps):
        n_arr = int(rng.poisson(lam * horizon))
        arrivals = np.sort(rng.uniform(0.0, horizon, size=n_arr))
        services = np.asarray(service_sampler(rng, n_arr), dtype=float)
        ends = arrivals + services
        sw, post, pre = interval_occupancy(arrivals, ends, edges, close_time=horizon)
        slot_work[r] = sw
        postclose[r] = post
        tot = float(services.sum())
        total_service[r] = tot
        max_cons_err = max(max_cons_err, abs(float(sw.sum()) + post + pre - tot))
        point_vals[r] = pointwise_occupancy(arrivals, ends, grid)

    m_slot = slot_work.mean(axis=0) / slot_minutes
    se_slot = (slot_work / slot_minutes).std(axis=0, ddof=1) / np.sqrt(n_reps)
    m_pt = point_vals.mean(axis=0)
    se_pt = point_vals.std(axis=0, ddof=1) / np.sqrt(n_reps)
    var_pt = point_vals.var(axis=0, ddof=1)
    return dict(
        edges=edges,
        grid=grid,
        m_slot=m_slot,
        se_slot=se_slot,
        m_point=m_pt,
        se_point=se_pt,
        var_point=var_pt,
        postclose_mean=float(postclose.mean()),
        total_service_mean=float(total_service.mean()),
        conservation_max_error=max_cons_err,
        n_reps=n_reps,
    )


def verify_analytical(n_reps: int = 3000, seed: int = EVAL_SEED, save: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run M/M/inf and M/D/inf analytical benchmark verifications."""
    rows = []
    summaries = []

    # 6.1 M/M/inf: lam=0.2/min, mu=0.05/min (E[S]=20 min, steady-state m(inf)=4.0)
    lam_mm, mu_mm, horizon = 0.2, 0.05, 300.0
    sim_mm = simulate_poisson_infinite_server(
        lam_mm,
        lambda rng, n: rng.exponential(1.0 / mu_mm, size=n),
        horizon=horizon,
        slot_minutes=30.0,
        n_reps=n_reps,
        seed=seed,
    )
    mm_pt_errs = []
    for t, emp, se, var in zip(sim_mm["grid"], sim_mm["m_point"], sim_mm["se_point"], sim_mm["var_point"]):
        ana = float(mm_inf_analytic(t, lam_mm, mu_mm))
        abs_err = abs(emp - ana)
        rel_err = abs_err / ana if ana > 0 else 0.0
        mm_pt_errs.append(rel_err)
        rows.append(dict(
            model="M/M/inf", kind="pointwise", t_start=t, t_end=t,
            analytic=ana, empirical=emp, se=se, abs_error=abs_err, rel_error=rel_err,
            variance=var, dispersion_ratio=var / emp if emp > 0 else np.nan,
        ))
    mm_slot_errs = []
    for k in range(len(sim_mm["edges"]) - 1):
        a, b = float(sim_mm["edges"][k]), float(sim_mm["edges"][k + 1])
        ana = mm_inf_interval_analytic(a, b, lam_mm, mu_mm)
        emp, se = float(sim_mm["m_slot"][k]), float(sim_mm["se_slot"][k])
        abs_err = abs(emp - ana)
        rel_err = abs_err / ana
        mm_slot_errs.append(rel_err)
        rows.append(dict(
            model="M/M/inf", kind="interval_30m", t_start=a, t_end=b,
            analytic=ana, empirical=emp, se=se, abs_error=abs_err, rel_error=rel_err,
            variance=np.nan, dispersion_ratio=np.nan,
        ))
    steady_emp = float(sim_mm["m_point"][-1])
    steady_ana = lam_mm / mu_mm
    summaries.append(dict(
        model="M/M/inf", params=f"lam={lam_mm}, mu={mu_mm}, T={horizon}",
        n_reps=n_reps, steady_analytic=steady_ana, steady_empirical=steady_emp,
        steady_rel_error=abs(steady_emp - steady_ana) / steady_ana,
        max_pointwise_rel_error=max(mm_pt_errs), max_interval_rel_error=max(mm_slot_errs),
        mean_dispersion_ratio=float(np.mean(sim_mm["var_point"] / sim_mm["m_point"])),
        postclose_work_mean=sim_mm["postclose_mean"],
        conservation_max_error=sim_mm["conservation_max_error"],
    ))

    # 6.2 M/D/inf: lam=0.1/min, deterministic s=45 min (spans 2-3 half-hour slots, m(inf)=4.5)
    lam_md, s_md = 0.1, 45.0
    sim_md = simulate_poisson_infinite_server(
        lam_md,
        lambda rng, n: np.full(n, s_md, dtype=float),
        horizon=horizon,
        slot_minutes=30.0,
        n_reps=n_reps,
        seed=seed + 1,
    )
    md_pt_errs = []
    for t, emp, se, var in zip(sim_md["grid"], sim_md["m_point"], sim_md["se_point"], sim_md["var_point"]):
        ana = float(md_inf_analytic(t, lam_md, s_md))
        abs_err = abs(emp - ana)
        rel_err = abs_err / ana if ana > 0 else 0.0
        md_pt_errs.append(rel_err)
        rows.append(dict(
            model="M/D/inf", kind="pointwise", t_start=t, t_end=t,
            analytic=ana, empirical=emp, se=se, abs_error=abs_err, rel_error=rel_err,
            variance=var, dispersion_ratio=var / emp if emp > 0 else np.nan,
        ))
    md_slot_errs = []
    for k in range(len(sim_md["edges"]) - 1):
        a, b = float(sim_md["edges"][k]), float(sim_md["edges"][k + 1])
        ana = md_inf_interval_analytic(a, b, lam_md, s_md)
        emp, se = float(sim_md["m_slot"][k]), float(sim_md["se_slot"][k])
        abs_err = abs(emp - ana)
        rel_err = abs_err / ana
        md_slot_errs.append(rel_err)
        rows.append(dict(
            model="M/D/inf", kind="interval_30m", t_start=a, t_end=b,
            analytic=ana, empirical=emp, se=se, abs_error=abs_err, rel_error=rel_err,
            variance=np.nan, dispersion_ratio=np.nan,
        ))
    steady_emp_md = float(sim_md["m_point"][-1])
    steady_ana_md = lam_md * s_md
    summaries.append(dict(
        model="M/D/inf", params=f"lam={lam_md}, s={s_md}, T={horizon}",
        n_reps=n_reps, steady_analytic=steady_ana_md, steady_empirical=steady_emp_md,
        steady_rel_error=abs(steady_emp_md - steady_ana_md) / steady_ana_md,
        max_pointwise_rel_error=max(md_pt_errs), max_interval_rel_error=max(md_slot_errs),
        mean_dispersion_ratio=float(np.mean(sim_md["var_point"] / sim_md["m_point"])),
        postclose_work_mean=sim_md["postclose_mean"],
        conservation_max_error=sim_md["conservation_max_error"],
    ))

    detail_df = pd.DataFrame(rows)
    summary_df = pd.DataFrame(summaries)
    if save:
        write_csv("analytical_verification", detail_df)
        write_csv("analytical_summary", summary_df)
    return detail_df, summary_df


# ---------------------------------------------------------------------------
# 3. Date Splits & CRN Cohort Generation (Reuse Phase 3 Dev + New Frozen Holdout)
# ---------------------------------------------------------------------------

def build_dates() -> pd.DataFrame:
    """Reuse Phase 3 development dates; freeze 50 brand-new 2025+ evaluation dates."""
    p3_dates = pd.read_csv(ROOT / "phase3/results/dates.csv")
    dev = p3_dates[p3_dates.split == "development"].copy()
    dev["source"] = "phase3_development"

    cal = pd.read_csv(ROOT / "phase1/calendar_daily.csv", usecols=["date", "historical"])
    cal["weekday"] = pd.to_datetime(cal.date).dt.weekday
    legacy_dates = (
        "inputs/excluded_dates.csv"
        if (ROOT / "inputs/excluded_dates.csv").is_file()
        else "results/optimization/sampled_calendar_dates.csv"
    )
    used = set()
    for rel in (
        "phase2/results/dates.csv",
        legacy_dates,
        "phase3/results/dates.csv",
        "phase4/results/dates.csv",
    ):
        used.update(pd.read_csv(ROOT / rel).date)

    avail = cal[cal.historical & (cal.date >= CFG["cutoff"]) & ~cal.date.isin(used)]
    rng = np.random.default_rng(EVAL_SEED)
    eval_rows = []
    for w, week in avail.groupby("weekday"):
        ensure(len(week) >= CFG["validation_per_weekday"], f"Insufficient unused dates for weekday {w}")
        chosen = rng.choice(week.index, CFG["validation_per_weekday"], replace=False)
        for i in chosen:
            eval_rows.append(dict(
                split="evaluation",
                date=week.loc[i, "date"],
                weekday=int(w),
                calendar_index=int(i),
                reps=CFG["val_reps"],
                seed=EVAL_SEED,
                source="new_frozen_holdout_2025",
            ))
    ev = pd.DataFrame(eval_rows).sort_values("date").reset_index(drop=True)
    combined = pd.concat([dev, ev], ignore_index=True)
    ensure(combined.date.nunique() == len(combined), "Duplicate dates across splits")
    ensure(dev.date.max() < ev.date.min(), "Temporal overlap between dev and evaluation")
    ensure(not (set(ev.date) & used), "Evaluation date leaked from prior phases")
    return combined


def load_training_cells():
    """Exact Phase 3 training cells from 2022-2024 appointments (no leakage)."""
    cols = ["appointment_date", "status", "appointment_time", "check_in_time"]
    data = pd.read_csv(ROOT / "appointments.csv", usecols=cols)
    data = data[data.status.isin(["attended", "did not attend"])]
    train = data[
        (data.appointment_date < CFG["cutoff"])
        & (data.appointment_date >= CFG["development_start"])
    ].copy()
    train["seconds"] = pd.to_timedelta(train.appointment_time).dt.total_seconds()
    train["period"] = np.searchsorted([12 * 3600, 15 * 3600], train.seconds, side="right")
    train["weekday"] = pd.to_datetime(train.appointment_date).dt.weekday
    train["offset"] = pd.to_timedelta(train.check_in_time).dt.total_seconds() - train.seconds
    cells = {}
    for (w, k), part in train.groupby(["weekday", "period"]):
        values = part.loc[part.status == "attended", "offset"]
        ensure(values.notna().all(), "Missing check-in")
        counts = values.value_counts().sort_index()
        cells[w, k] = len(values) / len(part), ex.lookup(list(counts.items()))
    ensure(len(cells) == 15, "Missing weekday/period cell")
    daily = pd.read_csv(ROOT / "phase1/calendar_daily.csv")
    mean_attended = float(daily.loc[daily.historical, "attended"].mean())
    return data, cells, mean_attended


def scenario_groups(dates: pd.DataFrame, split: str, scenario: str, data, cells, mean_attended: float):
    """Build CRN patient panels for a split and demand scenario."""
    sub = dates[dates.split == split]
    seed = p3.SEED if split == "development" else EVAL_SEED
    groups = []
    with patch.object(ex, "CELLS", cells), patch.object(ex, "SEED", seed):
        for row in sub.itertuples():
            part = data[data.appointment_date == row.date]
            times = np.sort(pd.to_timedelta(part.appointment_time).dt.total_seconds().to_numpy() / 60.0 - 480.0)
            ensure(len(times) > 0 and np.all(np.diff(times) > 0), "Invalid booking calendar")
            roster = (row.calendar_index, row.date, row.weekday, times, None, mean_attended)
            groups.append([ex.cohort(roster, k, scenario=scenario) for k in range(int(row.reps))])
    return groups


# ---------------------------------------------------------------------------
# 4. Controlled Method A vs Method B Experiment
# ---------------------------------------------------------------------------

def run_pipeline(initial_d: np.ndarray, label: str, executor) -> dict:
    """Run fresh MILP + SimPy feedback pipeline starting from initial_d under CRN."""
    planner = Planner()
    bank = p3.Bank(executor)
    hist, trials = [], []
    t0 = perf_counter()
    init_roster = bank.submit(planner.solve(initial_d, f"{label}_init"))
    ensure(init_roster is not None, f"Initial MILP infeasible for {label}")
    init_metrics = bank.point(init_roster)
    chosen, chosen_d = p3.feedback(initial_d.copy(), planner, bank, label, range(3), hist, trials)
    elapsed = perf_counter() - t0

    # If no feasible roster found in 8 iterations, fall back to best-SLA visited roster for inspection.
    feasible_found = chosen is not None
    if chosen is None:
        visited = [s for s in bank.jobs if s is not None]
        chosen = min(visited, key=lambda s: (bank.point(s)["sla"], bank.point(s)["p95"], bank.point(s)["cost"]))
        chosen_d = coverage(chosen)
    final_metrics = bank.point(chosen)

    first_sla_iter = next((h["iteration"] for h in hist if h.get("feasible")), None)
    milp_solves = len(planner.log)
    milp_seconds = float(sum(r.get("seconds", 0.0) for r in planner.log))
    simpy_evals = len(bank.jobs)

    return dict(
        label=label,
        initial_d=initial_d.copy(),
        init_roster=init_roster,
        init_metrics=init_metrics,
        final_roster=chosen,
        final_d=chosen_d.copy(),
        final_metrics=final_metrics,
        feasible_found=feasible_found,
        first_sla_iter=first_sla_iter,
        iterations=len(hist),
        stop_reason=hist[-1].get("stop", "") if hist else "",
        milp_solves=milp_solves,
        milp_seconds=milp_seconds,
        simpy_evals=simpy_evals,
        wall_seconds=elapsed,
        history=hist,
        trials=trials,
    )


def run_comparison() -> dict:
    """Execute controlled Method A vs Method B comparison on dev and frozen holdout dates."""
    dates = build_dates()
    write_csv("dates", dates)
    data, cells, mean_attended = load_training_cells()

    profile_rows = []
    pointwise_rows = []
    conservation_rows = []
    dev_rows = []
    hist_rows = []
    freeze_payload = dict(
        eval_seed=EVAL_SEED,
        dev_seed=p3.SEED,
        scenarios={},
    )

    for scen in SCENARIOS:
        print(f"=== Development: {scen} ===", flush=True)
        dev_groups = scenario_groups(dates, "development", scen, data, cells, mean_attended)

        d_a, load_a = phase3_workload(dev_groups)
        d_b, load_b = offered_load(dev_groups)

        # Record workload conservation & post-close residual work
        for j, role in enumerate(ROLES):
            open_min = float(load_b["work_minutes"][j].sum())
            post_min = float(load_b["postclose_work"][j])
            tot_min = float(load_b["total_service"][j])
            conservation_rows.append(dict(
                scenario=scen, role=role,
                open_work_min=open_min, postclose_work_min=post_min,
                total_service_min=tot_min,
                abs_conservation_error=abs(open_min + post_min - tot_min),
                max_path_conservation_error=load_b["conservation_max_error"],
                method_a_total_work_min=float(load_a["work"][j].sum()),
                method_a_postclose_folded_min=float(load_a["postclose_work"][j].sum()),
            ))
            for k in range(N_SLOTS):
                profile_rows.append(dict(
                    scenario=scen, role=role, slot=k, time=clock(k * 30),
                    arrivals_a=float(load_a["arrivals"][j, k]),
                    arrivals_b=float(load_b["arrivals"][j, k]),
                    work_min_a=float(load_a["work"][j, k]),
                    carry_min_a=float(load_a["carry"][j, k]),
                    load_equiv_a=float((load_a["work"][j, k] + load_a["carry"][j, k]) / 30.0),
                    work_min_b=float(load_b["work_minutes"][j, k]),
                    m_interval_b=float(load_b["m_interval"][j, k]),
                    d_a=int(d_a[j, k]),
                    d_b=int(d_b[j, k]),
                    d_diff=int(d_b[j, k] - d_a[j, k]),
                ))
            for t, m_val, v_val in zip(load_b["grid"], load_b["m_pointwise"][j], load_b["var_pointwise"][j]):
                pointwise_rows.append(dict(
                    scenario=scen, role=role, minute=float(t),
                    m_pointwise=float(m_val), var_pointwise=float(v_val),
                    dispersion_ratio=float(v_val / m_val) if m_val > 1e-9 else np.nan,
                ))

        with ProcessPoolExecutor(CFG["workers"], initializer=p3.init_worker, initargs=(dev_groups,)) as executor:
            res_a = run_pipeline(d_a, f"{scen}_MethodA", executor)
            res_b = run_pipeline(d_b, f"{scen}_MethodB", executor)

        for method, res in (("MethodA_Original", res_a), ("MethodB_InfiniteServer", res_b)):
            im = res["init_metrics"]
            fm = res["final_metrics"]
            dev_rows.append(dict(
                scenario=scen, method=method,
                init_reg_slots=int(res["initial_d"][0].sum()),
                init_vit_slots=int(res["initial_d"][1].sum()),
                init_doc_slots=int(res["initial_d"][2].sum()),
                init_d_doc=" ".join(map(str, res["initial_d"][2])),
                init_d_vit=" ".join(map(str, res["initial_d"][1])),
                init_doc_hours=im["doc_hours"],
                init_scheduled_cost=im["regular"],
                init_total_cost=im["cost"],
                init_mean_wait=im["mean"],
                init_p95=im["p95"],
                init_sla=im["sla"],
                init_feasible=im["feasible"],
                first_sla_iter=res["first_sla_iter"],
                iterations=res["iterations"],
                stop_reason=res["stop_reason"],
                milp_solves=res["milp_solves"],
                milp_seconds=res["milp_seconds"],
                simpy_evals=res["simpy_evals"],
                wall_seconds=res["wall_seconds"],
                final_doc_hours=fm["doc_hours"],
                final_scheduled_cost=fm["regular"],
                final_total_cost=fm["cost"],
                final_mean_wait=fm["mean"],
                final_p95=fm["p95"],
                final_sla=fm["sla"],
                final_feasible=fm["feasible"],
                same_final_roster=(res_a["final_roster"] == res_b["final_roster"]),
                same_init_roster=(res_a["init_roster"] == res_b["init_roster"]),
            ))
            for h in res["history"]:
                hist_rows.append(dict(scenario=scen, method=method, **h))

        freeze_payload["scenarios"][scen] = dict(
            d_a=d_a.tolist(),
            d_b=d_b.tolist(),
            rosters=dict(
                init_A=p3.encode(res_a["init_roster"]),
                init_B=p3.encode(res_b["init_roster"]),
                final_A=p3.encode(res_a["final_roster"]),
                final_B=p3.encode(res_b["final_roster"]),
            ),
            same_init_roster=(res_a["init_roster"] == res_b["init_roster"]),
            same_final_roster=(res_a["final_roster"] == res_b["final_roster"]),
        )
        print(
            f"  {scen}: init doc_h A={res_a['init_metrics']['doc_hours']:.1f} vs B={res_b['init_metrics']['doc_hours']:.1f} | "
            f"MILP A={res_a['milp_solves']} vs B={res_b['milp_solves']} | "
            f"SimPy A={res_a['simpy_evals']} vs B={res_b['simpy_evals']} | "
            f"final cost A={res_a['final_metrics']['cost']:.2f} vs B={res_b['final_metrics']['cost']:.2f} | "
            f"same_final={res_a['final_roster'] == res_b['final_roster']}",
            flush=True,
        )

    write_csv("offered_load_profile", profile_rows)
    write_csv("pointwise_offered_load", pointwise_rows)
    write_csv("conservation_audit", conservation_rows)
    write_csv("development_comparison", dev_rows)
    write_csv("iteration_histories", hist_rows)

    freeze_path = OUT / "freeze.json"
    freeze_path.write_text(json.dumps(freeze_payload, indent=2), encoding="utf-8")

    # -----------------------------------------------------------------------
    # Independent Frozen Holdout Evaluation (50 unused 2025 dates x 30 reps)
    # -----------------------------------------------------------------------
    eval_dates = dates[dates.split == "evaluation"].date.tolist()
    rng_boot = np.random.default_rng([EVAL_SEED, 4000])
    weights = rng_boot.multinomial(len(eval_dates), np.ones(len(eval_dates)) / len(eval_dates), size=CFG["bootstrap"])

    holdout_rows = []
    paired_rows = []
    for scen in SCENARIOS:
        print(f"=== Frozen Holdout Evaluation: {scen} ===", flush=True)
        eval_groups = scenario_groups(dates, "evaluation", scen, data, cells, mean_attended)
        rosters = {k: p3.decode(v) for k, v in freeze_payload["scenarios"][scen]["rosters"].items()}
        for name, s in rosters.items():
            verify(s, np.ones((3, 20), int), pool())

        with ProcessPoolExecutor(CFG["workers"], initializer=p3.init_worker, initargs=(eval_groups,)) as executor:
            bank = p3.Bank(executor)
            for s in rosters.values():
                bank.submit(s)
            boot_samples = {}
            points = {}
            for name, s in rosters.items():
                res = bank.get(s)
                points[name] = bank.point(s)
                if s not in boot_samples:
                    boot_samples[s] = p3.bootstrap(s, res, weights)
            # Verify CRN throughput invariance
            ensure(len({(p["n"], p["throughput"]) for p in points.values()}) == 1, "CRN mismatch on holdout")

            for name, s in rosters.items():
                p = points[name]
                bs = boot_samples[s]
                sla_u95 = float(np.quantile(bs["sla"], 0.95))
                p95_u95 = float(np.quantile(bs["p95"], 0.95))
                holdout_rows.append(dict(
                    scenario=scen, stage=name.split("_")[0], method="MethodA_Original" if name.endswith("_A") else "MethodB_InfiniteServer",
                    tag=name, **p,
                    sla_upper95=sla_u95, p95_upper95=p95_u95,
                    sla_confident=bool(sla_u95 <= CFG["sla"]),
                    both_confident=bool(sla_u95 <= CFG["sla"] and p95_u95 <= CFG["p95_limit"]),
                ))

            # Paired B - A contrasts for both init and final
            for stage in ("init", "final"):
                sa, sb = rosters[f"{stage}_A"], rosters[f"{stage}_B"]
                pa, pb = points[f"{stage}_A"], points[f"{stage}_B"]
                ba, bb = boot_samples[sa], boot_samples[sb]
                for metric in ("cost", "mean", "p95", "sla", "overtime", "doc_hours"):
                    diff_draws = bb[metric] - ba[metric]
                    lo, hi = np.quantile(diff_draws, [0.025, 0.975])
                    paired_rows.append(dict(
                        scenario=scen, stage=stage, metric=metric,
                        method_a=pa[metric], method_b=pb[metric],
                        delta_b_minus_a=pb[metric] - pa[metric],
                        ci95_low=float(lo), ci95_high=float(hi),
                    ))

    write_csv("holdout_evaluation", holdout_rows)
    write_csv("holdout_paired", paired_rows)
    return dict(dev=pd.DataFrame(dev_rows), holdout=pd.DataFrame(holdout_rows), paired=pd.DataFrame(paired_rows))


# ---------------------------------------------------------------------------
# 5. Figures (Maximum 2 Core Figures, 300 DPI, English Labels)
# ---------------------------------------------------------------------------

def draw_figures() -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D

    FIG.mkdir(parents=True, exist_ok=True)
    NAVY, TEAL, GOLD, RED, GRAY, LIGHT = "#163450", "#007F80", "#E5A538", "#BD4B38", "#516C83", "#BDCFDF"
    PALETTE = ["#447CA6", TEAL, "#263E65"]
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "text.color": NAVY,
        "axes.labelcolor": GRAY,
        "axes.titleweight": "bold",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.color": GRAY,
        "ytick.color": GRAY,
        "legend.frameon": False,
    })

    profile = pd.read_csv(OUT / "offered_load_profile.csv")
    pointwise = pd.read_csv(OUT / "pointwise_offered_load.csv")
    cons = pd.read_csv(OUT / "conservation_audit.csv")
    dev = pd.read_csv(OUT / "development_comparison.csv")
    holdout = pd.read_csv(OUT / "holdout_evaluation.csv")

    # -----------------------------------------------------------------------
    # Figure 1: Time-Varying Infinite-Server Offered Load (D0 Baseline + D3 Peak Lag)
    # -----------------------------------------------------------------------
    fig, axes = plt.subplots(3, 2, figsize=(13.0, 8.8), gridspec_kw={"width_ratios": [1.05, 1.05]})
    fig.subplots_adjust(top=0.84, bottom=0.09, left=0.075, right=0.96, hspace=0.42, wspace=0.22)
    fig.text(0.045, 0.955, "QUEUEING-THEORETIC ENHANCEMENT   /   M_t/G/inf OFFERED LOAD", color=TEAL, fontsize=9.5, weight="bold")
    fig.text(0.045, 0.910, "Time-Varying Infinite-Server Offered Load Across Three Tandem Nodes", color=NAVY, fontsize=17.5, weight="bold")
    fig.text(0.045, 0.875, "Left: Normal demand (D0). Right: Morning peak (D3). Uncongested downstream propagation shifts workload peaks from Registration -> Vitals -> Doctor.", color=GRAY, fontsize=9.8)

    edges_h = np.arange(8.0, 18.01, 0.5)
    centers_h = edges_h[:-1] + 0.25

    for col_idx, (scen, col_title) in enumerate([("D0", "Normal Demand (D0)"), ("D3", "Morning Peak Concentration (D3)")]):
        p_s = profile[profile.scenario == scen]
        pt_s = pointwise[pointwise.scenario == scen]
        c_s = cons[cons.scenario == scen].set_index("role")
        for row_idx, role in enumerate(ROLES):
            ax = axes[row_idx, col_idx]
            pr = p_s[p_s.role == role].sort_values("slot")
            ptr = pt_s[pt_s.role == role].sort_values("minute")
            open_ptr = ptr[ptr.minute <= 600.0]

            # Bar: 30-min arrival rate (patients per 30 min) on faint secondary scale or normalized?
            # Keep single clean headcount axis + twin axis for arrivals/30 min!
            ax2 = ax.twinx()
            ax2.spines["top"].set_visible(False)
            ax2.spines["left"].set_visible(False)
            ax2.spines["right"].set_color("#CFD9E2")
            ax2.bar(centers_h, pr.arrivals_b.to_numpy(), width=0.40, color="#DCE7F0", alpha=0.75, zorder=1, label="Arrivals / 30 min")
            arr_max = max(float(pr.arrivals_b.max()) * 1.35, 3.0)
            ax2.set_ylim(0, arr_max)
            ax2.tick_params(axis="y", colors="#7D93A6", labelsize=8.5)
            if col_idx == 1:
                ax2.set_ylabel("Arrivals / 30 min", color="#7D93A6", fontsize=8.5)
            else:
                ax2.set_yticklabels([])
                ax2.tick_params(axis="y", length=0)

            ax.set_zorder(ax2.get_zorder() + 1)
            ax.patch.set_visible(False)
            ax.grid(axis="y", color="#E3E9EE", linewidth=0.65, zorder=0)

            # Pointwise m(t), 30-min interval average m_bar, recommended capacity d_IS
            t_hours = 8.0 + open_ptr.minute.to_numpy() / 60.0
            m_pt = open_ptr.m_pointwise.to_numpy()
            ax.plot(t_hours, m_pt, color=PALETTE[row_idx], lw=2.0, label="Pointwise m(t)", zorder=4)
            ax.step(edges_h, np.r_[pr.m_interval_b.to_numpy(), pr.m_interval_b.to_numpy()[-1]],
                    where="post", color=GOLD, lw=1.6, ls="--", label="30-min avg offered load", zorder=3)
            ax.step(edges_h, np.r_[pr.d_b.to_numpy(), pr.d_b.to_numpy()[-1]],
                    where="post", color=RED, lw=2.1, label="Recommended capacity d[r,t]", zorder=5)

            # Annotate peak time (downstream lag!)
            pk_idx = int(np.argmax(m_pt))
            pk_min = float(open_ptr.minute.to_numpy()[pk_idx])
            pk_val = float(m_pt[pk_idx])
            pk_h = 8.0 + pk_min / 60.0
            ax.scatter([pk_h], [pk_val], color=NAVY, s=26, zorder=6)
            ymax = max(float(pr.d_b.max()) + 0.75, pk_val + 0.85, 1.55)
            if pk_h < 10.5:
                tx, ha = pk_h + 0.45, "left"
            elif pk_h > 14.5:
                tx, ha = pk_h - 0.55, "right"
            else:
                tx, ha = pk_h + 0.35, "left"
            ty = min(pk_val + 0.28, ymax - 0.22)
            if scen == "D0" and role == "doctor":
                tx, ty, ha = 14.8, 1.45, "right"
            ax.annotate(
                f"Peak {clock(int(round(pk_min)))} ({pk_val:.2f})",
                xy=(pk_h, pk_val),
                xytext=(tx, ty),
                ha=ha, va="center",
                fontsize=8.2, weight="bold", color=NAVY,
                bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="#DFE6EB", alpha=0.92),
                arrowprops=dict(arrowstyle="-", color=GRAY, lw=0.8),
                zorder=7,
            )

            post_min = float(c_s.loc[role, "postclose_work_min"])
            ax.text(0.985, 0.93, f"Post-18:00: {post_min:.1f} min", transform=ax.transAxes,
                    ha="right", va="top", fontsize=7.8, color=GRAY,
                    bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#DFE6EB", alpha=0.92), zorder=7)

            ax.set_xlim(8.0, 18.0)
            ax.set_xticks(range(8, 19, 2))
            ax.set_xticklabels([f"{h:02d}:00" for h in range(8, 19, 2)])
            ax.set_ylim(0, ymax)
            if col_idx == 0:
                ax.set_ylabel("In-service / Staff", fontsize=9)
            title_txt = f"{role.title()}  —  {col_title}" if row_idx == 0 else role.title()
            ax.set_title(title_txt, loc="left", fontsize=10.5, color=NAVY, pad=6)

    handles = [
        Patch(facecolor="#DCE7F0", label="Uncongested arrivals / 30 min (right axis)"),
        Line2D([0], [0], color=PALETTE[2], lw=2.0, label="Pointwise expected occupancy m(t)"),
        Line2D([0], [0], color=GOLD, lw=1.6, ls="--", label="30-min interval-average offered load"),
        Line2D([0], [0], color=RED, lw=2.1, label="Recommended capacity d[r,t] = ceil(m / 0.85)"),
    ]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.015), ncol=4, fontsize=9)
    fig.savefig(FIG / "fig1_offered_load.png", dpi=300, facecolor="white")
    plt.close(fig)

    # -----------------------------------------------------------------------
    # Figure 2: Capacity Estimation Comparison (Original Phase 3 vs Infinite-Server)
    # -----------------------------------------------------------------------
    fig, axes = plt.subplots(2, 2, figsize=(12.6, 8.4))
    fig.subplots_adjust(top=0.80, bottom=0.10, left=0.075, right=0.96, hspace=0.42, wspace=0.24)
    fig.text(0.045, 0.955, "CONTROLLED EXPERIMENT   /   METHOD A (ORIGINAL PHASE 3) VS. METHOD B (M_t/G/inf)", color=TEAL, fontsize=9.5, weight="bold")
    fig.text(0.045, 0.910, "Initial Capacity Differences, Optimization Efficiency, and Holdout Outcomes", color=NAVY, fontsize=17.5, weight="bold")
    fig.text(0.045, 0.870, "Common Random Numbers across 40 dev dates (480 days) and 50 newly frozen 2025 holdout dates (1,500 days). Only workload estimation changes.", color=GRAY, fontsize=9.8)

    # Panel A: Initial Doctor Capacity Difference Heatmap (Method B - Method A)
    ax = axes[0, 0]
    diff_mat = np.zeros((3, N_SLOTS), dtype=int)
    for idx, scen in enumerate(SCENARIOS):
        sub = profile[(profile.scenario == scen) & (profile.role == "doctor")].sort_values("slot")
        diff_mat[idx] = sub.d_diff.to_numpy()
    im = ax.imshow(diff_mat, cmap="RdBu", vmin=-1.5, vmax=1.5, aspect="auto")
    ax.set_yticks(range(3))
    ax.set_yticklabels(["D0\nNormal", "D1\n+30%", "D3\nAM Peak"], fontsize=9)
    ax.set_xticks(range(0, 20, 2))
    ax.set_xticklabels([clock(k * 30) for k in range(0, 20, 2)], fontsize=8, rotation=35, ha="right")
    for (r, c), v in np.ndenumerate(diff_mat):
        if v != 0:
            ax.text(c, r, f"{v:+d}", ha="center", va="center", color="white", weight="bold", fontsize=9.5)
        else:
            ax.text(c, r, "0", ha="center", va="center", color="#8FA2B2", fontsize=8)
    ax.set_title("A. Initial Doctor Demand Shift (Method B − Method A)", loc="left", fontsize=10.5, pad=8)
    ax.set_xlabel("Half-hour slot start (D3 Vitals also −1 at 08:00)", fontsize=8.5)

    # Helper for grouped bar panels
    x = np.arange(len(SCENARIOS))
    w = 0.34
    dev_a = dev[dev.method == "MethodA_Original"].set_index("scenario").loc[list(SCENARIOS)]
    dev_b = dev[dev.method == "MethodB_InfiniteServer"].set_index("scenario").loc[list(SCENARIOS)]
    hi_a = holdout[(holdout.stage == "init") & (holdout.method == "MethodA_Original")].set_index("scenario").loc[list(SCENARIOS)]
    hi_b = holdout[(holdout.stage == "init") & (holdout.method == "MethodB_InfiniteServer")].set_index("scenario").loc[list(SCENARIOS)]
    hf_a = holdout[(holdout.stage == "final") & (holdout.method == "MethodA_Original")].set_index("scenario").loc[list(SCENARIOS)]
    hf_b = holdout[(holdout.stage == "final") & (holdout.method == "MethodB_InfiniteServer")].set_index("scenario").loc[list(SCENARIOS)]

    # Panel B: Initial Scheduled Doctor Hours & Holdout Initial SLA
    ax = axes[0, 1]
    b1 = ax.bar(x - w / 2, hi_a.doc_hours.to_numpy(), width=w, color="#6C899F", label="Method A (Original)")
    b2 = ax.bar(x + w / 2, hi_b.doc_hours.to_numpy(), width=w, color=TEAL, label="Method B (Infinite-Server)")
    for bars, slas in ((b1, hi_a.sla.to_numpy() * 100), (b2, hi_b.sla.to_numpy() * 100)):
        for bar, sla in zip(bars, slas):
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 0.35, f"{h:.1f}h\n({sla:.1f}%)",
                    ha="center", va="bottom", fontsize=8.2, color=NAVY)
    ax.set_xticks(x)
    ax.set_xticklabels(["D0 Normal", "D1 +30%", "D3 AM Peak"])
    ax.set_ylim(0, max(hi_a.doc_hours.max(), hi_b.doc_hours.max()) * 1.42)
    ax.set_ylabel("Initial planned doctor hours")
    ax.grid(axis="y", color="#E3E9EE", lw=0.65)
    ax.set_axisbelow(True)
    ax.set_title("B. Initial Doctor Hours (and Holdout Wait >30m %)", loc="left", fontsize=10.5, pad=8)
    ax.legend(loc="upper center", ncol=2, fontsize=8.5)

    # Panel C: Optimization Computational Effort (MILP Solves & SimPy Evaluations)
    ax = axes[1, 0]
    w4 = 0.19
    p1 = ax.bar(x - 1.5 * w4, dev_a.milp_solves.to_numpy(), width=w4, color="#6C899F", label="Method A · MILP solves")
    p2 = ax.bar(x - 0.5 * w4, dev_b.milp_solves.to_numpy(), width=w4, color=TEAL, label="Method B · MILP solves")
    p3 = ax.bar(x + 0.5 * w4, dev_a.simpy_evals.to_numpy(), width=w4, color="#B3C6D6", edgecolor="#6C899F", hatch="//", label="Method A · SimPy evals")
    p4 = ax.bar(x + 1.5 * w4, dev_b.simpy_evals.to_numpy(), width=w4, color="#8ED0CC", edgecolor=TEAL, hatch="//", label="Method B · SimPy evals")
    for bars in (p1, p2, p3, p4):
        for bar in bars:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 1.2, f"{int(h)}", ha="center", va="bottom", fontsize=8, color=NAVY)
    for i, scen in enumerate(SCENARIOS):
        ax.text(i, -max(dev_a.milp_solves.max(), dev_b.milp_solves.max()) * 0.16,
                f"Iters: A={int(dev_a.loc[scen,'iterations'])}, B={int(dev_b.loc[scen,'iterations'])}",
                ha="center", va="top", fontsize=8, color=GRAY)
    ax.set_xticks(x)
    ax.set_xticklabels(["D0 Normal", "D1 +30%", "D3 AM Peak"])
    ax.set_ylim(0, max(dev_a.milp_solves.max(), dev_b.milp_solves.max(), dev_a.simpy_evals.max(), dev_b.simpy_evals.max()) * 1.28)
    ax.set_ylabel("Count (Development search)")
    ax.grid(axis="y", color="#E3E9EE", lw=0.65)
    ax.set_axisbelow(True)
    ax.set_title("C. Optimization Effort: MILP Solves & SimPy Evaluations", loc="left", fontsize=10.5, pad=8)
    ax.legend(loc="upper right", ncol=2, fontsize=7.8)

    # Panel D: Final Holdout Operating Cost & SLA (>30 min %)
    ax = axes[1, 1]
    c1 = ax.bar(x - w / 2, hf_a.cost.to_numpy(), width=w, color="#6C899F", label="Method A · Final cost")
    c2 = ax.bar(x + w / 2, hf_b.cost.to_numpy(), width=w, color=TEAL, label="Method B · Final cost")
    for bars, slas in ((c1, hf_a.sla.to_numpy() * 100), (c2, hf_b.sla.to_numpy() * 100)):
        for bar, sla in zip(bars, slas):
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 1.5, f"{h:.2f}\n({sla:.1f}%)",
                    ha="center", va="bottom", fontsize=8.2, color=NAVY)
    ax.set_xticks(x)
    ax.set_xticklabels(["D0 Normal", "D1 +30%", "D3 AM Peak"])
    ax.set_ylim(0, max(hf_a.cost.max(), hf_b.cost.max()) * 1.28)
    ax.set_ylabel("Daily expected labor cost (units)")
    ax.grid(axis="y", color="#E3E9EE", lw=0.65)
    ax.set_axisbelow(True)
    ax.set_title("D. Final Holdout Cost (and Final Wait >30m %)", loc="left", fontsize=10.5, pad=8)
    ax.legend(loc="upper left", fontsize=8.5)

    fig.savefig(FIG / "fig2_method_comparison.png", dpi=300, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["theory", "compare", "figures", "all"], nargs="?", default="all")
    stage = parser.parse_args().stage
    if stage in ("theory", "all"):
        _, summary = verify_analytical()
        print("\n=== Analytical Verification ===")
        print(summary.to_string(index=False))
    if stage in ("compare", "all"):
        res = run_comparison()
        print("\n=== Development Comparison ===")
        cols = ["scenario", "method", "init_doc_hours", "init_total_cost", "init_sla",
                "first_sla_iter", "iterations", "milp_solves", "simpy_evals",
                "final_doc_hours", "final_total_cost", "final_sla", "same_final_roster"]
        print(res["dev"][cols].to_string(index=False))
        print("\n=== Frozen Holdout Evaluation ===")
        hcols = ["scenario", "tag", "doc_hours", "cost", "mean", "p95", "sla", "sla_upper95", "feasible"]
        print(res["holdout"][hcols].to_string(index=False))
    if stage in ("figures", "all"):
        draw_figures()
        print("Figures saved to", FIG)


if __name__ == "__main__":
    main()
