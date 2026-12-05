"""Enumerate Phase 4 staffing schedules and compare them using the Phase 3 SimPy engine."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from importlib import import_module
from itertools import product
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

phase3 = import_module("06_run_simulation_experiments")
cost = import_module("07_staffing_cost_model")
ROOT = phase3.ROOT
SEED = 2026120404
PRIMARY = "appointment__synthetic"
SCENARIOS = {
    f"{arrival}__{service}": (arrival, service, 1.0)
    for arrival, service in product(
        ("appointment", "homogeneous", "nhpp"),
        ("synthetic", "hangu_empirical", "hangu_lognormal"))
}
SCENARIOS.update({
    "observed_appointments__synthetic": ("observed", "synthetic", 1.0),
    "appointment_high_no_show__synthetic": ("appointment", "synthetic", 0.85),
    "appointment_low_no_show__synthetic": ("appointment", "synthetic", 1.15),
})
DEFAULT_COSTS = {
    "balanced": [1, 1, 1.5],
    "labor_priority": [2, 0.25, 3],
    "waiting_priority": [1, 4, 1.5],
    "overtime_priority": [1, 1, 6],
    "labor_only": [1, 0, 0],
}
BASELINE = "Baseline_1doctor"
MIDDAY = "Support_12_14"
LATER = "Support_13_15"
METRICS = ["planned_hours", "patient_wait_hours", "extension_hours", "over30_visits",
           "overtime_service_hours"]
STATE = {}


def rng(seed, *keys):
    return np.random.default_rng(np.random.SeedSequence([seed, *keys]))


def sample_dates(per_stratum, seed):
    calendar = phase3.STATE["calendar"]
    roster = phase3.STATE["hist"]
    sample = []
    for weekday, dates in phase3.STATE["donors"].items():
        ordered = sorted(dates, key=lambda date: (len(roster[date][0]), date))
        for band, population in enumerate(np.array_split(np.asarray(ordered, dtype=object), 5)):
            positions = rng(seed, 0, weekday, band).choice(
                len(population), min(per_stratum, len(population)), replace=False)
            for date in sorted(population[positions]):
                sample.append((date, weekday, band, len(roster[date][0]), len(population),
                               len(population) / len(positions), calendar.index.get_loc(date)))
    return pd.DataFrame(sample, columns=["date", "weekday", "volume_band", "appointments",
                                         "stratum_size", "weight", "calendar_index"])


def schedules(opening, closing):
    assert (opening, closing) == (480, 1080)
    edges = tuple(range(0, 601, 60))
    candidates = {}

    def add(name, counts, shifts, benchmark=False):
        cost.check_hours(edges, counts, shifts)
        candidates[name] = (tuple(shifts), tuple(counts), benchmark)

    for policy in phase3.POLICIES:
        shifts = phase3.engine.shifts_for(policy, opening, closing)
        counts = [sum(s.start <= t + 30 < s.end for s in shifts) for t in edges[:-1]]
        add(policy, counts, shifts, policy in phase3.ORIGINAL)
    # The three-period constant schedules are already represented by Fixed_1 through Fixed_4.
    for morning, midday, afternoon in product(range(1, 5), repeat=3):
        if morning == midday == afternoon:
            continue
        counts = [morning] * 4 + [midday] * 2 + [afternoon] * 4
        add(f"Periods_{morning}_{midday}_{afternoon}", counts, cost.build_shifts(edges, counts))
    for start in range(8, 15):
        counts = [1 + int(start <= hour < start + 4) for hour in range(8, 18)]
        add(f"Support_{start:02d}_{start+4:02d}", counts,
            phase3.engine.shifts_for(f"Support_{start:02d}_{start+4:02d}", opening, closing))
    assert len(candidates) == 82 and sum(entry[2] for entry in candidates.values()) == 11
    return candidates


def initialize(dates, seed):
    if not phase3.STATE:
        phase3.initialize()
    source = phase3.STATE
    opening, close_slot = source["calendar"].iloc[0]
    assert source["calendar"].nunique().eq(1).all()
    candidates = schedules(opening, close_slot + 15)
    parameters = {
        (date.dayofweek, int(phase3.period(booked[positions])[0])): (cancel, show, pool, fallback)
        for date, (_, _, booked, cells) in source["independent"].items()
        for positions, cancel, show, pool, fallback in cells if len(positions)
    }
    appointments = {}
    for date in dates:
        ids, outcomes, booked, offsets, _ = source["hist"][date]
        periods = phase3.period(booked)
        eligible = outcomes != 3
        cancel, show = np.zeros(len(ids)), np.zeros(len(ids))
        offset_pools = []
        for p in np.unique(periods[eligible]):
            positions = np.flatnonzero(eligible & (periods == p))
            cancel_rate, show_rate, pool, fallback = parameters[date.dayofweek, p]
            cancel[positions], show[positions] = cancel_rate, show_rate
            offset_pools.append((positions, pool if len(pool) else fallback))
        appointments[date] = (ids, outcomes, booked, offsets, eligible, cancel, show, offset_pools)
    STATE.update(candidates=candidates, appointments=appointments, dates=dates,
                 opening=opening, seed=seed)


def cohort(date, date_index, replication, arrival, multiplier):
    source = phase3.STATE
    draw = rng(STATE["seed"], 1, date_index, replication)
    ids, outcomes, booked, offsets, eligible, cancel, show, offset_pools = STATE["appointments"][date]
    if arrival == "appointment":
        keep = eligible & (draw.random(len(ids)) >= cancel)
        keep &= draw.random(len(ids)) < np.minimum(multiplier * show, 1)
        offsets = np.zeros(len(ids))
        quantiles = draw.random(len(ids))
        for positions, pool in offset_pools:
            offsets[positions] = phase3.empirical(pool, quantiles[positions])
        actual = booked[keep] + offsets[keep]
    elif arrival == "observed":
        keep = outcomes == 0
        actual = booked[keep] + offsets[keep]
    else:
        intensity = (np.full(source["hours"], source["homogeneous"]) if arrival == "homogeneous"
                     else source["rates"][date.dayofweek])
        sizes = draw.poisson(intensity)
        actual = 60 * (np.repeat(np.arange(len(sizes)) + source["first_hour"], sizes)
                       + draw.random(sizes.sum()))
        ids = np.arange(len(actual))
        keep = np.ones(len(ids), dtype=bool)
    # Generate a service quantile per roster row before filtering, so attendance sensitivities
    # reuse the same durations for patients who attend under both assumptions.
    uniforms = rng(STATE["seed"], 2, date_index, replication).random(len(ids))
    return ids[keep], actual - STATE["opening"], uniforms[keep]


def simulate(task):
    scenario, replication = task
    arrival, service, multiplier = SCENARIOS[scenario]
    policies = STATE["candidates"]
    metrics = np.empty((len(STATE["dates"]), len(policies), len(METRICS)))
    visits = np.empty(len(STATE["dates"]))
    for index, date in enumerate(STATE["dates"]):
        date_index = phase3.STATE["calendar"].index.get_loc(date)
        ids, arrivals, uniforms = cohort(date, date_index, replication, arrival, multiplier)
        durations = phase3.choose(service, "source", uniforms)
        visits[index] = len(ids)
        cache = {}
        for j, (shifts, _, _) in enumerate(policies.values()):
            if shifts not in cache:
                cache[shifts] = cost.day_metrics(ids, arrivals, durations, shifts)
            metrics[index, j] = cache[shifts]
    return scenario, replication, metrics, visits


def bootstrap_weights(sample, seed, draws):
    result = np.zeros((draws, len(sample)))
    random = rng(seed, 3)
    for indices in sample.groupby(["weekday", "volume_band"]).indices.values():
        n = len(indices)
        result[:, indices] = (random.multinomial(n, np.full(n, 1/n), size=draws)
                              * sample.weight.iloc[indices].to_numpy())
    np.testing.assert_allclose(result.sum(axis=1), sample.weight.sum())
    return result / sample.weight.sum()


def interval(replication, bootstrap):
    """Return separate fixed-calendar Monte Carlo and stratified date-block 95% intervals."""
    center = replication.mean(axis=0)
    half = stats.t.ppf(.975, len(replication) - 1) * stats.sem(replication, axis=0)
    lower, upper = np.quantile(bootstrap, [.025, .975], axis=0)
    assert np.all(center - half <= center) and np.all(center <= center + half)
    assert np.all(lower <= upper)
    return center - half, center + half, lower, upper


def interval_check():
    sample = np.array([1., 2., 3.])
    np.testing.assert_allclose(interval(sample, sample),
                               [2 - 4.30265273 / np.sqrt(3), 2 + 4.30265273 / np.sqrt(3), 1.05, 2.95])
    np.testing.assert_array_equal(interval(np.ones(4), np.ones(4)), np.ones(4))


def add_intervals(frame, label, replications, bootstrap, reference=None):
    if reference is not None:
        replications = replications - replications[:, [reference]]
        bootstrap = bootstrap - bootstrap[:, [reference]]
    for suffix, values in zip(("mc_lower95", "mc_upper95", "day_lower95", "day_upper95"),
                              interval(replications, bootstrap)):
        frame[f"{label}_{suffix}"] = values


def pareto(frame):
    values = frame[["staffing_cost", "mean_wait_min"]].to_numpy()
    weak = (values[:, None, :] <= values[None, :, :]).all(axis=-1)
    strict = (values[:, None, :] < values[None, :, :]).any(axis=-1)
    return ~(weak & strict).any(axis=0)


def summarize(data, samples, candidates, coefficients, epsilon, seed, draws):
    weights = samples.weight.to_numpy() / samples.weight.sum()
    blocks = bootstrap_weights(samples, seed, draws)
    names = list(candidates)
    baseline, later = names.index(BASELINE), names.index(LATER)
    tables = []
    for scenario, (metrics, visits) in data.items():
        daily_mc = np.einsum("d,rdpm->rpm", weights, metrics)
        daily_block = np.einsum("bd,dpm->bpm", blocks, metrics.mean(axis=0))
        mc_visits, block_visits = visits @ weights, blocks @ visits.mean(axis=0)
        means = daily_mc.mean(axis=0)
        expected_visits = mc_visits.mean()

        def ratio_components(index, scale):
            estimate = scale * means[:, index] / expected_visits
            # Linearized replication contributions preserve the ratio-of-means estimand.
            mc = estimate + (scale * daily_mc[:, :, index] - mc_visits[:, None] * estimate) / expected_visits
            block = scale * daily_block[:, :, index] / block_visits[:, None]
            return estimate, mc, block

        wait, mc_wait, block_wait = ratio_components(1, 60)
        tail, mc_tail, block_tail = ratio_components(3, 1)
        arrival, service, attendance = SCENARIOS[scenario]
        base = pd.DataFrame(dict(scenario=scenario, arrival_model=arrival, service_model=service,
                                 show_probability_multiplier=attendance, policy=names,
                                 benchmark=[entry[2] for entry in candidates.values()],
                                 hourly_staff_08_to_18=[" ".join(map(str, entry[1])) for entry in candidates.values()],
                                 mean_visits_per_day=expected_visits, mean_wait_min=wait,
                                 probability_over30=tail, epsilon=epsilon, meets_service_level=tail <= epsilon,
                                 wait_delta_vs_baseline_min=wait - wait[baseline],
                                 wait_delta_vs_13_15_min=wait - wait[later]))
        base = base.join(pd.DataFrame(means, columns=METRICS))
        add_intervals(base, "wait", mc_wait, block_wait)
        add_intervals(base, "over30_probability", mc_tail, block_tail)
        add_intervals(base, "wait_delta_vs_baseline", mc_wait, block_wait, baseline)
        add_intervals(base, "wait_delta_vs_13_15", mc_wait, block_wait, later)
        base["wait_rank"] = base.mean_wait_min.rank(method="min").astype(int)
        for label, model in coefficients.items():
            comparison = base.copy()
            comparison["cost_case"] = label
            comparison["labor_coefficient"] = model.labor
            comparison["waiting_coefficient"] = model.waiting
            comparison["overtime_coefficient"] = model.overtime
            comparison["labor_cost"] = model.labor * means[:, 0]
            comparison["waiting_cost"] = model.waiting * means[:, 1]
            comparison["overtime_cost"] = model.overtime * means[:, 2]
            comparison["staffing_cost"] = comparison.labor_cost + comparison.overtime_cost
            comparison["total_cost"] = model.total(means[:, 0], means[:, 1], means[:, 2])
            np.testing.assert_allclose(comparison.total_cost, comparison.staffing_cost + comparison.waiting_cost)
            mc_cost = model.total(daily_mc[:, :, 0], daily_mc[:, :, 1], daily_mc[:, :, 2])
            block_cost = model.total(daily_block[:, :, 0], daily_block[:, :, 1], daily_block[:, :, 2])
            add_intervals(comparison, "total_cost", mc_cost, block_cost)
            add_intervals(comparison, "cost_delta_vs_baseline", mc_cost, block_cost, baseline)
            add_intervals(comparison, "cost_delta_vs_13_15", mc_cost, block_cost, later)
            comparison["cost_delta_vs_baseline"] = comparison.total_cost - comparison.total_cost.iloc[baseline]
            comparison["cost_delta_vs_13_15"] = comparison.total_cost - comparison.total_cost.iloc[later]
            comparison["cost_rank"] = comparison.total_cost.rank(method="min").astype(int)
            comparison["pareto_efficient"] = pareto(comparison)
            tables.append(comparison)
    return pd.concat(tables, ignore_index=True)


def optima(comparison):
    rows = []
    for _, part in comparison.groupby(["scenario", "cost_case"], sort=False):
        for objective, field, pool in (
            ("lowest_cost", "total_cost", part),
            ("lowest_wait", "mean_wait_min", part),
            ("lowest_cost_service_level", "total_cost", part.loc[part.meets_service_level]),
        ):
            if pool.empty:
                row = part.iloc[0][["scenario", "cost_case", "epsilon"]].to_dict()
                row.update(objective=objective, status="infeasible")
            else:
                secondary = "mean_wait_min" if field == "total_cost" else "staffing_cost"
                row = pool.sort_values([field, secondary, "extension_hours", "policy"]).iloc[0].to_dict()
                row.update(objective=objective, status="selected",
                           tied_on_objective=int(pool[field].eq(row[field]).sum()))
            rows.append(row)
    return pd.DataFrame(rows)


def robustness(comparison, primary_case):
    comparison = comparison.loc[comparison.cost_case.eq(primary_case)].copy()
    fields = ["wait_rank", "cost_rank"]
    reference = comparison.loc[comparison.scenario.eq(PRIMARY)].set_index("policy")[fields]
    for field in fields:
        comparison[f"primary_{field}"] = comparison.policy.map(reference[field])
        comparison[f"{field}_spearman_vs_primary"] = comparison.groupby("scenario")[field].transform(
            lambda rank: rank.corr(comparison.loc[rank.index, f"primary_{field}"]))
    comparison["cost_regret"] = comparison.total_cost - comparison.groupby("scenario").total_cost.transform("min")
    comparison["worst_cost_regret"] = comparison.groupby("policy").cost_regret.transform("max")
    comparison["scenarios_meeting_service_level"] = comparison.groupby("policy").meets_service_level.transform("sum")
    comparison["two_hour_window"] = comparison.policy.isin(phase3.REINFORCEMENTS)
    windows = comparison.loc[comparison.two_hour_window]
    comparison["two_hour_wait_rank"] = windows.groupby("scenario").mean_wait_min.rank(method="min")
    comparison["two_hour_cost_rank"] = windows.groupby("scenario").total_cost.rank(method="min")
    return comparison


def markdown(frame, columns):
    def value(x):
        if pd.isna(x):
            return "—"
        if isinstance(x, (float, np.floating)):
            return f"{x:.3f}"
        return str(x)

    return "\n".join(["| " + " | ".join(columns) + " |",
                      "| " + " | ".join("---" for _ in columns) + " |",
                      *["| " + " | ".join(map(value, row)) + " |"
                        for row in frame[columns].itertuples(index=False, name=None)]])


def write_outputs(root, comparison, samples, args, primary_case):
    optimum = optima(comparison)
    robust = robustness(comparison, primary_case)
    frontier = comparison.loc[comparison.pareto_efficient]
    overview = comparison.loc[comparison.scenario.eq(PRIMARY) & comparison.cost_case.eq(primary_case)]
    primary_optimum = optimum.loc[optimum.scenario.eq(PRIMARY) & optimum.cost_case.eq(primary_case)]
    winner = primary_optimum.loc[primary_optimum.objective.eq("lowest_cost")].iloc[0]
    fastest = primary_optimum.loc[primary_optimum.objective.eq("lowest_wait")].iloc[0]
    constrained = primary_optimum.loc[primary_optimum.objective.eq("lowest_cost_service_level")].iloc[0]
    rank_summary = robust.drop_duplicates("scenario")
    midday = robust.loc[robust.policy.eq(MIDDAY)]
    later = robust.loc[robust.policy.eq(LATER)]
    scenario_count = len(SCENARIOS)
    robust_summary = robust.groupby("policy", as_index=False).agg(
        worst_cost_regret=("cost_regret", "max"), mean_cost_regret=("cost_regret", "mean"),
        worst_wait_min=("mean_wait_min", "max"), worst_probability_over30=("probability_over30", "max"),
        feasible_scenarios=("meets_service_level", "sum"))
    robust_summary = robust_summary.sort_values(["worst_cost_regret", "mean_cost_regret", "policy"])
    minimax = robust_summary.iloc[0]
    winner_robust = robust_summary.set_index("policy").loc[winner.policy]
    universal = robust_summary.loc[robust_summary.feasible_scenarios.eq(scenario_count)]

    results = root / "results" / "optimization"
    figures = root / "results" / "figures"
    reports = root / "reports"
    for directory in (results, figures, reports):
        directory.mkdir(parents=True, exist_ok=True)

    tables = {
        "staffing_cost_comparison.csv": comparison,
        "pareto_frontier.csv": frontier,
        "optimal_staffing_by_scenario.csv": optimum,
        "policy_robustness.csv": robust,
        "sampled_calendar_dates.csv": samples,
    }
    for name, frame in tables.items():
        path = results / name
        frame.to_csv(path, index=False)
        assert len(pd.read_csv(path)) == len(frame)

    plt = phase3.plt
    fig, ax = plt.subplots(figsize=(8, 5), layout="constrained")
    ax.scatter(overview.staffing_cost, overview.mean_wait_min, s=20, alpha=.4, label="All schedules")
    boundary = overview.loc[overview.pareto_efficient].sort_values("staffing_cost")
    ax.plot(boundary.staffing_cost, boundary.mean_wait_min, "o-", ms=4, label="Pareto frontier")
    for name, marker in ((MIDDAY, "^"), (LATER, "s"), (winner.policy, "*")):
        point = overview.loc[overview.policy.eq(name)].iloc[0]
        ax.scatter(point.staffing_cost, point.mean_wait_min, marker=marker, s=65, label=name)
    ax.set(xlabel="Labor plus overtime (hypothetical units per day)",
           ylabel="Mean perceived wait (minutes)", title=f"Primary scenario · {primary_case} costs")
    ax.legend()
    ax.grid(alpha=.2)
    fig.savefig(figures / "phase4_pareto_frontier.png", dpi=170)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 6), layout="constrained")
    y = np.arange(len(midday))
    ax.hlines(y, midday.wait_delta_vs_13_15_day_lower95, midday.wait_delta_vs_13_15_day_upper95,
              color="tab:blue", lw=3, alpha=.45, label="95% day-block interval")
    ax.hlines(y, midday.wait_delta_vs_13_15_mc_lower95, midday.wait_delta_vs_13_15_mc_upper95,
              color="black", lw=1, label="95% Monte Carlo interval")
    ax.scatter(midday.wait_delta_vs_13_15_min, y, color="black", s=16)
    ax.axvline(0, color="gray", ls="--")
    ax.set(yticks=y, yticklabels=midday.scenario, xlabel="12:00–14:00 minus 13:00–15:00 mean wait (minutes)")
    ax.invert_yaxis()
    ax.legend()
    fig.savefig(figures / "phase4_reinforcement_comparison.png", dpi=170)
    plt.close(fig)

    main_pick = (f"The cheapest schedule meeting the point-estimate service target is **{constrained.policy}** "
                 f"({constrained.probability_over30:.1%} over 30 minutes)." if constrained.status == "selected"
                 else "No enumerated schedule meets the point-estimate service target in the primary scenario.")
    universal_pick = (f"**{universal.iloc[0].policy}** has the smallest worst-case cost regret among schedules meeting "
                      f"the service target in all {scenario_count} demand scenarios, with a worst-case over-30 rate of "
                      f"{universal.iloc[0].worst_probability_over30:.1%}." if len(universal)
                      else f"No schedule meets the service target in all {scenario_count} demand scenarios.")
    pair = midday[["scenario", "mean_wait_min", "two_hour_wait_rank", "wait_delta_vs_13_15_min",
                   "wait_delta_vs_13_15_mc_lower95", "wait_delta_vs_13_15_mc_upper95",
                   "wait_delta_vs_13_15_day_lower95", "wait_delta_vs_13_15_day_upper95",
                   "cost_delta_vs_13_15"]].copy()
    pair.insert(2, "13–15 mean wait", later.set_index("scenario").mean_wait_min.reindex(pair.scenario).to_numpy())
    pair.columns = ["Scenario", "12–14 mean wait", "13–15 mean wait", "12–14 window rank",
                    "Wait delta", "MC low", "MC high", "Day low", "Day high", "Cost delta"]
    coefficients = comparison.drop_duplicates("cost_case")
    text = [
        "# Phase 4 staffing optimization",
        "## Primary scenario and robustness",
        f"With modeled appointments, empirical synthetic service times and the **{primary_case}** hypothetical costs, "
        f"**{winner.policy}** minimizes daily total cost ({winner.total_cost:.3f} units). "
        f"It averages {winner.mean_wait_min:.2f} minutes of perceived waiting and "
        f"{winner.probability_over30:.1%} of visits wait over 30 minutes. "
        f"**{fastest.policy}** has the lowest mean wait ({fastest.mean_wait_min:.2f} minutes, "
        f"{fastest.total_cost:.3f} total cost units per day). {main_pick}",
        f"Across {scenario_count} demand scenarios at **{primary_case}** costs, **{minimax.policy}** minimizes "
        f"maximum regret ({minimax.worst_cost_regret:.3f} daily units above the scenario-specific minimum) and "
        f"meets the service target in {minimax.feasible_scenarios} scenarios. The primary cost winner meets it in "
        f"{winner_robust.feasible_scenarios} of {scenario_count} scenarios. {universal_pick} "
        "These synthetic and reference-data experiments do not establish hospital staffing recommendations.",
        "## Cost sensitivity in the primary scenario",
        "Cost coefficients are hypothetical units per planned clinician-hour, per patient-hour of perceived waiting "
        "and per clinician-hour of paid extension, respectively. Paid extension runs from scheduled shift end to "
        "the clinician’s last completion and can include idle time. Active overtime is recorded separately. "
        "The Pareto frontier minimizes daily labor plus overtime cost and mean perceived wait. "
        "The optimizer minimizes their sum with waiting cost added. Exact objective ties are counted, with the "
        "secondary outcome, paid extension and then policy name used to break ties.",
        markdown(coefficients, ["cost_case", "labor_coefficient", "waiting_coefficient", "overtime_coefficient"]),
        markdown(optimum.loc[optimum.scenario.eq(PRIMARY)], ["cost_case", "objective", "status", "policy",
                 "total_cost", "mean_wait_min", "probability_over30"]),
        "## Reinforcement timing and ranking stability",
        f"12:00–14:00 reduces mean wait versus one clinician in "
        f"{int(midday.wait_delta_vs_baseline_min.lt(0).sum())}/{scenario_count} scenarios and "
        f"has a day-block interval wholly below zero in "
        f"{int(midday.wait_delta_vs_baseline_day_upper95.lt(0).sum())}. It beats 13:00–15:00 "
        f"on mean wait in {int(midday.wait_delta_vs_13_15_min.lt(0).sum())} scenarios and ranks first among the "
        f"nine two-hour windows in {int(midday.two_hour_wait_rank.eq(1).sum())}. The two windows meet the "
        f"service target in {midday.meets_service_level.sum()} and {later.meets_service_level.sum()} scenarios, "
        "respectively. The paired table uses "
        "12:00–14:00 minus 13:00–15:00. Negative differences favor the earlier shift.",
        markdown(pair, list(pair.columns)),
        "Spearman correlations compare all candidate ranks within each demand scenario to the primary ranks. "
        "Primary-cost regret is the gap to each scenario’s own minimum cost.",
        markdown(rank_summary, ["scenario", "wait_rank_spearman_vs_primary", "cost_rank_spearman_vs_primary"]),
        "## Simulation design and uncertainty",
        f"The run used {len(samples)} of {int(samples.weight.sum())} historical slot dates, "
        f"{args.replications} independent replications per date and scenario, {args.bootstrap} bootstrap draws "
        f"and master seed {args.seed}. Dates are randomly sampled within weekday and appointment-volume quintiles, "
        "with calendar expansion weights based on stratum sizes. The sampled-date CSV records each stratum and weight. "
        "Replicate inputs are derived from the master seed, full-calendar date index, replication number and stream. "
        "Every policy shares arrivals and service durations within each date and replication.",
        "The primary appointment model uses empirical check-in offsets and weekday-period outcome probabilities. "
        "Observed appointments replay check-ins and attendance, then sample service independently. The homogeneous "
        "Poisson model uses the Phase 3 constant check-in rate. NHPP uses Phase 3 weekday-by-hour rates. Each "
        "of the three modeled arrival processes is crossed with empirical synthetic, Hangu empirical and "
        "Hangu-fitted lognormal service distributions at source means. High and low no-show sensitivities multiply "
        "conditional show probabilities by 0.85 and 1.15, capped at one, with cancellation probabilities held fixed.",
        "The search enumerates all three-period combinations with one to four clinicians from 08:00–12:00, "
        "12:00–14:00 and 14:00–18:00, four fixed-count schedules, all eleven historical benchmarks and seven "
        "hourly-start four-hour reinforcement windows. Contiguous coverage at each staffing level is merged. "
        "The baseline and variable-schedule clinicians staffed at closing can clear the backlog. Historical "
        "benchmarks retain their Phase 3 shift-end rules. All work in progress finishes after a shift ends.",
        f"Perceived wait runs from check-in to service start and includes time before opening. The service target "
        f"uses the estimated visit-weighted probability of a wait strictly over 30 minutes at ε = {args.epsilon:g}. "
        "Daily costs are date-weighted. Mean wait and tail probability divide weighted visit totals by weighted visits. "
        "Student-t intervals measure Monte Carlo error on the fixed sampled calendar, with ratio estimates linearized "
        "around pooled means. Percentile day-block intervals resample whole dates within strata after averaging each "
        "date’s replications, preserving all policy pairing. Day intervals can contain residual simulation noise and "
        "exclude uncertainty in the fitted inputs. Both intervals are nominal and unadjusted for policy selection. "
        "Changes across demand scenarios are assumption sensitivity. The service constraint uses point estimates.",
        "## Outputs",
        "[All costs and uncertainty intervals](../results/optimization/staffing_cost_comparison.csv) · "
        "[Pareto frontier](../results/optimization/pareto_frontier.csv) · "
        "[All optima](../results/optimization/optimal_staffing_by_scenario.csv) · "
        "[Policy robustness](../results/optimization/policy_robustness.csv) · "
        "[Sampled dates](../results/optimization/sampled_calendar_dates.csv)",
        "[Pareto figure](../results/figures/phase4_pareto_frontier.png) · "
        "[Paired reinforcement figure](../results/figures/phase4_reinforcement_comparison.png)",
        f"Reproduce from the outpatient project folder with "
        f"`python -B scripts/08_optimize_staffing.py --dates-per-stratum {args.dates_per_stratum} "
        f"--replications {args.replications} --bootstrap {args.bootstrap} --seed {args.seed} "
        f"--epsilon {args.epsilon:g} --output-root phase4_reproduction`."
        + (f" The run used custom costs from {args.cost_config}. Supply the same file with `--cost-config`."
           if args.cost_config else ""),
    ]
    (reports / "phase4_staffing_optimization.md").write_text("\n\n".join(text) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--replications", type=int, default=8)
    parser.add_argument("--dates-per-stratum", type=int, default=4)
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--epsilon", type=float, default=.10)
    parser.add_argument("--cost-config", type=Path,
                        help="JSON object mapping names to [labor, waiting, overtime] coefficients.")
    parser.add_argument("--output-root", type=Path, default=ROOT)
    args = parser.parse_args()
    if (args.workers < 1 or args.replications < 2 or args.dates_per_stratum < 2
            or args.bootstrap < 100 or args.seed < 0 or not 0 <= args.epsilon <= 1):
        parser.error("Invalid simulation or service-level settings.")
    config = json.loads(args.cost_config.read_text(encoding="utf-8-sig")) if args.cost_config else DEFAULT_COSTS
    coefficients = {name: cost.Coefficients(*values) for name, values in config.items()}
    if not coefficients:
        parser.error("Supply at least one cost case.")
    primary_case = "balanced" if "balanced" in coefficients else next(iter(coefficients))
    before = phase3.hashes([*phase3.integrity_paths(), *ROOT.glob("scripts/0[1-6]_*.py"),
                           *ROOT.glob("results/simulation/*"), *ROOT.glob("results/figures/phase[1-3]*"),
                           *[path for path in ROOT.glob("reports/*.md") if not path.name.startswith("phase4_")]])
    cost.self_check()
    interval_check()
    phase3.initialize()
    sample = sample_dates(args.dates_per_stratum, args.seed)
    assert not sample.date.duplicated().any() and np.isclose(sample.weight.sum(), len(phase3.STATE["calendar"]))
    dates = list(sample.date)
    initialize(dates, args.seed)
    first = simulate((PRIMARY, 0))
    for left, right in zip(first[2:], simulate((PRIMARY, 0))[2:]):
        np.testing.assert_array_equal(left, right)
    tasks = [(scenario, rep) for scenario in SCENARIOS for rep in range(args.replications)]
    arrays = {scenario: (np.empty((args.replications, *first[2].shape)),
                         np.empty((args.replications, len(dates)))) for scenario in SCENARIOS}
    arrays[PRIMARY][0][0], arrays[PRIMARY][1][0] = first[2:]
    print(f"Simulating {len(tasks)} scenario-replications across {len(dates)} dates.", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers, initializer=initialize, initargs=(dates, args.seed)) as pool:
        for done, (scenario, rep, metrics, visits) in enumerate(pool.map(simulate, tasks[1:]), start=2):
            arrays[scenario][0][rep], arrays[scenario][1][rep] = metrics, visits
            if rep == args.replications - 1:
                print(f"{done}/{len(tasks)} complete · {scenario}", flush=True)
    assert phase3.hashes(list(before)) == before
    comparison = summarize(arrays, sample, STATE["candidates"], coefficients, args.epsilon, args.seed, args.bootstrap)
    assert not comparison.duplicated(["scenario", "policy", "cost_case"]).any()
    write_outputs(args.output_root, comparison, sample, args, primary_case)


if __name__ == "__main__":
    main()
