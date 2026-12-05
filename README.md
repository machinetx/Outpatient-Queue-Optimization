# Outpatient Queue Staffing Under Uncertain Demand

This release contains the study, research code, aggregated results, and figures. Source records and private calibration intermediates stay outside this snapshot. [Project guide](PROJECT_GUIDE.md) · [Publication audit](reports/github_release_audit.md)

## Project Overview

How should an outpatient clinic allocate clinician hours to balance staffing cost and patient waiting? Which schedules still meet a waiting-time target when arrival patterns, attendance, or consultation durations change?

This operations research project models an appointment-based outpatient day, compares staffing schedules through discrete-event simulation, and evaluates policies selected on development dates using held-out dates. The decision criteria are daily cost in hypothetical units, perceived waiting time, and a service target of at most 10% of visits waiting more than 30 minutes. [Final research report](reports/final_research_report.md)

### Research workflow

```mermaid
flowchart TD
    A["Audit appointment records, slot exposure, and service-time sources"]
    B["Reconstruct attendance, check-in offsets, and eligible service samples"]
    C["Check the SimPy FIFO engine and benchmark against Erlang C"]
    D["Screen 82 schedules across 12 scenarios and five cost assumptions"]
    E["Split the 100 sampled dates into 50 development and 50 validation dates"]
    F["Calibrate synthetic inputs with validation dates excluded"]
    G["Score all 82 schedules on development dates and freeze nine policies"]
    H["Evaluate the frozen panel on held-out dates"]
    I["Report cost, waiting tails, and service-target support with uncertainty"]

    A --> B --> C --> D --> E --> F --> G --> H --> I
```

## Dataset

The Medscheduler synthetic dataset contains **110,508 appointment records** scheduled between January 1, 2016 and December 23, 2025. The slot calendar supplies schedule exposure and the patient registry provides a join reference. Historical calibration uses dates before December 1, 2025. [Dataset and field definitions](https://github.com/carogaltier/outpatient-scheduling-dataset) · [Local data audit](reports/data_suitability_audit.md)

| Recorded outcome | Records |
| --- | ---: |
| Attended | 85,380 |
| Did not attend | 6,653 |
| Cancelled | 17,840 |
| Unknown | 457 |
| Still scheduled | 178 |
| **Total** | **110,508** |

Attendance was **77.26% of all records** and **92.77% among the 92,033 resolved attendance outcomes**. The corresponding resolved no-show rate was **7.23%**. The reconstruction retained 85,380 eligible attended check-ins and 85,366 positive, internally consistent synthetic service durations after excluding 14 zero-length durations. Check-ins are recorded as clock times and assigned to the appointment date. These records describe the generator’s attendance and timing behavior. [Attendance summary](results/eda/attendance_summary.csv) · [Process reconstruction](reports/appointment_process_reconstruction.md)

Two external sources serve different purposes. HospitalOPD stage events provide descriptive context for reconstructing outpatient pathways. Hangu contributes 6,637 derived consultation-duration observations from 381 half-day sessions with a single physician. The analysis uses Hangu for service-time sensitivity. [HospitalOPD data record](https://data.mendeley.com/datasets/j2hd2239dr/1) · [Hangu data descriptor](https://doi.org/10.3390/data8030047) · [Local data audit](reports/data_suitability_audit.md)

## Methodology

| Model or input | Role in the study |
| --- | --- |
| Appointment-based arrivals | The primary model samples cancellation and conditional attendance by weekday and scheduled period, then adds an empirical check-in offset to each attending patient's appointment time. Observed replay uses recorded attendance and check-ins. |
| Homogeneous Poisson process | A constant arrival rate per exposed hour provides a stochastic demand benchmark. |
| Nonhomogeneous Poisson process (NHPP) | A piecewise-constant weekday-by-hour arrival rate captures modeled time variation. Arrival times are uniform within each hour conditional on its count. |
| M/M/3 | The stationary Erlang C benchmark uses three servers, homogeneous Poisson arrivals, and exponential service with the synthetic mean. It provides an analytical queueing reference for the finite-session study. |
| M/G/c | Homogeneous Poisson arrivals with general service durations motivate the fixed-capacity, multi-server comparison. The appointment-based, NHPP, and changing-shift cases are evaluated by finite-session simulation. |
| Empirical service-time distributions | The primary model resamples positive synthetic durations. Sensitivity tests use Hangu empirical durations and a Hangu lognormal fit scaled to the empirical Hangu mean. Separate Phase 3 mean-matched comparisons explore distribution shape at a common mean. |

Appointment-linked check-ins showed underdispersion in the audit. The Poisson models therefore serve as comparison scenarios. [Phase 3 simulation design](reports/phase3_simulation_design.md) · [Analytical benchmark](results/simulation/mm3_analytical_benchmark.csv)

## Simulation

The Python and SimPy engine starts a fresh session each day and dispatches visits from one nonpreemptive first-in, first-out (FIFO) queue to clinicians with explicit shifts. Patients may check in before opening, with service starting from 08:00. Perceived wait starts at check-in. Operational wait starts at the later of check-in and opening. Designated clinicians can clear the closing backlog. Reinforcement clinicians finish visits already in progress when their shifts end.

Monte Carlo replications generate arrival cohorts and service durations. Common random numbers give each schedule the same patient cohort and service draws within a date and replication, enabling paired comparisons. The engine checks FIFO ordering, service-time conservation, and absence of overlapping visits on the same clinician. Outputs include mean and percentile waits, the share waiting over 30 minutes, utilization, and staff time. Active overtime measures time spent serving after shift end. Paid extension runs through the clinician’s last completion and can include idle time. [SimPy engine](scripts/05_build_queue_simulator.py) · [Simulation results](reports/phase3_simulation_results.md)

## Staffing Optimization

The search evaluates **82 staffing policies**, including fixed staffing, one to four clinicians in each of three daily periods, two- and four-hour reinforcement shifts, and historical benchmark variants with their original backlog rules. The daily periods are 08:00–12:00, 12:00–14:00, and 14:00–18:00.

The **12 scenarios** cross three arrival models (appointment-based, homogeneous Poisson, and NHPP) with three service distributions (synthetic empirical, Hangu empirical, and Hangu lognormal), then add observed replay and two no-show sensitivities with synthetic service. The sensitivities multiply conditional attendance by 0.85 and 1.15, capped at one.

Daily cost combines planned clinician-hours, patient-hours of perceived waiting, and paid clinician extension-hours. Phase 4 checks sensitivity to five hypothetical price sets and identifies cost–wait Pareto frontiers.

| Cost assumption | Planned clinician-hour | Patient wait-hour | Paid extension-hour |
| --- | ---: | ---: | ---: |
| Balanced | 1 | 1 | 1.5 |
| Labor priority | 2 | 0.25 | 3 |
| Waiting priority | 1 | 4 | 1.5 |
| Overtime priority | 1 | 1 | 6 |
| Labor only | 1 | 0 | 0 |

The primary cost minimum changes when labor or waiting receives a different weight. The robust selection minimizes worst-case cost regret among policies meeting the 10% service target by point estimate in every development scenario. Development regret measures the cost gap to the cheapest of all 82 policies in each scenario. [Optimization report](reports/phase4_staffing_optimization.md) · [Optimization code](scripts/08_optimize_staffing.py)

## Out-of-Sample Validation

1. **Split by date.** The historical calendar contains 2,586 slot dates. The 100 sampled dates came from 25 weekday-by-booking-volume strata. Each stratum contributed two development and two validation dates. Calendar expansion weights account for different stratum sizes.
2. **Calibrate without the holdout.** Synthetic attendance, cancellation, check-in offsets, Poisson rates, and service samples use the 2,536 dates outside validation. Held-out rosters and slots define the test sessions. Only the observed-replay scenario uses held-out attendance and check-ins directly.
3. **Select and freeze.** Development evaluates all 82 schedules with balanced costs and 12 replications per date and scenario. The nine-policy validation panel includes development selections, prespecified benchmarks, and each scenario's development cost winner, with duplicates removed.
4. **Score held-out dates.** Validation uses 32 replications per date and scenario with a separate seed. The analysis reports 95% Monte Carlo intervals conditional on the sampled dates and separate 95% percentile intervals from 4,000 stratified day-block bootstrap draws. Resampling dates preserves paired policy outcomes. A scenario supports the service target when both upper bounds on the share waiting over 30 minutes are at or below 10%.

This is a split-sample check of frozen decisions within the study design. Earlier exploration used the parent 100-date sample. [Validation methodology](reports/final_methodology_and_assumptions.md) · [Frozen selections](results/validation/development_policy_selection.csv)

## Key Results

The primary scenario uses modeled appointments and empirical synthetic service times. Costs are weighted daily averages in hypothetical units under the balanced assumptions. Waiting metrics are calendar-weighted and refer to perceived wait. The final column counts held-out scenarios with interval support for the 10% service target.

| Development selection | Staffing policy | Planned clinician-hours/day | Primary cost/day | Primary mean wait (min) | Primary P95 wait (min) | Primary share waiting >30 min | Scenarios with target support |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Primary cost minimum | 2–1–2 across the three daily periods | 18 | 20.72 | 4.59 | 26.53 | 3.83% | 10 of 12 |
| Service-constrained robust choice | Two clinicians all day, historical backlog rule | 20 | 21.01 | 1.69 | 12.38 | 0.27% | 12 of 12 |
| Primary waiting minimum | Four clinicians all day | 40 | 40.26 | 0.34 | 0.00 | 0.06% | 12 of 12 |

The primary cost and waiting winners kept their ranks within the frozen panel. Relative to 2–1–2, the historical two-clinician policy added two planned clinician-hours and **0.29 hypothetical cost units per day** in the primary scenario, while lowering P95 wait by **14.15 minutes**. The 2–1–2 policy met the target by point estimate in 11 of 12 scenarios, with interval support in 10. Four clinicians all day had at least 95% zero primary waits alongside a small positive tail. [Held-out policy comparison](results/validation/out_of_sample_comparison.csv) · [Service-level intervals](results/validation/service_level_confidence_intervals.csv)

![Held-out primary cost, waiting and staffing comparison](results/figures/phase5_primary_validation.png)

![Held-out share waiting over 30 minutes by demand scenario and policy](results/figures/phase5_service_reliability.png)

## Limitations

- **Synthetic demand and service.** Attendance, check-in behavior, and primary consultation durations come from a generator. The study has no independent prospective clinic validation.
- **Hypothetical costs.** The coefficients express trade-offs in the model. Rankings can change with the cost assumptions, service target, or scenario set.
- **External duration proxy.** Hangu estimates consultation length indirectly from timestamps for one physician and applies source-level duration exclusions. HospitalOPD supplies process context with limited evidence on active service times and staffing exposure.
- **Simplified operations.** One FIFO queue with interchangeable clinicians omits breaks, patient priorities, room constraints, clinician specialization, and attendance responses to staffing or waiting.
- **Uncertainty and scope.** Two held-out dates per stratum limit bootstrap precision. The intervals omit model-fit and cross-clinic uncertainty and provide scenario-by-scenario coverage. Validation ranks and regret are conditional on the frozen panel. [Final research report](reports/final_research_report.md) · [Methodology and assumptions](reports/final_methodology_and_assumptions.md)

## Project Structure

| Path | Contents |
| --- | --- |
| Project root | Study overview, project guide, and pinned direct dependencies. |
| [`reports/`](reports/) | Source audit, process reconstruction, simulation design and results, staffing optimization, and final research and methodology reports. |
| [`scripts/`](scripts/) | Phase 3–5 SimPy engine, scenario experiments, cost model, schedule search, and held-out validation. |
| [`results/eda/`](results/eda/) | Attendance, arrival offsets and rates, slot utilization, timestamp checks, and service-duration diagnostics. |
| [`results/simulation/`](results/simulation/) | Monte Carlo replication metrics, demand and service comparisons, staffing metrics, and the M/M/3 benchmark. |
| [`results/optimization/`](results/optimization/) | Sampled dates, schedule costs, optima by scenario, Pareto frontiers, and regret. |
| [`results/validation/`](results/validation/) | Frozen policy selections, held-out metrics, confidence intervals, and rank stability. |
| [`results/figures/`](results/figures/) | Plots of service distributions, waiting, staffing trade-offs, and validation results. |

See the [project guide](PROJECT_GUIDE.md) for data-free checks, source credits, and the inputs required for an archived rerun.

## Recommended Reading

1. Start with the [final research report](reports/final_research_report.md) for the decision, trade-offs, and interpretation.
2. Review the [primary validation figure](results/figures/phase5_primary_validation.png) and [cross-scenario service reliability figure](results/figures/phase5_service_reliability.png) for the cost, wait, and reliability comparisons.
3. Read the [final methodology and assumptions](reports/final_methodology_and_assumptions.md) for the split, calibration, cost accounting, and reproduction details. The archived run uses Python, SimPy, NumPy, pandas, SciPy, PyArrow, and Matplotlib with private processed inputs.
4. Follow the implementation through the [queue engine](scripts/05_build_queue_simulator.py), [staffing optimizer](scripts/08_optimize_staffing.py), and [validation driver](scripts/09_validate_staffing.py).
5. Consult the [data suitability audit](reports/data_suitability_audit.md) and [process reconstruction](reports/appointment_process_reconstruction.md) for provenance, exclusions, and timestamp limitations.
