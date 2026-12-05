# Phase 4 staffing optimization

## Primary scenario and robustness

With modeled appointments, empirical synthetic service times and the **balanced** hypothetical costs, **Periods_2_1_2** minimizes daily total cost (20.655 units). It averages 4.49 minutes of perceived waiting and 3.9% of visits wait over 30 minutes. **Fixed_4** has the lowest mean wait (0.32 minutes, 40.243 total cost units per day). The cheapest schedule meeting the point-estimate service target is **Periods_2_1_2** (3.9% over 30 minutes).

Across 12 demand scenarios at **balanced** costs, **Periods_2_2_1** minimizes maximum regret (3.710 daily units above the scenario-specific minimum) and meets the service target in 5 scenarios. The primary cost winner meets it in 10 of 12 scenarios. **Two_doctors_all_day** has the smallest worst-case cost regret among schedules meeting the service target in all 12 demand scenarios, with a worst-case over-30 rate of 9.1%. These synthetic and reference-data experiments do not establish hospital staffing recommendations.

## Cost sensitivity in the primary scenario

Cost coefficients are hypothetical units per planned clinician-hour, per patient-hour of perceived waiting and per clinician-hour of paid extension, respectively. Paid extension runs from scheduled shift end to the clinician’s last completion and can include idle time. Active overtime is recorded separately. The Pareto frontier minimizes daily labor plus overtime cost and mean perceived wait. The optimizer minimizes their sum with waiting cost added. Exact objective ties are counted, with the secondary outcome, paid extension and then policy name used to break ties.

| cost_case | labor_coefficient | waiting_coefficient | overtime_coefficient |
| --- | --- | --- | --- |
| balanced | 1 | 1.000 | 1.500 |
| labor_priority | 2 | 0.250 | 3.000 |
| waiting_priority | 1 | 4.000 | 1.500 |
| overtime_priority | 1 | 1.000 | 6.000 |
| labor_only | 1 | 0.000 | 0.000 |

| cost_case | objective | status | policy | total_cost | mean_wait_min | probability_over30 |
| --- | --- | --- | --- | --- | --- | --- |
| balanced | lowest_cost | selected | Periods_2_1_2 | 20.655 | 4.486 | 0.039 |
| balanced | lowest_wait | selected | Fixed_4 | 40.243 | 0.322 | 0.001 |
| balanced | lowest_cost_service_level | selected | Periods_2_1_2 | 20.655 | 4.486 | 0.039 |
| labor_priority | lowest_cost | selected | Baseline_1doctor | 27.387 | 37.544 | 0.464 |
| labor_priority | lowest_wait | selected | Fixed_4 | 80.177 | 0.322 | 0.001 |
| labor_priority | lowest_cost_service_level | selected | Periods_2_1_2 | 37.001 | 4.486 | 0.039 |
| waiting_priority | lowest_cost | selected | Fixed_2 | 23.665 | 1.636 | 0.002 |
| waiting_priority | lowest_wait | selected | Fixed_4 | 40.773 | 0.322 | 0.001 |
| waiting_priority | lowest_cost_service_level | selected | Fixed_2 | 23.665 | 1.636 | 0.002 |
| overtime_priority | lowest_cost | selected | Fixed_2 | 21.194 | 1.636 | 0.002 |
| overtime_priority | lowest_wait | selected | Fixed_4 | 40.443 | 0.322 | 0.001 |
| overtime_priority | lowest_cost_service_level | selected | Fixed_2 | 21.194 | 1.636 | 0.002 |
| labor_only | lowest_cost | selected | Baseline_1doctor | 10.000 | 37.544 | 0.464 |
| labor_only | lowest_wait | selected | Fixed_4 | 40.000 | 0.322 | 0.001 |
| labor_only | lowest_cost_service_level | selected | Periods_2_1_2 | 18.000 | 4.486 | 0.039 |

## Reinforcement timing and ranking stability

12:00–14:00 reduces mean wait versus one clinician in 12/12 scenarios and has a day-block interval wholly below zero in 12. It beats 13:00–15:00 on mean wait in 10 scenarios and ranks first among the nine two-hour windows in 6. The two windows meet the service target in 2 and 2 scenarios, respectively. The paired table uses 12:00–14:00 minus 13:00–15:00. Negative differences favor the earlier shift.

| Scenario | 12–14 mean wait | 13–15 mean wait | 12–14 window rank | Wait delta | MC low | MC high | Day low | Day high | Cost delta |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| appointment__synthetic | 19.579 | 20.038 | 1.000 | -0.459 | -0.778 | -0.140 | -0.934 | 0.055 | -0.151 |
| appointment__hangu_empirical | 6.746 | 6.760 | 1.000 | -0.015 | -0.133 | 0.103 | -0.182 | 0.158 | -0.013 |
| appointment__hangu_lognormal | 6.657 | 6.680 | 1.000 | -0.023 | -0.139 | 0.093 | -0.187 | 0.145 | -0.017 |
| homogeneous__synthetic | 30.939 | 31.635 | 5.000 | -0.696 | -1.179 | -0.213 | -1.055 | -0.341 | -0.318 |
| homogeneous__hangu_empirical | 15.689 | 15.714 | 5.000 | -0.025 | -0.256 | 0.207 | -0.201 | 0.155 | -0.006 |
| homogeneous__hangu_lognormal | 15.654 | 15.678 | 6.000 | -0.024 | -0.257 | 0.210 | -0.200 | 0.151 | -0.005 |
| nhpp__synthetic | 31.744 | 32.546 | 2.000 | -0.801 | -1.562 | -0.040 | -1.283 | -0.333 | -0.312 |
| nhpp__hangu_empirical | 14.002 | 13.910 | 2.000 | 0.092 | -0.204 | 0.388 | -0.163 | 0.336 | 0.071 |
| nhpp__hangu_lognormal | 13.944 | 13.854 | 2.000 | 0.089 | -0.178 | 0.356 | -0.159 | 0.338 | 0.072 |
| observed_appointments__synthetic | 17.648 | 18.080 | 1.000 | -0.432 | -0.881 | 0.016 | -0.917 | 0.034 | -0.140 |
| appointment_high_no_show__synthetic | 13.695 | 13.911 | 1.000 | -0.217 | -0.500 | 0.067 | -0.548 | 0.111 | -0.054 |
| appointment_low_no_show__synthetic | 23.922 | 24.665 | 1.000 | -0.743 | -1.125 | -0.361 | -1.243 | -0.228 | -0.290 |

Spearman correlations compare all candidate ranks within each demand scenario to the primary ranks. Primary-cost regret is the gap to each scenario’s own minimum cost.

| scenario | wait_rank_spearman_vs_primary | cost_rank_spearman_vs_primary |
| --- | --- | --- |
| appointment__synthetic | 1.000 | 1.000 |
| appointment__hangu_empirical | 0.999 | 0.789 |
| appointment__hangu_lognormal | 0.999 | 0.789 |
| homogeneous__synthetic | 0.989 | 0.914 |
| homogeneous__hangu_empirical | 0.974 | 0.799 |
| homogeneous__hangu_lognormal | 0.974 | 0.796 |
| nhpp__synthetic | 0.997 | 0.795 |
| nhpp__hangu_empirical | 0.999 | 0.902 |
| nhpp__hangu_lognormal | 0.999 | 0.897 |
| observed_appointments__synthetic | 0.999 | 0.991 |
| appointment_high_no_show__synthetic | 1.000 | 0.901 |
| appointment_low_no_show__synthetic | 0.999 | 0.919 |

## Simulation design and uncertainty

The run used 100 of 2586 historical slot dates, 8 independent replications per date and scenario, 2000 bootstrap draws and master seed 2026120404. Dates are randomly sampled within weekday and appointment-volume quintiles, with calendar expansion weights based on stratum sizes. The sampled-date CSV records each stratum and weight. Replicate inputs are derived from the master seed, full-calendar date index, replication number and stream. Every policy shares arrivals and service durations within each date and replication.

The primary appointment model uses empirical check-in offsets and weekday-period outcome probabilities. Observed appointments replay check-ins and attendance, then sample service independently. The homogeneous Poisson model uses the Phase 3 constant check-in rate. NHPP uses Phase 3 weekday-by-hour rates. Each of the three modeled arrival processes is crossed with empirical synthetic, Hangu empirical and Hangu-fitted lognormal service distributions at source means. High and low no-show sensitivities multiply conditional show probabilities by 0.85 and 1.15, capped at one, with cancellation probabilities held fixed.

The search enumerates all three-period combinations with one to four clinicians from 08:00–12:00, 12:00–14:00 and 14:00–18:00, four fixed-count schedules, all eleven historical benchmarks and seven hourly-start four-hour reinforcement windows. Contiguous coverage at each staffing level is merged. The baseline and variable-schedule clinicians staffed at closing can clear the backlog. Historical benchmarks retain their Phase 3 shift-end rules. All work in progress finishes after a shift ends.

Perceived wait runs from check-in to service start and includes time before opening. The service target uses the estimated visit-weighted probability of a wait strictly over 30 minutes at ε = 0.1. Daily costs are date-weighted. Mean wait and tail probability divide weighted visit totals by weighted visits. Student-t intervals measure Monte Carlo error on the fixed sampled calendar, with ratio estimates linearized around pooled means. Percentile day-block intervals resample whole dates within strata after averaging each date’s replications, preserving all policy pairing. Day intervals can contain residual simulation noise and exclude uncertainty in the fitted inputs. Both intervals are nominal and unadjusted for policy selection. Changes across demand scenarios are assumption sensitivity. The service constraint uses point estimates.

## Outputs

[All costs and uncertainty intervals](../results/optimization/staffing_cost_comparison.csv) · [Pareto frontier](../results/optimization/pareto_frontier.csv) · [All optima](../results/optimization/optimal_staffing_by_scenario.csv) · [Policy robustness](../results/optimization/policy_robustness.csv) · Sampled date records are retained in the private archive.

[Pareto figure](../results/figures/phase4_pareto_frontier.png) · [Paired reinforcement figure](../results/figures/phase4_reinforcement_comparison.png)

Reproduce from the outpatient project folder with `python -B scripts/08_optimize_staffing.py --dates-per-stratum 4 --replications 8 --bootstrap 2000 --seed 2026120404 --epsilon 0.1 --output-root phase4_reproduction`.
