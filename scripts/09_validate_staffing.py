"""Develop staffing policies on one half of the Phase 4 date sample and validate on the other."""

from concurrent.futures import ProcessPoolExecutor
from importlib import import_module
from pathlib import Path

import numpy as np
import pandas as pd

phase4 = import_module("08_optimize_staffing")
phase3 = phase4.phase3
ROOT = phase4.ROOT
SOURCE = ROOT / "results" / "optimization" / "sampled_calendar_dates.csv"
OUTPUT = ROOT / "results" / "validation"
SEED = 2026120405
DEV_REPS = 12
VAL_REPS = 32
BOOTSTRAP = 4000
EPSILON = .10
COST = phase4.cost.Coefficients(1, 1, 1.5)
NAMED = ("Periods_2_1_2", "Fixed_4", "Two_doctors_all_day", phase4.MIDDAY, phase4.LATER)
REPORT_NAMES = (
    "final_research_report.md", "final_methodology_and_assumptions.md",
    "final_results_summary.md", "final_resume_summary.md",
)


def split_calendar():
    sample = pd.read_csv(SOURCE, parse_dates=["date"])
    assert len(sample) == 100 and sample.date.is_unique
    sample["split"] = "validation"
    for (weekday, band), group in sample.groupby(["weekday", "volume_band"]):
        assert len(group) == 4
        picked = phase4.rng(SEED, 0, weekday, band).choice(group.index, 2, replace=False)
        sample.loc[picked, "split"] = "development"
    sample["weight"] = sample.stratum_size / 2
    development, validation = (sample.loc[sample.split.eq(label)].reset_index(drop=True)
                               for label in ("development", "validation"))
    assert len(development) == len(validation) == 50
    assert set(development.date).isdisjoint(validation.date)
    assert development.weight.sum() == validation.weight.sum() == 2586
    return development, validation


def initialize(dates, seed, holdout):
    """Refit synthetic-source nuisance inputs without any of the validation dates."""
    phase4.initialize(dates, seed)
    source = phase3.STATE
    training = {date: rows for date, rows in source["hist"].items() if date not in holdout}
    assert len(training) == 2536
    rows = []
    for date, (_, outcome, booked, offsets, recorded) in training.items():
        rows.append(pd.DataFrame({"weekday": date.dayofweek, "outcome": outcome, "booked": booked,
                                  "offset": offsets, "service": recorded}))
    bank = pd.concat(rows, ignore_index=True)
    bank["period"] = phase3.period(bank.booked)
    known = bank.loc[bank.outcome.ne(3)]
    parameters = {}
    for (weekday, period), cell in known.groupby(["weekday", "period"]):
        noncancelled = cell.outcome.ne(1)
        offsets = cell.offset.dropna().to_numpy()
        if not len(offsets):
            offsets = bank.loc[bank.period.eq(period), "offset"].dropna().to_numpy()
        parameters[weekday, period] = (1 - noncancelled.mean(),
                                        cell.loc[noncancelled, "outcome"].eq(0).mean(), offsets)
    for date, payload in phase4.STATE["appointments"].items():
        ids, outcomes, booked, offsets, eligible, _, _, _ = payload
        cancel, show = np.zeros(len(ids)), np.zeros(len(ids))
        period_pools = []
        periods = phase3.period(booked)
        for period in np.unique(periods[eligible]):
            positions = np.flatnonzero(eligible & (periods == period))
            cancellation, attendance, pool = parameters[date.dayofweek, period]
            cancel[positions], show[positions] = cancellation, attendance
            period_pools.append((positions, pool))
        phase4.STATE["appointments"][date] = (ids, outcomes, booked, offsets, eligible, cancel, show, period_pools)
    source["synthetic"] = np.sort(bank.service.dropna().to_numpy())
    attended = bank.loc[bank.outcome.eq(0)]
    hours = np.floor((attended.booked + attended.offset) / 60).astype(int)
    first, last = int(hours.min()), int(hours.max())
    source["first_hour"], source["hours"] = first, last - first + 1
    source["homogeneous"] = len(attended) / (len(training) * source["hours"])
    rates = np.zeros((5, source["hours"]))
    exposures = np.bincount([date.dayofweek for date in training], minlength=5)
    for (weekday, hour), count in attended.groupby([attended.weekday, hours]).size().items():
        rates[weekday, hour - first] = count / exposures[weekday]
    source["rates"] = rates


def development_run(sample, holdout):
    dates = list(sample.date)
    initialize(dates, SEED + 1, holdout)
    candidates = phase4.STATE["candidates"]
    tasks = [(scenario, rep) for scenario in phase4.SCENARIOS for rep in range(DEV_REPS)]
    data = {scenario: (np.empty((DEV_REPS, len(dates), len(candidates), len(phase4.METRICS))),
                       np.empty((DEV_REPS, len(dates)))) for scenario in phase4.SCENARIOS}
    with ProcessPoolExecutor(max_workers=6, initializer=initialize, initargs=(dates, SEED + 1, holdout)) as pool:
        for scenario, rep, metrics, visits in pool.map(phase4.simulate, tasks):
            data[scenario][0][rep], data[scenario][1][rep] = metrics, visits
            if rep == DEV_REPS - 1:
                print(f"Development complete · {scenario}", flush=True)
    comparison = phase4.summarize(data, sample, candidates, {"balanced": COST}, EPSILON,
                                  SEED + 1, BOOTSTRAP)
    optima = phase4.optima(comparison)
    primary = optima.loc[optima.scenario.eq(phase4.PRIMARY)].set_index("objective")
    robust = phase4.robustness(comparison, "balanced").groupby("policy", as_index=False).agg(
        regret=("cost_regret", "max"), mean_regret=("cost_regret", "mean"),
        compliant=("meets_service_level", "sum"), worst_tail=("probability_over30", "max"))
    eligible = robust.loc[robust.compliant.eq(len(phase4.SCENARIOS))]
    robust_pick = (eligible.sort_values(["regret", "mean_regret", "policy"]).iloc[0]
                   if not eligible.empty else robust.sort_values(["worst_tail", "regret", "policy"]).iloc[0])
    picks = {
        "development_primary_cost": primary.loc["lowest_cost", "policy"],
        "development_lowest_wait": primary.loc["lowest_wait", "policy"],
        "development_robust": robust_pick.policy,
    }
    if primary.loc["lowest_cost_service_level", "status"] == "selected":
        picks["development_primary_constrained"] = primary.loc["lowest_cost_service_level", "policy"]
    references = optima.loc[optima.objective.eq("lowest_cost")].set_index("scenario").policy.to_dict()
    panel = tuple(dict.fromkeys([*NAMED, *picks.values(), *references.values()]))
    print(f"Frozen development selections {picks}; {len(panel)} policies in evaluation panel.", flush=True)
    return comparison, picks, references, panel, not eligible.empty


def weighted_quantiles(waits_by_day, weights, probabilities=(.90, .95)):
    weights_by_visit = np.repeat(weights, [len(wait) for wait in waits_by_day])
    waits = np.concatenate(waits_by_day)
    assert len(waits) and np.all(weights_by_visit > 0)
    order = np.argsort(waits, kind="stable")
    cumulative = np.cumsum(weights_by_visit[order])
    indices = np.searchsorted(cumulative, cumulative[-1] * np.asarray(probabilities), side="left")
    return waits[order[indices]]


def validation_scenario(scenario, sample, panel, candidates):
    arrival, service, multiplier = phase4.SCENARIOS[scenario]
    days = list(sample.date)
    weights = sample.weight.to_numpy() / sample.weight.sum()
    visits = np.empty((VAL_REPS, len(days)))
    metrics = np.empty((VAL_REPS, len(days), len(panel), len(phase4.METRICS)))
    waits = [[[] for _ in days] for _ in panel]
    for rep in range(VAL_REPS):
        for d, date in enumerate(days):
            ids, arrivals, uniforms = phase4.cohort(date, int(sample.calendar_index.iloc[d]), rep, arrival, multiplier)
            durations = phase3.choose(service, "source", uniforms)
            visits[rep, d] = len(ids)
            cache = {}
            for p, policy in enumerate(panel):
                shifts = candidates[policy][0]
                if shifts not in cache:
                    perceived, operational, _, _, planned, _, overtime, extension = phase3.engine.simulate_day(
                        ids, arrivals, durations, shifts)
                    np.testing.assert_allclose(perceived - operational, np.maximum(-arrivals, 0), atol=1e-8)
                    cache[shifts] = perceived, (planned/60, perceived.sum()/60, extension/60,
                                               (perceived > 30).sum(), overtime/60)
                wait, row = cache[shifts]
                waits[p][d].append(wait)
                metrics[rep, d, p] = row
    quantiles = np.array([weighted_quantiles([np.concatenate(day) for day in policy], weights)
                          for policy in waits])
    assert (quantiles[:, 1] >= quantiles[:, 0]).all()
    return metrics, visits, quantiles


def validation_run(sample, panel):
    initialize(list(sample.date), SEED + 2, set(sample.date))
    candidates = {name: phase4.STATE["candidates"][name] for name in panel}
    data, quantiles = {}, []
    for scenario in phase4.SCENARIOS:
        metrics, visits, tails = validation_scenario(scenario, sample, panel, candidates)
        data[scenario] = metrics, visits
        quantiles.extend((scenario, policy, *q) for policy, q in zip(panel, tails))
        print(f"Validation complete · {scenario}", flush=True)
    # The shared Phase 4 reducer includes paired differences to the original baseline.
    result = phase4.summarize(data, sample, candidates, {"balanced": COST}, EPSILON, SEED + 2, BOOTSTRAP)
    return result.merge(pd.DataFrame(quantiles, columns=["scenario", "policy", "p90_wait_min", "p95_wait_min"]),
                        on=["scenario", "policy"], validate="one_to_one")


def compare(development, validation, picks, references):
    out = validation.copy()
    out["selection_roles"] = out.policy.map(
        lambda policy: " | ".join(role for role, selected in picks.items() if selected == policy))
    out["phase4_named_policy"] = out.policy.isin(NAMED)
    out["development_scenario_cost_reference"] = out.scenario.map(references)
    out["delta_vs_development_reference_cost"] = out.total_cost - out.scenario.map(
        out.loc[out.policy.eq(out.development_scenario_cost_reference)].set_index("scenario").total_cost)
    out["panel_cost_regret"] = out.total_cost - out.groupby("scenario").total_cost.transform("min")
    out["worst_case_panel_cost_regret"] = out.groupby("policy").panel_cost_regret.transform("max")
    for source in ["mc", "day"]:
        lower = out[f"over30_probability_{source}_lower95"]
        upper = out[f"over30_probability_{source}_upper95"]
        out[f"service_target_{source}"] = np.select([upper.le(EPSILON), lower.gt(EPSILON)],
                                                      ["supported", "above_target"], default="inconclusive")
    out["service_target_both_intervals_supported"] = (
        out.service_target_mc.eq("supported") & out.service_target_day.eq("supported"))
    fields = ["scenario", "policy", "total_cost", "mean_wait_min", "probability_over30", "meets_service_level"]
    matched = development.loc[development.policy.isin(out.policy), fields].copy()
    for name in ("total_cost", "mean_wait_min"):
        rank = "cost_panel_rank" if name == "total_cost" else "wait_panel_rank"
        matched[rank] = matched.groupby("scenario")[name].rank(method="min").astype(int)
        out[rank] = out.groupby("scenario")[name].rank(method="min").astype(int)
    stability = matched.merge(out[fields + ["cost_panel_rank", "wait_panel_rank"]], on=["scenario", "policy"],
                              suffixes=("_development", "_validation"), validate="one_to_one")
    for rank in ("cost", "wait"):
        base = f"{rank}_panel_rank"
        stability[f"{rank}_rank_change"] = stability[f"{base}_validation"] - stability[f"{base}_development"]
    return out, stability


def make_figures(comparison):
    plt = phase3.plt
    figures = ROOT / "results" / "figures"
    labels = ["2-1-2", "Four all day", "Two all day", "12:00 to 14:00", "13:00 to 15:00"]
    panel = comparison.loc[comparison.policy.isin(NAMED)]
    scenarios = list(phase4.SCENARIOS)
    tail = panel.pivot(index="scenario", columns="policy", values="probability_over30").loc[scenarios, list(NAMED)]
    support = panel.pivot(index="scenario", columns="policy",
                          values="service_target_both_intervals_supported").loc[scenarios, list(NAMED)]
    fig, ax = plt.subplots(figsize=(9.5, 6.2), layout="constrained")
    heatmap = ax.imshow(tail * 100, cmap="Blues", aspect="auto", vmin=0)
    for i, j in np.ndindex(tail.shape):
        value = tail.iloc[i, j] * 100
        ax.text(j, i, f"{value:.1f}%" + ("*" if support.iloc[i, j] else ""),
                ha="center", va="center", color="white" if value > 28 else "black")
    ax.set(xticks=range(len(labels)), xticklabels=labels, yticks=range(len(scenarios)),
           yticklabels=[name.replace("__", " \u00b7 ").replace("_", " ") for name in scenarios],
           title="Validation visits waiting more than 30 minutes",
           xlabel="* Both 95% upper bounds are at or below the 10% target")
    fig.colorbar(heatmap, ax=ax, label="Over-30-minute share (%)")
    fig.savefig(figures / "phase5_service_reliability.png", dpi=170)
    plt.close(fig)

    primary = panel.loc[panel.scenario.eq(phase4.PRIMARY)].set_index("policy").loc[list(NAMED)]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.3), sharey=True, layout="constrained")
    positions = np.arange(len(labels))
    for ax, field, interval, label in (
        (axes[0], "total_cost", "total_cost", "Total cost (hypothetical units/day)"),
        (axes[1], "mean_wait_min", "wait", "Mean perceived wait (minutes)"),
    ):
        ax.hlines(positions, primary[f"{interval}_day_lower95"], primary[f"{interval}_day_upper95"],
                  color="tab:blue", alpha=.55, lw=4, label="95% day-block interval")
        ax.hlines(positions, primary[f"{interval}_mc_lower95"], primary[f"{interval}_mc_upper95"],
                  color="black", lw=1, label="95% Monte Carlo interval")
        ax.scatter(primary[field], positions, color="black", s=24, zorder=3)
        ax.set(xlabel=label, yticks=positions, yticklabels=labels)
        ax.grid(axis="x", alpha=.2)
    axes[0].invert_yaxis()
    axes[1].legend(loc="upper right")
    fig.suptitle("Primary-scenario results on validation dates")
    fig.savefig(figures / "phase5_primary_validation.png", dpi=170)
    plt.close(fig)


def main():
    development, validation = split_calendar()
    paths = [*phase3.integrity_paths(), *ROOT.glob("scripts/0[1-8]_*.py"),
             *ROOT.glob("results/simulation/*"), *ROOT.glob("results/optimization/*"),
             *ROOT.glob("results/figures/phase[1-4]*"),
             *[p for p in ROOT.glob("reports/*.md") if p.name not in REPORT_NAMES]]
    before = phase3.hashes(paths)
    assert np.array_equal(weighted_quantiles([np.array([1, 2]), np.array([8])], [.1, .8]), [8, 8])
    phase4.cost.self_check()
    phase4.interval_check()
    dev, picks, references, panel, robust_feasible = development_run(development, set(validation.date))
    # The baseline is an internal paired reference as well as a prespecified comparator.
    panel = tuple(dict.fromkeys([*panel, phase4.BASELINE]))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    pd.concat([development, validation]).sort_values("date").to_csv(OUTPUT / "calendar_split.csv", index=False)
    pd.DataFrame({"selection_role": list(picks), "policy": list(picks.values()),
                  "development_robust_all_scenarios_feasible": robust_feasible}).to_csv(
        OUTPUT / "development_policy_selection.csv", index=False)
    dev.to_csv(OUTPUT / "development_policy_comparison.csv", index=False)
    val = validation_run(validation, panel)
    comparison, stability = compare(dev, val, picks, references)
    assert len(comparison) == len(panel) * len(phase4.SCENARIOS)
    assert comparison.probability_over30.between(0, 1).all()
    assert np.allclose(comparison.total_cost, comparison.labor_cost + comparison.waiting_cost + comparison.overtime_cost)
    assert phase3.hashes(paths) == before
    confidence_cols = ["scenario", "policy", "mean_wait_min", "p90_wait_min", "p95_wait_min", "probability_over30",
                       "planned_hours", "extension_hours", "overtime_service_hours", "epsilon", "meets_service_level"]
    confidence_cols.extend(c for c in comparison
                           if c.startswith(("wait_mc_", "wait_day_", "over30_probability_", "service_target_")))
    for name, frame in (("out_of_sample_comparison", comparison), ("service_level_confidence_intervals",
                        comparison[confidence_cols]), ("policy_stability", stability)):
        path = OUTPUT / f"{name}.csv"
        frame.to_csv(path, index=False)
        assert len(pd.read_csv(path)) == len(frame)
    make_figures(comparison)


if __name__ == "__main__":
    main()
