"""Run reproducible appointment-driven and benchmark SimPy experiments."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import file_digest
from importlib import import_module
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

engine = import_module("05_build_queue_simulator")
ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "simulation"
FIGURES = ROOT / "results" / "figures"
REPORTS = ROOT / "reports"
SEED = 20261204
PRIMARY = "appointment_independent_synthetic"
FIXED = [f"Fixed_{n}" for n in range(1, 5)]
ORIGINAL = ["Baseline_1doctor", "Two_doctors_all_day", *[f"Support_{h:02d}_{h+2:02d}" for h in range(8, 17)]]
POLICIES = [*FIXED, *ORIGINAL]
REINFORCEMENTS = ORIGINAL[2:]
# Full staffing robustness applies to the primary and one-factor source/arrival sensitivities.
SCENARIOS = {
    PRIMARY: ("independent", "synthetic", "source", POLICIES),
    "appointment_day_block_synthetic": ("day_block", "synthetic", "source", POLICIES),
    "appointment_hangu_empirical": ("independent", "hangu_empirical", "source", POLICIES),
    "appointment_hangu_lognormal": ("independent", "hangu_lognormal", "source", POLICIES),
    "appointment_hangu_empirical_mean_matched": ("independent", "hangu_empirical", "mean_matched", ["Fixed_3"]),
    "appointment_hangu_lognormal_mean_matched": ("independent", "hangu_lognormal", "mean_matched", ["Fixed_3"]),
    "homogeneous_poisson_empirical": ("homogeneous", "synthetic", "source", POLICIES),
    "nhpp_empirical": ("nhpp", "synthetic", "source", POLICIES),
}
NAMES = ["model_days", "scheduled", "attended", "cancelled", "no_show", "unresolved", "service_excluded",
         "service_imputed", "completed", "perceived_mean", "perceived_median", "perceived_p90", "perceived_p95",
         "perceived_over30_pct", "operational_mean", "operational_median", "operational_p90", "operational_p95",
         "operational_over30_pct", "max_queue", "max_preopening", "utilization_pct",
         "planned_idle_hours", "total_idle_hours", "overtime_service_hours", "staff_extension_hours",
         "planned_staff_hours", "total_staff_hours"]
STATE = {}


def integrity_paths():
    lists = [ROOT.glob("*.csv"), ROOT.glob("*.py"), ROOT.glob("results/processed/*.parquet"),
             ROOT.glob("results/eda/*.csv"), ROOT.glob("*_results/*.csv"), ROOT.glob("*_comparison/*.csv")]
    return [path for paths in lists for path in paths]


def hashes(paths):
    result = {}
    for path in paths:
        with path.open("rb") as stream:
            result[path] = file_digest(stream, "sha256").hexdigest()
    return result


def minute(series):
    return series.dt.hour * 60 + series.dt.minute + series.dt.second / 60


def period(minutes):
    return np.searchsorted([720, 900], minutes, side="right")


def initialize():
    a = pd.read_parquet(ROOT / "results/processed/clean_appointments.parquet")
    a = a.loc[a.historical & a.slot_matches].copy()
    a["appointment_day"] = pd.to_datetime(a.appointment_day)
    a["minute"] = minute(a.scheduled_at)
    a["period_index"] = period(a["minute"])
    slots = pd.read_csv(ROOT / "slots.csv", parse_dates=["appointment_date"])
    slots = slots.loc[slots.appointment_date.lt("2025-12-01")].copy()
    slots["minute"] = minute(pd.to_datetime(slots.appointment_date.astype(str) + " " + slots.appointment_time))
    calendar = slots.groupby("appointment_date").minute.agg(["min", "max"]).sort_index()
    hist = {}
    for date, slab in a.groupby("appointment_day", sort=True):
        g = slab.sort_values("appointment_id")
        state = g.outcome.map({"attended": 0, "cancelled": 1, "no_show": 2}).fillna(3).to_numpy(int)
        hist[date] = (g.appointment_id.to_numpy(str), state, g.minute.to_numpy(float),
                      g.arrival_offset_min.to_numpy(float), g.synthetic_duration_min.where(g.valid_service_sample).to_numpy(float))
    for date in calendar.index.difference(hist):
        hist[date] = (np.array([], dtype=str), np.array([], dtype=int), *[np.array([]) for _ in range(3)])
    days_by_weekday = {w: [d for d in calendar.index if d.dayofweek == w] for w in range(5)}
    assert sum(map(len, days_by_weekday.values())) == len(calendar)
    dates = sorted(date for pool in days_by_weekday.values()
                   for date in [pool[i] for i in np.linspace(0, len(pool) - 1, 7).round().astype(int)[1:-1]])
    assert len(set(dates)) == 25
    pools, period_pools = {}, {}
    for (w, p), g in a.groupby([a.appointment_day.dt.dayofweek, "period_index"], observed=True):
        n = g.outcome.value_counts()
        c, attended, missed = (int(n.get(x, 0)) for x in ("cancelled", "attended", "no_show"))
        pools[w, p] = (c / (c + attended + missed), attended / (attended + missed),
                       g.arrival_offset_min.dropna().to_numpy())
    for p, g in a.groupby("period_index", observed=True):
        period_pools[p] = g.arrival_offset_min.dropna().to_numpy()
    independent = {}
    for date in dates:
        ids, original, schedule, _, _ = hist[date]
        periods = period(schedule)
        parameters = [(np.flatnonzero((periods == p) & (original != 3)), *pools[date.dayofweek, p],
                       period_pools[p]) for p in sorted(set(periods))]
        independent[date] = ids, original, schedule, parameters
    samples = pd.read_parquet(ROOT / "results/processed/service_time_samples.parquet")
    synthetic = np.sort(samples.loc[samples.source.eq("synthetic_appointment"), "duration_min"].to_numpy())
    hangu = np.sort(samples.loc[samples.source.eq("hangu_consultation"), "duration_min"].to_numpy())
    fit = pd.read_csv(ROOT / "results/eda/service_distribution_comparison.csv")
    row = fit.loc[fit.source.eq("hangu_consultation") & fit.distribution.eq("Lognormal")].iloc[0]
    shape, zero, scale = map(float, row.parameters_scipy_order.split(","))
    assert zero == 0
    # Retain the Phase 2 training shape and normalize its source mean to the empirical Hangu mean.
    scale = hangu.mean() / np.exp(shape ** 2 / 2)
    arrivals = pd.read_parquet(ROOT / "results/processed/appointment_arrivals.parquet")
    legacy = arrivals.assign(weekday_idx=arrivals.appointment_day.dt.dayofweek)
    first_hour, end_hour = int(legacy.actual_arrival_hour.min()), int(legacy.actual_arrival_hour.max()) + 1
    rates = np.zeros((5, end_hour - first_hour))
    rates_by_cell = legacy.groupby(["weekday_idx", "actual_arrival_hour"]).size()
    for (w, hour), n in rates_by_cell.items():
        rates[int(w), int(hour) - first_hour] = n / len(days_by_weekday[w])
    homogeneous = len(legacy) / (len(calendar) * (end_hour - first_hour))
    assert a.outcome.eq("attended").sum() == len(legacy)
    assert ((a.outcome == "attended") & ~a.valid_service_sample).sum() == 14
    STATE.update(calendar=calendar, hist=hist, dates=dates, independent=independent, donors=days_by_weekday,
                 synthetic=synthetic, hangu=hangu, lognorm=(shape, scale), rates=rates, first_hour=first_hour,
                 homogeneous=homogeneous, hours=end_hour-first_hour,
                 shifts={(date, policy): engine.shifts_for(policy, row["min"], row["max"] + 15)
                         for date, row in calendar.iterrows() for policy in POLICIES})


def empirical(pool, u):
    return pool[np.minimum((u * len(pool)).astype(int), len(pool) - 1)]


def choose(service, comparison, u):
    target = STATE["synthetic"].mean()
    if service == "synthetic":
        return empirical(STATE["synthetic"], u)
    if service == "hangu_empirical":
        x = empirical(STATE["hangu"], u)
    else:
        shape, scale = STATE["lognorm"]
        x = scale * np.exp(shape * stats.norm.ppf(u.clip(1e-12, 1 - 1e-12)))
    return x * (target / STATE["hangu"].mean() if comparison == "mean_matched" else 1.)


def incidence(date, arrival_model, rng):
    opening = STATE["calendar"].at[date, "min"]
    if arrival_model == "independent":
        ids, original, schedule, parameters = STATE["independent"][date]
        outcomes = np.full(len(ids), 3, dtype=int)
        actual = np.full(len(ids), np.nan)
        for positions, cancel, show, pool, fallback in parameters:
            cancelled = rng.random(len(positions)) < cancel
            present = ~cancelled & (rng.random(len(positions)) < show)
            outcomes[positions] = np.where(cancelled, 1, np.where(present, 0, 2))
            attended = positions[present]
            actual[attended] = schedule[attended] + rng.choice(pool if len(pool) else fallback, len(attended))
        keep = outcomes == 0
    elif arrival_model == "day_block":
        pool = STATE["donors"][date.dayofweek]
        ids, outcomes, schedule, offsets, _ = STATE["hist"][pool[rng.integers(len(pool))]]
        keep = outcomes == 0
        actual = schedule + offsets
    else:
        w = date.dayofweek
        intensity = (np.full(STATE["hours"], STATE["homogeneous"]) if arrival_model == "homogeneous"
                     else STATE["rates"][w])
        n = rng.poisson(intensity)
        actual = (np.repeat(np.arange(len(n)) + STATE["first_hour"], n) + rng.random(n.sum())) * 60
        ids = np.arange(len(actual))
        assert len(ids) == len(actual)
        # These are benchmark arrivals with no appointment/outcome roster.
        return ids, actual - opening, (np.nan, len(ids), np.nan, np.nan, np.nan, 0, 0)
    counts = np.bincount(outcomes, minlength=4)
    assert counts.sum() == len(ids) and np.isfinite(actual[keep]).all()
    return ids[keep], actual[keep] - opening, (len(ids), *counts, 0, 0)


def historical(date, impute, rng):
    ids, outcomes, schedule, offsets, recorded = STATE["hist"][date]
    counts = np.bincount(outcomes, minlength=4)
    opening = STATE["calendar"].at[date, "min"]
    attended = outcomes == 0
    missing = attended & ~np.isfinite(recorded)
    excluded, imputed = (0, int(missing.sum())) if impute else (int(missing.sum()), 0)
    duration = recorded.copy()
    if impute:
        duration[missing] = rng.choice(STATE["synthetic"], imputed)
    use = attended & np.isfinite(duration)
    assert len(ids[use]) + excluded == counts[0]
    assert np.isfinite(offsets[attended]).all()
    return ids[use], schedule[use] + offsets[use] - opening, duration[use], (len(ids), *counts, excluded, imputed)


def reduce_session(days, policy):
    """Aggregate visits and clinician time over a set of independent finite sessions."""
    outcomes = np.zeros(7)
    resources = np.zeros(6)
    waiting, operational = [], []
    for date, ids, arrivals, durations, counts in days:
        values = engine.simulate_day(ids, arrivals, durations, STATE["shifts"][date, policy])
        outcomes += np.asarray(counts, dtype=float)
        waiting.append(values[0])
        operational.append(values[1])
        resources[:2] = np.maximum(resources[:2], values[2:4])
        resources[2:] += values[4:]
    waiting, operational = np.concatenate(waiting), np.concatenate(operational)
    assert len(waiting) + outcomes[5] == outcomes[1]
    if np.isfinite(outcomes[0]):
        assert outcomes[0] == outcomes[1:5].sum()
    maxq, maxearly, planned, busy, overtime, extension = resources
    def metrics(wait):
        return [float(wait.mean()), *np.percentile(wait, [50, 90, 95]), float((wait > 30).mean() * 100)] if len(wait) else [np.nan] * 5
    return dict(zip(NAMES, [len(days), *outcomes, len(waiting), *metrics(waiting), *metrics(operational),
                            maxq, maxearly, 100 * busy / planned, (planned - busy) / 60,
                            (planned + extension - busy - overtime) / 60, overtime / 60, extension / 60,
                            planned / 60, (planned + extension) / 60], strict=True))


def trial(index):
    seed = int(np.random.SeedSequence([SEED, index]).generate_state(1, dtype=np.uint64)[0])
    dates = STATE["dates"]
    records = []
    cohort_cache = {}
    for scenario, (mode, service, comparison, policies) in SCENARIOS.items():
        if mode not in cohort_cache:
            arrival_rng = np.random.default_rng(np.random.SeedSequence([seed, 0]))
            duration_rng = np.random.default_rng(np.random.SeedSequence([seed, 1]))
            cohort_cache[mode] = [(date, *incidence(date, mode, arrival_rng)) for date in dates]
            uniforms = [duration_rng.random(len(ids)) for _, ids, _, _ in cohort_cache[mode]]
            cohort_cache[mode] = list(zip(cohort_cache[mode], uniforms))
        days = [(date, ids, arr, choose(service, comparison, u), counts)
                for (date, ids, arr, counts), u in cohort_cache[mode]]
        for policy in policies:
            records.append(dict(scenario=scenario, policy=policy, replication=index, seed=str(seed),
                                arrival_model=mode, service_model=service, mean_comparison=comparison,
                                **reduce_session(days, policy)))
    return records


def replay():
    records = []
    all_dates = list(STATE["calendar"].index)
    for scenario, dates, impute, policies in [
        ("historical_replay_matched_complete_case", STATE["dates"], False, POLICIES),
        ("historical_replay_full_complete_case", all_dates, False, ["Fixed_3", "Baseline_1doctor", "Support_13_15"]),
        ("historical_replay_full_14_sampled_sensitivity", all_dates, True, ["Fixed_3"]),
    ]:
        rng = np.random.default_rng(SEED)
        days = [(date, *historical(date, impute, rng)) for date in dates]
        for policy in policies:
            records.append(dict(scenario=scenario, policy=policy, replication=0,
                                seed=str(SEED) if impute else "", arrival_model="observed_replay",
                                service_model="synthetic_sampled_for_14" if impute else "observed_positive",
                                mean_comparison="source", **reduce_session(days, policy)))
    assert records[-1]["service_imputed"] == 14 and records[-2]["service_excluded"] == 14
    return records


def summarize(raw):
    output = []
    for (scenario, policy), frame in raw.groupby(["scenario", "policy"], sort=False):
        row = dict(scenario=scenario, policy=policy, replications=len(frame),
                   **frame.iloc[0][["arrival_model", "service_model", "mean_comparison"]].to_dict())
        for name in NAMES:
            values = frame[name].dropna()
            row[name] = values.mean()
            if len(values) > 1:
                se = values.std(ddof=1) / np.sqrt(len(values))
                width = stats.t.ppf(.975, len(values) - 1) * se
            else:
                se = width = np.nan
            row.update({f"{name}_mcse": se, f"{name}_lower95": row[name] - width,
                        f"{name}_upper95": row[name] + width})
        output.append(row)
    return pd.DataFrame(output)


def staffing_deltas(raw, staffing):
    paired = raw.loc[raw.scenario.isin(SCENARIOS)]
    results = []
    for scenario, group in paired.groupby("scenario"):
        empty = group.loc[group.policy.eq("Baseline_1doctor")].set_index("replication")
        original = group.loc[group.policy.eq("Support_13_15")].set_index("replication")
        if empty.empty:
            continue
        for policy, frame in group.groupby("policy"):
            frame = frame.set_index("replication")
            record = dict(scenario=scenario, policy=policy)
            for benchmark, ref in [("one", empty), ("support13", original)]:
                for metric in ("perceived_mean", "operational_mean", "overtime_service_hours", "planned_staff_hours"):
                    delta = frame[metric] - ref[metric]
                    width = stats.t.ppf(.975, len(delta)-1) * delta.std(ddof=1) / np.sqrt(len(delta))
                    prefix = f"{metric}_delta_vs_{benchmark}"
                    record.update({prefix: delta.mean(), f"{prefix}_lower95": delta.mean()-width,
                                   f"{prefix}_upper95": delta.mean()+width})
            results.append(record)
    return staffing.merge(pd.DataFrame(results), on=["scenario", "policy"], how="left", validate="one_to_one")


def analytical():
    from math import factorial
    n = 3
    arrival = STATE["homogeneous"]
    rate = 60 / STATE["synthetic"].mean()
    load = arrival / rate
    rho = load / n
    if rho >= 1:
        wait_probability = delay = np.nan
    else:
        tail = load ** n / (factorial(n) * (1 - rho))
        wait_probability = tail / (sum(load ** k / factorial(k) for k in range(n)) + tail)
        delay = wait_probability / (n * rate - arrival) * 60
    return pd.DataFrame([dict(servers=n, arrival_rate_per_hour=arrival, service_rate_per_server_hour=rate,
                              utilization=rho, steady_state_wait_probability=wait_probability,
                              steady_state_mean_queue_wait_min=delay, steady_state_stable=rho < 1)])


def md(frame):
    def cell(x):
        return "—" if pd.isna(x) else f"{x:,.3f}" if isinstance(x, (float, np.floating)) else str(x)
    rows = [list(frame), ["---"] * len(frame.columns), *frame.itertuples(index=False, name=None)]
    return "\n".join("| " + " | ".join(map(cell, row)) + " |" for row in rows)


def write_outputs(raw, summary):
    view = ["scenario", "policy", "replications", "perceived_mean", "perceived_mean_lower95",
            "perceived_mean_upper95", "perceived_p95", "operational_mean", "utilization_pct",
            "overtime_service_hours", "planned_staff_hours"]
    for figure in ("phase3_staffing_wait.png", "phase3_service_distributions.png"):
        assert not (FIGURES / figure).exists()
    staffing = staffing_deltas(raw, summary)
    comparison = summary.loc[summary.policy.eq("Fixed_3")]
    dist = comparison.loc[comparison.arrival_model.eq("independent")].copy()
    means = {"synthetic":STATE["synthetic"].mean(), "hangu_empirical":STATE["hangu"].mean(),
             "hangu_lognormal":STATE["hangu"].mean()}
    dist["service_population_mean_min"] = [means["synthetic" if r.mean_comparison == "mean_matched" else r.service_model]
                                           for r in dist.itertuples()]
    benchmark = analytical()
    primary = staffing.loc[staffing.scenario.eq(PRIMARY)]
    fixed = primary.loc[primary.policy.isin(FIXED)]
    support = primary.loc[primary.policy.isin(REINFORCEMENTS)]
    winner = fixed.sort_values("perceived_mean").iloc[0]
    best = support.sort_values("perceived_mean").iloc[0]
    original = support.loc[support.policy.eq("Support_13_15")].iloc[0]
    primary_pairs = raw.loc[raw.scenario.eq(PRIMARY)].pivot(index="replication", columns="policy",
                                                            values="perceived_mean")
    extra_server = primary_pairs["Fixed_4"] - primary_pairs["Fixed_3"]
    width = stats.t.ppf(.975, len(extra_server)-1) * extra_server.sem()
    stable = staffing.loc[staffing.policy.isin(REINFORCEMENTS) & staffing.scenario.isin(SCENARIOS)].copy()
    winners = stable.sort_values("perceived_mean").groupby("scenario", sort=False).head(1)
    paired_cols = ["scenario", "policy", "perceived_mean_delta_vs_support13", "perceived_mean_delta_vs_support13_lower95",
                   "perceived_mean_delta_vs_support13_upper95"]
    original_robust = stable.loc[stable.policy.eq("Support_13_15")]
    matched = comparison.loc[comparison.scenario.eq("historical_replay_matched_complete_case")].iloc[0]
    stochastic = comparison.loc[comparison.scenario.eq(PRIMARY)].iloc[0]
    scenario_text = [
        "# Phase 3 simulation results",
        f"Each stochastic scenario used {int(stochastic.replications):,} replications of the same 25 historical slot dates. "
        "Matched historical replay uses the same dates. Full-calendar replay is reported separately. "
        "Reported intervals quantify Monte Carlo uncertainty under the model assumptions.",
        "## Three-server comparisons", md(comparison[view]),
        f"The matched three-server replay averaged {matched.perceived_mean:.3f} minutes of perceived waiting, "
        f"versus {stochastic.perceived_mean:.3f} [{stochastic.perceived_mean_lower95:.3f}, "
        f"{stochastic.perceived_mean_upper95:.3f}] for the primary stochastic design. Replay is a fixed historical reconstruction.",
        "The full complete-case replay retains 85,380 attended appointments in its attendance denominator, "
        "serves 85,366 and reports 14 excluded zero-duration records. The seeded full-replay sensitivity "
        "assigns an empirical duration to each of those 14 records and completes all 85,380. "
        "These two replay outputs are fixed reconstructions with no Monte Carlo interval.",
        "## Staffing trade-offs",
        f"Among fixed staffing levels, {winner.policy} minimizes mean perceived waiting "
        f"at {winner.perceived_mean:.3f} minutes [{winner.perceived_mean_lower95:.3f}, {winner.perceived_mean_upper95:.3f}], "
        f"using {winner.planned_staff_hours/25:.1f} planned clinician hours per day. "
        f"The best two-hour reinforcement by the same criterion is {best.policy}. Its mean perceived waiting is "
        f"{best.perceived_mean:.3f} minutes [{best.perceived_mean_lower95:.3f}, {best.perceived_mean_upper95:.3f}], "
        f"using {best.planned_staff_hours/25:.1f} planned clinician hours per day. Waiting alone ranks staffing and supplies no cost optimum.",
        f"Adding the fourth server changes perceived waiting by {extra_server.mean():+.3f} minutes "
        f"(paired 95% interval [{extra_server.mean()-width:+.3f}, {extra_server.mean()+width:+.3f}]) "
        "and adds 10 planned clinician hours per day.",
        md(primary[view[1:]]),
        f"The original Support_13_15 policy averages {original.perceived_mean:.3f} minutes and changes "
        f"mean perceived waiting by {original.perceived_mean_delta_vs_one:+.3f} minutes versus the one-doctor policy "
        f"(paired 95% interval [{original.perceived_mean_delta_vs_one_lower95:+.3f}, "
        f"{original.perceived_mean_delta_vs_one_upper95:+.3f}]).",
        "Best observed two-hour reinforcement by scenario, with paired differences from Support_13_15.",
        md(winners[paired_cols]),
        "Support_13_15 results under each arrival and service sensitivity.", md(original_robust[view]),
        "## Service distribution sensitivity", md(dist[["scenario", "service_population_mean_min", *view[3:]]]),
        "The source comparisons retain each reference mean. The mean-matched comparisons scale both Hangu "
        "variants to the synthetic mean. Mean matching isolates the influence of service-distribution shape and variability "
        "within the fixed simulated queue and arrival design.",
        "## Analytical benchmark", md(benchmark),
        "The M/M/3 row is a stationary Erlang-C calculation using the homogeneous rate and exponential service with "
        "the synthetic mean. It has no appointments, session transitions, early-arrival waits or overtime. "
        "Poisson and NHPP simulated rows use the empirical synthetic service distribution.",
        "## Scope and uncertainty",
        "The 25 dates are a deterministic calendar design, not random independent hospital observations. "
        "The simulation intervals concern replication variability conditional on the fitted inputs and selected dates. "
        "They exclude parameter estimation, staffing and transport uncertainty. Intervals are nominal, with no adjustment "
        "for selecting the minimum across policies. Three servers is a scenario assumption.",
        "[Raw replicate metrics and seeds](../results/simulation/replication_metrics.csv) · "
        "[Staffing metrics and paired intervals](../results/simulation/staffing_comparison.csv) · "
        "[Analytical benchmark](../results/simulation/mm3_analytical_benchmark.csv) · "
        "[Staffing figure](../results/figures/phase3_staffing_wait.png) · "
        "[Distribution figure](../results/figures/phase3_service_distributions.png)",
    ]
    design = [
        "# Phase 3 simulation design",
        "## Inputs and cohorts",
        "The engine reads the Phase 2 clean appointments, validated arrivals, positive service samples, Hangu fit and original slot calendar. "
        "Historical coverage ends before December 1, 2025. The stochastic design selects five interior, equally spaced ranks within "
        "each weekday's historical slot dates. These dates and individual opening and closing times remain fixed in the stochastic design. "
        "Full replay uses all historical slot dates.",
        md(pd.DataFrame({"matched_slot_date": [d.date() for d in STATE["dates"]]})),
        "Historical replay uses observed appointment outcomes, check-ins and positive synthetic durations. It retains the 14 "
        "attended records with unusable durations in the outcome totals and explicitly excludes their service from the primary replay. "
        "The separate seeded sensitivity assigns positive empirical durations to those records, preserving observed check-ins. "
        "Its point estimates quantify one explicit imputation scenario. No staff shifts or patient rescheduling links are inferred.",
        "## Stochastic arrivals and common random numbers",
        "Independent sampling uses historical appointment rows on each design date. Unknown rows remain unresolved. "
        "For known rows, draw cancellation first using cancellations divided by known outcomes, followed by show probability among "
        "non-cancelled resolved outcomes. Both estimators use weekday and scheduled period (08–11, 12–14 and 15–17). "
        "For attended patients, independently sample empirical check-in offsets from the same weekday-period pool, with period fallback. "
        "Multiple booking records can share a slot. The independent scenario allows them to survive as separate visits and "
        "does not apply an undocumented overbooking/rebooking resolution rule.",
        "The day-block design draws an entire historical donor day with the same weekday and transfers its appointment roster, "
        "statuses and attended offsets onto the target date's slot calendar. It preserves observed within-day clustering and repeat "
        "booking patterns by construction. Each stochastic day receives newly sampled positive service durations, including donor attendees "
        "whose generators happened to record zero. These draws are prospective generative values, separate from the historical missing-service sensitivity.",
        "The homogeneous benchmark uses a constant rate estimated over the clock-hour support of the observed check-ins and all "
        "historical exposure dates. NHPP uses weekday-by-hour observed check-in counts divided by historical weekday exposure. "
        "Within each hour, conditionally uniform arrival times implement piecewise constant Poisson intensities. "
        "The benchmarks generate arrivals without modeled appointments, no-show counts or cancellations, so those fields are blank.",
        "Each replicate has a recorded seed derived from the master seed and replicate index. Staffing variants share arrivals and durations, "
        "and service comparisons reuse arrival cohorts and duration quantiles. Chronological Phase 2 Hangu Lognormal shape is preserved and "
        "its scale is calibrated to the Hangu empirical mean for source-mean comparison. Mean matching rescales it and Hangu empirical values "
        "to the synthetic empirical mean. Simulated service is independent of check-in offset conditional on the selected scenario.",
        "## Queue and staffing",
        "Patients enter a single nonpreemptive FIFO queue in check-in order, with appointment ID as the deterministic tie-break. "
        "Early arrivals become eligible at opening. Opening is the first slot; nominal closing is 15 minutes after the last slot. "
        "The system resets each day, accepts the specified day's late arrivals and finishes all queued visits. "
        "All fixed-count clinicians can clear the backlog. The eleven historical staffing policies retain their original roles "
        "and two-hour reinforcement windows. The baseline clinician clears the remaining queue. Reinforcement staff finish ongoing "
        "work after their shift but start no new work at or after shift end. The second clinician under the historical two-doctor "
        "policy follows that same stop rule, so the historical two-doctor policy can differ from Fixed_2.",
        "## Denominators and checks",
        "Waiting statistics pool completed visits within each replication. Perceived wait starts at check-in. Operational wait starts at "
        "the later of check-in and opening. Over-30 values are percentages. Maximum queue measures waiting after same-time assignments "
        "during operations. The maximum number of preopening arrivals is reported separately. Utilization divides within-shift busy time "
        "by planned clinician minutes across all modeled days. Planned idle equals planned minutes minus within-shift busy minutes. "
        "Actual staffing adds the extension of each shift through its final service. Total idle also includes any idle time in that extension. "
        "Overtime measures service delivered past the individual shift end. Staffing and idle columns report clinician-hours across the cohort.",
        "Nominal 95% intervals use Student-t standard errors over independent random replications of the fixed calendar. Pairwise policy "
        "differences use the same replicate seeds and cohorts. Replay has no stochastic interval. The engine validates unique visits, "
        "nonnegative waiting, FIFO, individual server nonoverlap and service/overtime conservation, and reruns a fixed-seed experiment "
        "to verify reproducibility.",
        "From the outpatient project folder, verify the engine with `python scripts/05_build_queue_simulator.py`. "
        "For a separate reproduction run, use `python scripts/06_run_simulation_experiments.py --replications 200 "
        "--workers 6 --output-root reproduction_run`. A run refuses to overwrite previous Phase 3 outputs.",
    ]
    files = {"scenario_comparison.csv": comparison, "staffing_comparison.csv": staffing,
             "distribution_comparison.csv": dist, "replication_metrics.csv": raw,
             "mm3_analytical_benchmark.csv": benchmark}
    for name, frame in files.items():
        frame.to_csv(RESULTS / name, index=False)
        assert len(pd.read_csv(RESULTS / name, dtype={"seed": "string"} if name == "replication_metrics.csv" else None)) == len(frame)
    (REPORTS / "phase3_simulation_design.md").write_text("\n\n".join(design) + "\n", encoding="utf-8")
    (REPORTS / "phase3_simulation_results.md").write_text("\n\n".join(scenario_text) + "\n", encoding="utf-8")
    fig, ax = plt.subplots(figsize=(9, 4.5), layout="constrained")
    for part, marker, label in [(fixed, "o", "Fixed staffing"), (support, "^", "Two-hour reinforcement"),
                                (primary.loc[primary.policy.eq("Baseline_1doctor")], "s", "Original one-doctor baseline")]:
        x, y = part.planned_staff_hours.to_numpy() / 25, part.perceived_mean.to_numpy()
        ax.errorbar(x, y, yerr=[y-part.perceived_mean_lower95.to_numpy(),
                               part.perceived_mean_upper95.to_numpy()-y], fmt=marker, label=label)
    ax.set(xlabel="Planned clinician hours per day", ylabel="Mean perceived waiting (minutes)",
           title="Staffing trade-offs under scheduled appointments")
    ax.legend(); ax.grid(alpha=.25)
    fig.savefig(FIGURES / "phase3_staffing_wait.png", dpi=180); plt.close(fig)
    fig, ax = plt.subplots(figsize=(9.5, 4.5), layout="constrained")
    x = np.arange(len(dist))
    y = dist.perceived_mean
    ax.errorbar(x, y, yerr=[y-dist.perceived_mean_lower95, dist.perceived_mean_upper95-y], fmt="o", capsize=4)
    ax.set(xticks=x, xticklabels=[f"{r.service_model.replace('_',' ')}\n{r.mean_comparison.replace('_',' ')}"
                                 for r in dist.itertuples()],
           ylabel="Mean perceived waiting (minutes)", title="Three-server service distribution comparisons")
    ax.grid(axis="y", alpha=.25)
    fig.savefig(FIGURES / "phase3_service_distributions.png", dpi=180); plt.close(fig)
    print(f"Best fixed staffing: {winner.policy}; best reinforcement: {best.policy}", flush=True)
    print(original[["perceived_mean","perceived_mean_lower95","perceived_mean_upper95"]].to_dict(), flush=True)


def main():
    global RESULTS, FIGURES, REPORTS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replications", type=int, default=200)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--output-root", type=Path, default=ROOT,
                        help="Write reports and results under a separate run directory.")
    args = parser.parse_args()
    if args.replications < 200 or args.workers < 1:
        parser.error("Use at least 200 replications and one worker.")
    REPORTS = args.output_root / "reports"
    RESULTS = args.output_root / "results" / "simulation"
    FIGURES = args.output_root / "results" / "figures"
    for path in (REPORTS, RESULTS, FIGURES):
        path.mkdir(parents=True, exist_ok=True)
    if any(RESULTS.glob("*.csv")) or any(REPORTS.glob("phase3_simulation_*.md")):
        raise FileExistsError("Existing Phase 3 outputs would be overwritten.")
    before = hashes(integrity_paths())
    engine.self_check()
    initialize()
    rows = replay()
    print("Historical replays complete. Running stochastic replications.", flush=True)
    first = trial(1)
    assert pd.DataFrame(first).equals(pd.DataFrame(trial(1)))
    rows.extend(first)
    with ProcessPoolExecutor(max_workers=args.workers, initializer=initialize) as pool:
        for i, batch in enumerate(pool.map(trial, range(2, args.replications+1), chunksize=2), start=2):
            rows.extend(batch)
            if i % 25 == 0:
                print(f"{i} replications complete", flush=True)
    raw = pd.DataFrame(rows)
    assert not raw.duplicated(["scenario","policy","replication"]).any()
    assert hashes(list(before)) == before
    summary = summarize(raw)
    assert summary.loc[summary.scenario.isin(SCENARIOS),"replications"].eq(args.replications).all()
    write_outputs(raw, summary)


if __name__ == "__main__":
    main()
