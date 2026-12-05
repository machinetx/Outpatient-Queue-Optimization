# Phase 3 simulation design

## Inputs and cohorts

The engine reads the Phase 2 clean appointments, validated arrivals, positive service samples, Hangu fit and original slot calendar. Historical coverage ends before December 1, 2025. The stochastic design selects five interior, equally spaced ranks within each weekday's historical slot dates. These dates and individual opening and closing times remain fixed in the stochastic design. Full replay uses all historical slot dates.

| matched_slot_date |
| --- |
| 2017-08-25 |
| 2017-08-28 |
| 2017-08-29 |
| 2017-08-30 |
| 2017-08-31 |
| 2019-04-19 |
| 2019-04-22 |
| 2019-04-23 |
| 2019-04-24 |
| 2019-04-25 |
| 2020-12-11 |
| 2020-12-14 |
| 2020-12-15 |
| 2020-12-16 |
| 2020-12-17 |
| 2022-08-08 |
| 2022-08-09 |
| 2022-08-10 |
| 2022-08-11 |
| 2022-08-12 |
| 2024-04-01 |
| 2024-04-02 |
| 2024-04-03 |
| 2024-04-04 |
| 2024-04-05 |

Historical replay uses observed appointment outcomes, check-ins and positive synthetic durations. It retains the 14 attended records with unusable durations in the outcome totals and explicitly excludes their service from the primary replay. The separate seeded sensitivity assigns positive empirical durations to those records, preserving observed check-ins. Its point estimates quantify one explicit imputation scenario. No staff shifts or patient rescheduling links are inferred.

## Stochastic arrivals and common random numbers

Independent sampling uses historical appointment rows on each design date. Unknown rows remain unresolved. For known rows, draw cancellation first using cancellations divided by known outcomes, followed by show probability among non-cancelled resolved outcomes. Both estimators use weekday and scheduled period (08–11, 12–14 and 15–17). For attended patients, independently sample empirical check-in offsets from the same weekday-period pool, with period fallback. Multiple booking records can share a slot. The independent scenario allows them to survive as separate visits and does not apply an undocumented overbooking/rebooking resolution rule.

The day-block design draws an entire historical donor day with the same weekday and transfers its appointment roster, statuses and attended offsets onto the target date's slot calendar. It preserves observed within-day clustering and repeat booking patterns by construction. Each stochastic day receives newly sampled positive service durations, including donor attendees whose generators happened to record zero. These draws are prospective generative values, separate from the historical missing-service sensitivity.

The homogeneous benchmark uses a constant rate estimated over the clock-hour support of the observed check-ins and all historical exposure dates. NHPP uses weekday-by-hour observed check-in counts divided by historical weekday exposure. Within each hour, conditionally uniform arrival times implement piecewise constant Poisson intensities. The benchmarks generate arrivals without modeled appointments, no-show counts or cancellations, so those fields are blank.

Each replicate has a recorded seed derived from the master seed and replicate index. Staffing variants share arrivals and durations, and service comparisons reuse arrival cohorts and duration quantiles. Chronological Phase 2 Hangu Lognormal shape is preserved and its scale is calibrated to the Hangu empirical mean for source-mean comparison. Mean matching rescales it and Hangu empirical values to the synthetic empirical mean. Simulated service is independent of check-in offset conditional on the selected scenario.

## Queue and staffing

Patients enter a single nonpreemptive FIFO queue in check-in order, with appointment ID as the deterministic tie-break. Early arrivals become eligible at opening. Opening is the first slot; nominal closing is 15 minutes after the last slot. The system resets each day, accepts the specified day's late arrivals and finishes all queued visits. All fixed-count clinicians can clear the backlog. The eleven historical staffing policies retain their original roles and two-hour reinforcement windows. The baseline clinician clears the remaining queue. Reinforcement staff finish ongoing work after their shift but start no new work at or after shift end. The second clinician under the historical two-doctor policy follows that same stop rule, so the historical two-doctor policy can differ from Fixed_2.

## Denominators and checks

Waiting statistics pool completed visits within each replication. Perceived wait starts at check-in. Operational wait starts at the later of check-in and opening. Over-30 values are percentages. Maximum queue measures waiting after same-time assignments during operations. The maximum number of preopening arrivals is reported separately. Utilization divides within-shift busy time by planned clinician minutes across all modeled days. Planned idle equals planned minutes minus within-shift busy minutes. Actual staffing adds the extension of each shift through its final service. Total idle also includes any idle time in that extension. Overtime measures service delivered past the individual shift end. Staffing and idle columns report clinician-hours across the cohort.

Nominal 95% intervals use Student-t standard errors over independent random replications of the fixed calendar. Pairwise policy differences use the same replicate seeds and cohorts. Replay has no stochastic interval. The engine validates unique visits, nonnegative waiting, FIFO, individual server nonoverlap and service/overtime conservation, and reruns a fixed-seed experiment to verify reproducibility.

## Reproduction

The run used Python 3.13.9, SimPy 4.1.2, NumPy 2.4.6, pandas 2.3.3, SciPy 1.16.3, Matplotlib 3.10.6 and PyArrow 21.0.0. The master seed is 20261204.

From the outpatient project folder, run `python scripts/05_build_queue_simulator.py` to check the queue engine. Use `python scripts/06_run_simulation_experiments.py --replications 200 --workers 6 --output-root reproduction_run` to reproduce the experiment in a separate output folder. The run refuses to overwrite prior Phase 3 outputs.
