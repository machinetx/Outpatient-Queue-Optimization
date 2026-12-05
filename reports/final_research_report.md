# Outpatient queue staffing under uncertain demand

## Research question and findings

How much clinician time can a synthetic outpatient clinic trade for shorter queues, and which staffing policies still meet a waiting target when demand assumptions change? The development analysis selected **2–1–2 staffing** as the least-cost primary policy and **two clinicians all day** as the cross-scenario choice under a 10% over-30-minute service target. The 50-date validation set supported both conclusions within their respective scopes. The 2–1–2 schedule had the lowest primary cost in the frozen validation panel, while the historical two-clinician all-day policy met the service target with both uncertainty bounds in all 12 scenarios. Four clinicians all day gave the lowest primary mean wait at nearly twice the daily cost of 2–1–2. [Validation comparison](../results/validation/out_of_sample_comparison.csv)

## From input audit to decision

Phase 1 assessed whether timestamps and exposure could support queue calibration. The synthetic appointment corpus supplied eligible check-ins and consultation lengths, Hangu supplied reference service-duration proxies, and the HospitalOPD event log supplied descriptive process context. Phase 2 reconstructed attendance and arrivals, filtered inconsistent service timestamps and documented source limitations. Phase 3 validated the finite-session SimPy queue and compared appointment simulation, observed replay, Poisson processes and service distributions. Phase 4 enumerated 82 staffing schedules, tested five hypothetical price sets and identified cost–wait Pareto frontiers. Phase 5 repeats selection on the development half of the 100-date sample, then scores the frozen policies on the held-out half. [Data audit](data_suitability_audit.md) · [Process reconstruction](appointment_process_reconstruction.md) · [Phase 3](phase3_simulation_results.md) · [Phase 4](phase4_staffing_optimization.md)

## Simulation and validation design

The model dispatches individual patients in FIFO order from one queue, with starts limited by each clinician’s assigned shift and backlog-clearing rule. Perceived waiting begins at check-in, including any time before opening. The primary arrival model samples cancellation, conditional attendance and empirical check-in offsets from weekday and time-period inputs. Alternative scenarios use homogeneous Poisson or weekday-hour NHPP arrivals, observed check-in replay, different no-show rates and empirical or lognormal reference service durations. Synthetic-source calibration excludes all 50 validation dates. Each split contains two dates from each weekday-by-appointment-volume stratum. Day weights expand each split to the historical calendar exposure. Common random numbers pair staffing outcomes within each date and replication.

The balanced objective uses hypothetical coefficients of 1 per planned clinician-hour, 1 per patient-hour of perceived waiting, and 1.5 per paid clinician extension-hour. Development evaluates all 82 schedules, then freezes the primary least-cost, service-constrained least-cost, least-wait and service-constrained minimax regret choices. The nine-member validation panel also contains prespecified benchmarks and each scenario’s development cost winner. Validation uses 32 replications per date and scenario. It reports fixed-calendar Monte Carlo intervals and separate stratified day-block intervals. Both 95% upper bounds must be at or below 10% to count the service target as supported in a scenario. [Methodology and assumptions](final_methodology_and_assumptions.md)

## Primary scenario on validation dates

2–1–2 schedules two clinicians from 08:00–12:00, one from 12:00–14:00 and two from 14:00–18:00. All resource and cost quantities in the table are expected daily averages. Overtime means active clinician-hours after shift end. The day-block intervals in the table refer to mean wait and the proportion waiting over 30 minutes. Both types of intervals are available for each policy and scenario.

| Frozen policy | Total cost | Mean wait and 95% day interval (min) | P90 / P95 (min) | Over 30 min and 95% day interval | Planned clinician-hours | Active overtime hours | Paid extension hours |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2–1–2 | 20.72 | 4.59 [4.29, 4.89] | 17.28 / 26.53 | 3.83% [3.26%, 4.41%] | 18 | 0.129 | 0.129 |
| Four all day | 40.26 | 0.34 [0.32, 0.36] | 0.00 / 0.00 | 0.06% [0.05%, 0.07%] | 40 | 0.047 | 0.048 |
| Two all day, historical | 21.01 | 1.69 [1.64, 1.75] | 6.47 / 12.38 | 0.27% [0.22%, 0.33%] | 20 | 0.053 | 0.053 |
| 12:00–14:00 reinforcement | 23.64 | 19.68 [19.06, 20.29] | 53.55 / 68.45 | 26.15% [25.10%, 27.15%] | 12 | 0.532 | 0.532 |
| 13:00–15:00 reinforcement | 23.78 | 20.15 [19.54, 20.75] | 54.63 / 69.65 | 26.86% [25.94%, 27.80%] | 12 | 0.450 | 0.450 |

For 2–1–2, the primary Monte Carlo intervals were **4.42–4.75 minutes** for mean wait and **3.50%–4.16%** for waits over 30 minutes. Four clinicians all day had at least 95% zero perceived waits in this scenario, alongside a small positive tail. [Primary validation figure](../results/figures/phase5_primary_validation.png) · [Service-level intervals](../results/validation/service_level_confidence_intervals.csv)

## Decision across demand scenarios

Scenario averages weight each of the 12 modeled conditions equally. Worst-case regret is the largest gap to the cheapest policy in the frozen nine-member validation panel for that scenario. Development regret used all 82 candidates. Validation did not select any new policies.

| Frozen policy | Mean daily cost | Worst-case daily cost regret | Mean wait (min) | Worst scenario P95 (min) | Target met / supported | Planned hours/day | Mean active overtime / paid extension (hours/day) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2–1–2 | 21.34 | 3.78 | 4.79 | 45.25 | 11 / 10 of 12 | 18 | 0.305 / 0.472 |
| Four all day | 41.28 | 24.85 | 1.07 | 25.86 | 12 / 12 of 12 | 40 | 0.244 / 0.458 |
| Two all day, historical | 22.03 | 5.07 | 2.78 | 42.62 | 12 / 12 of 12 | 20 | 0.253 / 0.335 |
| 12:00–14:00 reinforcement | 22.35 | 7.05 | 17.12 | 99.54 | 2 / 2 of 12 | 12 | 0.553 / 0.612 |
| 13:00–15:00 reinforcement | 22.55 | 7.58 | 17.57 | 102.95 | 2 / 2 of 12 | 12 | 0.515 / 0.575 |

The historical two-clinician policy’s tightest scenario was homogeneous Poisson with synthetic service. Its estimated tail was **8.99%**, with upper bounds of **9.39%** for Monte Carlo uncertainty and **9.22%** for day variation. Under the same scenario, 2–1–2’s tail was **11.05%**, with both lower bounds above 10%. Under NHPP with synthetic service, 2–1–2’s point estimate of **9.91%** met the target, while both intervals crossed it. [Service reliability figure](../results/figures/phase5_service_reliability.png)

## What changed between splits

The primary cost and waiting winners kept their respective first-place ranks. The historical two-clinician policy moved from tied second to third in the primary panel on both measures. The fixed two-clinician variant starts new visits on either clinician during backlog clearance. The historical benchmark uses one clearing clinician. That difference separated previously tied estimates by about **0.00012 daily cost units** and **0.00030 minutes of mean waiting** on validation, too small to interpret as a meaningful ranking reversal.

12:00–14:00 had lower mean wait than 13:00–15:00 in **7 of 12 development scenarios** and **10 of 12 validation scenarios**. The relative order changed in the two homogeneous-Poisson Hangu cases and in observed replay. The Poisson cases use the same fitted rates across splits, so their shift in rank reflects resampled trajectories and finite simulation variation. Replay also changes the held-out day profiles. In the primary validation scenario the earlier shift saved **0.47 minutes** on average, with a paired 95% day-block interval of **−0.86 to −0.07 minutes** for earlier minus later. The corresponding cost difference was **−0.13 units per day**, with a day-block interval of **−0.36 to +0.09**. Both windows exceeded the service target in most tested scenarios. [Paired ranks and estimates](../results/validation/policy_stability.csv) · [Paired cost and wait intervals](../results/validation/out_of_sample_comparison.csv)

## Managerial implications and limitations

Under the balanced objective, two clinicians all day adds two planned clinician-hours relative to 2–1–2 and costs only **0.29 more hypothetical units per day** in the primary scenario after waiting and paid extension are included. It lowers the primary P95 by **14.15 minutes** and clears the target under the modeled Poisson stress cases. This quantifies the price of maintaining coverage across the midday period under the specific modeled assumptions. Reinforcement windows reduce planned hours but can accumulate enough queueing to lose their total-cost advantage. Phase 4’s labor-priority and waiting-priority scenarios chose different cost minima, so these findings depend on the chosen hypothetical prices and service target.

The appointment process is synthetic and the Hangu service sample is a context-specific duration proxy. The single FIFO model omits breaks, priority classes, room constraints, clinician specialization and endogenous changes in attendance. The validation split excludes its dates from calibration and development scoring, but Phase 4 had already used the parent date sample. Two validation dates per stratum limit interval precision. Intervals do not capture fit uncertainty, differences between hospitals, or simultaneous coverage across all scenarios. These are simulated policy comparisons, and they do not establish actual hospital staffing recommendations. [Reproduction details](final_methodology_and_assumptions.md)
