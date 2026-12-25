# Outpatient Operations Optimization

**Discrete-Event Simulation, Workforce Scheduling and Operational Resilience**

[Management Summary](docs/management_summary.md) · [Final Project Report](docs/final_project_report.md) · [Methodology](docs/methodology.md) · [Offered Load Analysis](docs/offered_load_analysis.md) · [Data Sources](docs/data_sources.md) · [Reproducibility](docs/reproducibility.md) · [Limitations](docs/limitations.md)

## Executive Summary

Outpatient clinics face a coupled scheduling and queueing problem: staffing two physicians throughout a ten-hour clinic day controls patient waiting, but leaves substantial idle capacity during low-load periods. Cutting physician hours carelessly shifts backlogs downstream, breaks shift-legality rules, or removes closing authorization required to clear late-day queues.

This project combines a three-station SimPy discrete-event simulation (Registration, Vitals, Physician Consultation) with an employee-level mixed-integer linear program (MILP) solved via HiGHS and a simulation-guided feedback loop. Demand is modeled from a synthetic appointment calendar paired with five-dimensional service and transfer durations calibrated from observed RFID clinic visits.

Across four feedback iterations on a development panel of 112 evaluated legal rosters, the optimization selected **B4**—a seven-employee schedule using 14 scheduled physician-hours with four hours of staggered two-physician overlap and an explicit authorized closing physician. On an independent frozen validation panel of 50 synthetic dates (30 replications per date, 49,880 completed visits per roster), B4 reduced expected daily labor cost by **21.59%** (from 108.82 to 85.33 relative units) and scheduled physician-hours by **30%** (from 20 to 14 hours) relative to **B0**, an executable all-day two-physician schedule. Mean total waiting rose from **3.64 minutes to 9.79 minutes** (+6.15 minutes), while both service targets remained satisfied (9.02% waiting > 30 min with a 9.51% one-sided 95% upper confidence bound against the 10% limit; 38.00 min P95 wait against the 45-minute limit). All cost estimates reflect assumed relative wage rates and a fixed input model rather than a live hospital deployment.

![B4 employee shift Gantt chart showing staggered physician coverage, an unpaid break, and authorized closing staff](figures/03_shift_gantt.png)

## Key Results

| Metric | Verified Result | Scope & Basis |
|---|---|---|
| Observed clinical process sample | **473 RFID observations** | 29 collection dates in primary Sample B (376 in strict Sample C); [flow.csv](results/calibration/flow.csv) |
| Synthetic demand calendar | **110,508 appointment records** | 2,609 weekdays, 104,360 slots, 85,380 attended visits; [calendar.csv](results/calibration/calendar.csv) |
| Phase 2 simulation scale | **34,200 simulated operating days** | Deduplicated across 38 capacity, policy, input, and replay configurations; [kpis.csv](results/simulation/kpis.csv) |
| Phase 2 simulated visit volume | **1,288,426 simulated patient visits** | Repeated paired Monte Carlo evaluations (not unique real patients); [kpis.csv](results/simulation/kpis.csv) |
| Legal shift templates | **738 templates** | 246 templates per role (Registration, Vitals, Physician) on a 30-minute grid |
| MILP model size | **3,444 binary decision variables** | 738 Registration + 738 Vitals + 1,968 Physician across 77 constraints; [model_size.csv](results/optimization/model_size.csv) |
| Estimated daily labor cost reduction | **21.59%** (108.82 → 85.33 units/day) | B4 vs. executable all-day two-physician B0 under assumed relative wages (1 : 1.5 : 4, 1.5× OT) and fixed input model; [validation.csv](results/optimization/validation.csv) |
| Scheduled physician-hour reduction | **30%** (20 → 14 hours/day) | Total scheduled staff-hours reduced 15% (40 → 34 hours/day); [validation.csv](results/optimization/validation.csv) |
| Waiting trade-off (Phase 3 validation) | **3.64 → 9.79 min** mean total wait | +6.15 min (+5.88 to +6.41 min paired 95% CI); P95 wait 17.83 → 38.00 min (≤ 45 min limit); [intervals.csv](results/optimization/intervals.csv) |
| SLA violation rate (> 30 min wait) | **9.02%** (Phase 3 validation) | Target ≤ 10%; [validation.csv](results/optimization/validation.csv) |
| One-sided 95% UCB on violation rate | **9.51%** | Date-clustered bootstrap (4,000 draws); satisfies ≤ 10% threshold; [intervals.csv](results/optimization/intervals.csv) |
| Analytical queueing benchmark error | **1.07% max relative error** | Across 12 steady-state M/M/1 and M/M/3 metrics (5% tolerance); [theory.csv](results/simulation/theory.csv) |
| $M_t/G/\infty$ offered-load verification | **1.01% ($M/M/\infty$), 0.93% ($M/D/\infty$)** | Steady-state rel. error across 3,000 reps; workload conservation error $< 10^{-12}$; [analytical_summary.csv](results/queueing/analytical_summary.csv) |
| Automated test suite | **101 tests** (full research env) | Clean public release: **83 passed, 18 skipped** (explicitly skipped when private inputs or full-run artifacts are absent) |

> **Interpretation boundary:** Cost reductions are model-based estimates relative to the executable all-day two-physician baseline **B0** under assumed relative hourly wages, assumed overtime multipliers, and a fixed demand-and-service input model. Simulated patient-visit totals count paired Monte Carlo runs rather than distinct real-world individuals.

## Operational Problem

An appointment-based outpatient clinic operates from 08:00 to 18:00 across three sequential stages: Registration, Vitals, and Physician Consultation. Because check-in times vary around booked slots and patients spend time in upstream queues and inter-station transfers before reaching a physician, workload arrives in time-varying waves rather than at a flat rate.

Static staffing creates two opposing failure modes:
- **Overstaffing** keeps expensive physician capacity idle during opening and midday troughs.
- **Naive cost cutting** creates afternoon congestion, violates shift-duration or break rules, or leaves the clinic without an employee authorized to accept patients after 18:00—causing unfinished visits rather than merely longer queues.

This study addresses three operational questions:
1. Where does capacity yield the highest reduction in end-to-end waiting across a three-station outpatient pathway?
2. What legal, employee-level shift roster minimizes expected daily labor cost (regular pay plus overtime) while meeting both waiting-time service targets?
3. How does a cost-optimized roster behave under demand surges, morning arrival concentration, and unscheduled physician absences—and which contingency actions actually restore service?

## System Architecture

```mermaid
flowchart LR
  D[Synthetic appointment demand] --> A[Arrival]
  subgraph DES[SimPy three-station clinic day]
    A --> R[Registration] --> V[Vitals] --> P[Physician consultation] --> X[Departure]
  end
  D --> W[Half-hour workload estimate]
  T[5D joint service and transfer draws] --> W
  T --> DES
  W --> M[Employee shift MILP via HiGHS]
  M --> S[Feasible employee roster] --> DES
  DES --> K[KPI evaluation: wait, SLA, overtime, cost]
  K --> F[Coverage revision on development dates]
  F --> M
  K --> H[Freeze candidates and validate on held-out dates]
  H --> C[Phase 4 stress tests and contingency policies]
```

The codebase implements four sequential stages: local input auditing (`phase0_audit.py`), empirical duration calibration (`phase1_calibration.py`), three-station discrete-event simulation (`phase2/`), MILP-plus-simulation workforce scheduling (`phase3/`), and operational stress testing with finite-shift clearance replay (`phase4/`).

## Data and Empirical Calibration

The study explicitly separates synthetic demand generation, empirical process durations, external clinical benchmarking, and excluded sources. Full provenance, file placement, and licensing details are documented in [docs/data_sources.md](docs/data_sources.md) and [data/README.md](data/README.md).

- **Medscheduler synthetic appointment calendar (`appointments.csv`, `slots.csv`):** Supplies 2,609 weekdays (2016–2025), 104,360 fifteen-minute appointment slots (40 slots/day, 08:00–17:45), and 110,508 booking records (85,380 attended, 6,653 no-show, 17,840 cancelled, 457 unknown, 178 future scheduled). Historical analysis before 2025-12-01 covers 2,586 days (mean 35.59 resolved bookings/day and 33.02 attended visits/day; 92.77% conditional attendance).
- **Observed RFID event log (`RFID data.xlsx`):** Supplies real clinical timestamps across Registration, Vitals, and Physician stations. Stepwise auditing reduces 500 raw rows (Sample A) to **473 complete, nonnegative visits** across 29 collection dates (**Sample B**, primary calibration; mean total lead time 65.01 min = 29.99 min wait + 26.44 min service + 8.58 min transfer) and **376 visits** under strict filtering (**Sample C**, removing zero-minute services, shared timestamp tracks, and repeated IDs).
- **Five-dimensional joint empirical resampling:** Each simulated visit draws one complete 5-tuple `(registration_service, registration_to_vitals, vitals_service, vitals_to_doctor, doctor_service)` from Sample B's frequency table. Joint sampling preserves observed within-visit correlation (e.g., Spearman $\rho = 0.366$ between the two transfer intervals) and exact zero-minute proportions. **Historical RFID waiting times are used strictly for diagnostic value-stream analysis and are never sampled as simulation inputs**—waiting is generated endogenously by queueing dynamics.
- **NAMCS 2019 (`NAMCS2019-stata.dta`):** Used solely as an external clinical reference for physician contact duration (unweighted non-imputed positive mean 22.56 min, primary care `SPECCAT=1` mean 20.35 min vs. RFID Sample B physician room time 15.99 min; [namcs_reference.csv](results/calibration/namcs_reference.csv)). Definitions differ, so NAMCS is never forced onto the RFID scale or used to infer clinic arrivals.
- **Excluded sources:** The paired **patient survey** (`survey data.xlsx`) is excluded from optimization because record linkage lacks a visit date/encounter key and matched visits systematically differ from unmatched visits (selection bias). The external **queuing workbook** (`data_external/queuing/data.xlsx`) is archived and excluded due to undocumented waiting-time units and ambiguous progress columns.

> **Privacy protection:** Patient-level raw files, reconstructed duration vectors, and `phase1/phase2_parameters.json` (whose 5D joint frequency table contains low-frequency unique combinations—396 unique patterns in Sample B and 357 in Sample C) are excluded from this public repository. Local scripts regenerate them from user-obtained inputs, while `demo.py` uses four hand-written fictional duration patterns.

## Simulation and Operational Rules

The discrete-event engine (`phase2/simulator.py`, extended with `PaidWorker` payroll accounting in `phase3/shifts.py` and finite-shift terminal replay in `phase4/adapter.py`) simulates each clinic day from 08:00 (minute 0) to completion:

- **Three-station tandem queue:** Every visit traverses Registration → Transfer → Vitals → Transfer → Physician Consultation → Departure. Each station maintains a single shared queue and individual staff state machines (`unstarted`, `idle`, `busy`, `on break`, `clearing`).
- **Time-varying shifts and non-preemptive service:** Employees follow half-hour-aligned shifts with explicit unpaid breaks. Ongoing consultations are never preempted at a break or shift boundary; delayed breaks still receive their full scheduled duration up to the shift end, and any lost break minutes or post-shift completion work count as paid overtime.
- **Closing and clearance authorization:** Patients checking in before 08:00 wait until opening; booked patients arriving before or after 18:00 are accepted if their slot is within the clinic day. Ordinary staff stop accepting new patients at shift end and finish only the active patient. One designated **authorized closer** per station (ending at 18:00) continues accepting patients after closing until the station and upstream pipeline clear.
- **Physician dispatch policies (`phase2/policies.py`):**
  - `Q0` (**FIFO**): Standard first-in, first-out at the physician station (used for all capacity, scheduling, and stress-testing comparisons).
  - `Q1` (**Appointment priority**): Opens call eligibility 15 minutes before the appointment slot; prioritizes on-time patients (including a 10-minute check-in grace window) by scheduled slot ahead of patient-late arrivals.
  - `Q2` (**Weighted Round Robin**): Alternates 2 first-visit slots to 1 return-visit slot (assuming 35% return visits), prioritizing on-time patients within each class.
  - `Q3` (**Missed-call reinsertion**): Under an assumed 10% missed-call rate (10-minute recheck delay, up to 3 calls), reinserts returning missed-call patients behind two eligible patients of the same visit class and punctuality tier.
  - `Q4` (**Waiting-time protection**): Overrides round-robin selection whenever an eligible patient's physician wait reaches 30 minutes, serving the earliest-arriving protected patient without advancing the round-robin cursor.
- **Common Random Numbers (CRN):** Deterministic `SeedSequence` streams indexed by `(seed, calendar_day, replication, stream_id)` generate immutable patient cohorts before simulation so every staffing schedule and dispatch rule is evaluated on identical paired arrivals and service durations.

## Workforce Scheduling Optimization

Staffing is formulated as an employee-level mixed-integer linear program (`phase3/optimizer.py`) coupled with SimPy evaluation (`phase3/experiments.py`). Dedicated role pools (3 Registration, 3 Vitals, 8 Physician) decompose the daily plan into three exact role subproblems solved with `scipy.optimize.milp` (HiGHS 1.8.0, 0% MIP gap tolerance, 15-second limit).

Let $x_{is} \in \{0,1\}$ indicate whether employee $i$ is assigned legal shift template $s$, where templates enforce 4–8 net hours, at most 5 continuous hours without a break, and one 30-minute unpaid break (with at least 2 hours on each side) whenever net work exceeds 5 hours. Let $a_{srt} \in \{0,1\}$ indicate active on-duty coverage in half-hour bin $t \in \{1,\dots,20\}$ for role $r$, and let $c_{is}$ be the scheduled shift cost:

$$\min_{x} \sum_{i,s} c_{is} x_{is}$$

subject to:

$$\sum_{s} x_{is} \le 1 \quad \forall i \qquad \text{(at most one shift per employee)}$$

$$\max(1, d_{rt}) \le \sum_{i,s} a_{srt} x_{is} \le \text{cap}_r \quad \forall r, t \qquad \text{(half-hour coverage and concurrency limits)}$$

$$\sum_{i,s} \text{auth}_{isr} x_{is} \ge 1 \quad \forall r \qquad \text{(at least one authorized 18:00 closer per role)}$$

$$x_{is} \in \{0,1\} \quad \text{for eligible } (i, s) \text{ pairs respecting skills and availability.}$$

A lexicographic secondary weight breaks cost ties by minimizing headcount. Across 148 MILP calls during development, 146 solved to proven optimality (max relative gap $< 3 \times 10^{-15}$) and 2 proved infeasible (full-day double registration/vitals under a 3-person pool).

**Simulation-guided feedback loop:** Initial half-hour coverage targets $d_{rt}$ are estimated from uncongested workload at an 85% target utilization parameter, producing **B3** (19.5 physician-hours). Each iteration evaluates candidate rosters in SimPy on the development panel, scores half-hour congestion pressure (weighted mean queue, bin-end backlog, pending work, and excess released work), and proposes coverage reductions (when feasible) or targeted 1-hour additions (when infeasible), re-solving the MILP and keeping only feasible moves that reduce expected total cost (regular pay + 1.5× overtime). After four iterations, no cheaper feasible neighbor existed.

> **Optimality scope:** Each MILP subproblem is solved to proven global optimality for its given coverage vector $d_{rt}$ and scheduled-cost objective. However, the outer simulation-optimization feedback loop is a finite heuristic search over 112 evaluated legal rosters on development dates and does **not** prove a globally optimal schedule over the full stochastic simulation space.

## Experimental Results

Development screened **112 legal employee rosters** (including legal realizations of 82 historical staffing policies plus feedback-generated candidates) on **40 development dates × 12 replications** (2022–2024). All candidate rosters, selection criteria, and hashes were frozen before evaluation on **50 independent validation dates × 30 replications** (2025; 1,500 simulated days and 49,880 completed visits per roster).

| Employee Roster | Physician-Hours | Expected Cost / Day | Mean Wait (min) | P95 Wait (min) | Wait > 30 min | One-Sided 95% UCB |
|---|---:|---:|---:|---:|---:|---:|
| R0 · Single physician all day (reference) | 10.0 | 70.35 | 23.33 | 70.40 | 31.04% | 32.81% |
| B0 · Two physicians all day | 20.0 | 108.82 | 3.64 | 17.83 | 1.32% | 1.47% |
| B1 · Historical 2–1–2 | 18.0 | 101.08 | 5.36 | 24.73 | 3.14% | 3.44% |
| B2 · Best re-screened historical (1–2–2) | 16.0 | 92.25 | 9.33 | 39.95 | 9.47% | 10.21% |
| B3 · Initial MILP (Iteration 1) | 19.5 | 106.84 | 3.74 | 18.18 | 1.38% | 1.52% |
| **B4 · MILP with feedback (Selected)** | **14.0** | **85.33** | **9.79** | **38.00** | **9.02%** | **9.51%** |

*Data: [validation.csv](results/optimization/validation.csv), [intervals.csv](results/optimization/intervals.csv), [rosters.csv](results/optimization/rosters.csv). Wait includes all three queues and pre-opening waiting; excludes service and transfers. Service targets: wait > 30 min ≤ 10% and P95 ≤ 45 min.*

**Why B4 was selected:**
- On development dates, B4 (`S185`) achieved the lowest expected daily labor cost (85.37) among all 69 SLA-feasible legal candidates.
- On frozen validation dates, B4 saved **23.49 cost units/day (21.59%)** over B0, **15.75 units/day (15.58%)** over B1, and **6.92 units/day (7.50%)** over B2, while meeting both point-estimate and one-sided 95% UCB checks (P95 UCB = 38.83 min ≤ 45 min; violation-rate UCB = 9.51% ≤ 10%).
- **B2** passed on point estimate (9.47%) but failed the one-sided 95% UCB check (10.21% > 10%) while costing more and using 2 more physician-hours than B4.
- Sensitivity checks on development dates confirmed that B4 remains the selected roster across physician relative wage rates from 2 to 8 and overtime multipliers from 1.25× to 2.0×; only large short-shift premiums (25%–50%) shift the optimal shift structure ([cost_sensitivity.csv](results/optimization/cost_sensitivity.csv)). **B1** remains a validated lower-wait alternative when clinics require wider SLA headroom.

## Key Operational Insights

1. **Marginal staffing returns differ sharply by station.** Adding one matched four-hour reinforcement shift (10:00–14:00) on top of legal baseline R0 reduced mean total wait by **0.26 minutes** for Registration (0.064 min per cost unit), **1.27 minutes** for Vitals (0.212 min/cost unit), and **11.38 minutes** for Physician Consultation (0.727 min/cost unit) ([resource_returns.csv](results/optimization/resource_returns.csv)). Under these baseline conditions, physician capacity dominates waiting-time reduction; the break-even relative physician wage for equal wait-saved-per-cost against Vitals is 13.49× Registration (9.00× Vitals), above the 2–8× range tested.
2. **Expanding upstream capacity can transfer congestion downstream.** In the Phase 2 morning-peak scenario (`D3`), adding a second vitals nurse to `R0` (`R0` → `R2`) cut vitals waiting from **12.77 to 0.84 minutes**, but pushed physician waiting up from **92.52 to 100.51 minutes** ([kpis.csv](results/simulation/kpis.csv)). Similarly, with two physicians (`R3` → `R4`), adding a second vitals nurse lowered overall >30 min waits from 35.07% to 21.23% while raising physician waiting from 10.64 to 14.06 minutes. Upstream speedup must be evaluated jointly with downstream capacity.
3. **Arrival concentration is more destructive than higher daily volume.** Under frozen schedule B4, compressing the same daily volume (32.73 visits/day) into the morning (`S3`, raising pre-10:00 arrivals from 22.55% to 53.46%) produced a **57.32-minute mean wait** and **68.21%** waiting > 30 min. By contrast, a **+30.34% volume surge** spread across the day (`S1`, 42.66 visits/day) produced a **20.44-minute mean wait** and **26.43%** waiting > 30 min ([stress_summary.csv](results/contingency/stress_summary.csv)). Moreover, `S3` ended early (mean clear time 17:39, only 0.37 overtime hours), showing that end-of-day overtime hides severe morning congestion.
4. **Closing authorization is a structural single point of failure.** When B4's closing physician (`D03`, 14:00–18:00) was absent without intervention, **8,462 simulated visits remained unfinished** across all 1,500 simulated days (5.64 unfinished/day). Dispatching an ordinary replacement (`D04`, covering 14:00–18:00 without closing authorization) yielded a seemingly passing 7.96% >30 min rate among *completed* visits, yet still left **1,424 visits unfinished** across 999 days. Only an explicitly authorized replacement (`D05`) restored 100% completion ([stress_summary.csv](results/contingency/stress_summary.csv)).

## Queueing-Theoretic Enhancement ($M_t/G/\infty$ Offered Load)

To test whether classical time-varying infinite-server queueing theory improves workforce planning without duplicating existing logic, we audited Phase 3's initial capacity estimator (`phase3/optimizer.py:workload`) and built an independent **Empirical Infinite-Server Offered Load** module ([`queueing_analysis/infinite_server.py`](queueing_analysis/infinite_server.py); full analysis in [docs/offered_load_analysis.md](docs/offered_load_analysis.md)).

- **Why it differs from Phase 3's original heuristic:** The original Phase 3 estimator credits each patient's full service duration to the starting half-hour bin, applies a pathwise finite-capacity carryover approximation, and folds post-18:00 work into the `17:30–18:00` bin. The infinite-server estimator instead computes exact service-interval overlaps $\max(0, \min(b, t+\Delta) - \max(a, t))$ across all three tandem nodes (`Registration → Vitals → Doctor`), tracks post-18:00 residual work separately (exact pathwise conservation error $\le 2.27 \times 10^{-13}$), and captures downstream peak lag cleanly without injecting queueing carryover.
- **Appointment-system boundary (non-Poisson check):** While classical $M_t/G/\infty$ yields $N(t) \sim \text{Poisson}(m(t))$, empirical dispersion checks show that scheduled appointment arrivals produce **underdispersed** occupancy ($\text{Var}(N(t)) / \mathbb{E}[N(t)] = 0.785$ at the physician station in `D0`, vs. `1.001` and `1.015` in analytical $M/M/\infty$ and $M/D/\infty$ benchmarks). The model therefore uses the infinite-server expected offered load $\bar{m}_{r,k}$ with the exact Phase 3 utilization conversion rule ($d_{r,k} = \text{clip}(\lceil \bar{m}_{r,k} / 0.85 \rceil, 1, \text{cap}_r)$) without claiming a Poisson marginal distribution or asymptotic square-root staffing.
- **Controlled CRN comparison (50 newly frozen 2025 holdout dates × 30 reps = 1,500 days/scenario):** Changing *only* the initial workload estimator while holding the MILP, shift templates, prices, and SimPy feedback loop identical:

| Scenario | Method | Init Doctor Hrs | MILP / SimPy Calls | Final Doctor Hrs | Holdout Cost / Day | Holdout P95 (min) | Holdout Wait > 30m (95% UCB) |
|---|---|---:|---|---:|---:|---:|---:|
| D0 · Normal | Original (Phase 3) | 19.5 | 45 / 34 | 14.0 | 85.17 | **37.35** | **8.56% (9.04%)** |
| D0 · Normal | Infinite-Server ($M_t/G/\infty$) | **18.5** | **41 / 32** | 14.0 | **84.82** | 39.33 | 9.59% (10.16%) |
| D1 · +30% Demand | Original (Phase 3) | 20.0 | **27 / 25** | 18.0 | 102.75 | 39.97 | 9.77% (10.32%) |
| D1 · +30% Demand | Infinite-Server ($M_t/G/\infty$) | **19.5** | 38 / 33 | **17.5** | **100.06** | **38.36** | **9.27% (9.78%)** |
| D3 · AM Peak | Original (Phase 3) | 19.5 | 42 / 29 | 17.0 | 97.86 | 38.82 | 10.32% (11.28% · FAIL) |
| D3 · AM Peak | Infinite-Server ($M_t/G/\infty$) | **17.5** | **32 / 19** | **16.5** | **96.35** | **35.85** | **8.89% (9.70% · PASS)** |

*Data: [development_comparison.csv](results/queueing/development_comparison.csv), [holdout_evaluation.csv](results/queueing/holdout_evaluation.csv), [holdout_paired.csv](results/queueing/holdout_paired.csv). On flat baseline demand (`D0`), both methods reach 14.0 physician-hours and Phase 3's frozen `B4` retains wider SLA headroom; under +30% volume (`D1`) and morning surge (`D3`), the infinite-server initialization delivers lower final holdout cost, lower P95 wait, compliant UCBs, and 34.5% fewer SimPy evaluations in `D3`.*

![Time-varying infinite-server offered load across Registration, Vitals, and Doctor](figures/09_offered_load.png)

![Controlled comparison of Original Phase 3 vs Infinite-Server capacity estimation](figures/10_capacity_comparison.png)

## Operational Stress Testing

Phase 4 stress-tested frozen rosters `B0`, `B1`, and `B4` on an independent **50-date × 30-replication** panel (2025 dates disjoint from Phases 2 and 3) across three operational shocks:
- **S1 (+30% demand growth):** Independent Poisson arrivals added uniformly over 08:00–18:00 (+30.34% realized volume, 42.66 visits/day).
- **S2 (Unscheduled physician absence):** Removing each scheduled physician individually (`D01`, `D02`, `D03`) with 30-minute pre-shift notice.
- **S3 (Morning arrival concentration):** Same total visits as normal day `S0` (32.73/day), with 53.46% arriving before 10:00.

Four contingency classes were compared under strict causal information rules: `A0` (no intervention), `A1` (day-ahead fixed 08:00–12:00 reinforcement), `A2` (causal real-time threshold dispatch checking physician queue every 15 minutes, triggering on two consecutive checks with $\ge 3$ waiting or longest wait $\ge 20$ min, with a 30-minute minimum lead and 4-hour shift ending by 18:00), and `A3` (day-ahead fallback to full `B1` or `B0`).

| Response Policy | S1 (+30% Growth) Wait > 30 min | S1 Mean Wait / Cost | S3 (AM Concentration) Wait > 30 min | S3 Mean Wait / Cost | Passes Both Targets? |
|---|---:|---:|---:|---:|---|
| B4 · No intervention (`A0`) | 26.43% | 20.44 min / 87.94 | 68.21% | 57.32 min / 83.06 | Fails S1 & S3 |
| B4 · Fixed reinforcement 08:00–12:00 (`A1`) | 17.44% | 14.92 min / 103.98 | 26.80% | 20.38 min / 98.86 | Fails S1 & S3 |
| B4 · Real-time threshold dispatch (`A2`, 30-min lead) | 14.61% | 13.29 min / 101.55 | 52.42% | 32.60 min / 98.71 | Fails S1 & S3 |
| Day-ahead fallback to `B1` (`A3`) | 12.08% | 11.77 min / 102.95 | 34.27% | 25.64 min / 99.15 | Fails S1 & S3 |
| Day-ahead fallback to `B0` (`A3`) | **4.99%** | **7.55 min / 110.72** | 32.63% | 23.35 min / 106.83 | **Passes S1** · Fails S3 |

*Data: [stress_summary.csv](results/contingency/stress_summary.csv), [dispatch_audit.csv](results/contingency/dispatch_audit.csv), [absence_coverage.csv](results/contingency/absence_coverage.csv).*

**Critical stress-test findings (including failures):**
- **S1 (+30% growth):** Only day-ahead fallback to **B0** met both service limits (4.99% > 30 min, 29.99 min P95). Real-time dispatch (`A2`) cut violations from 26.43% to 14.61% (damage mitigation), but did not restore SLA compliance because 134 alerts occurred too late for a legal 4-hour shift before 18:00 and substantial waiting accrued before the backup arrived.
- **S3 (Morning concentration):** **No tested response restored SLA compliance.** Even with pre-scheduled morning reinforcement (`A1`, the best tested option at 26.80% > 30 min), single-nurse vitals waiting remained 12.46 minutes; reactive dispatch (`A2`) arrived at an average clock time of 10:02 after 477 patient-minutes of total waiting had already accumulated.
- **S2 (Physician absence on B4):** Uncovered absences of `D01` (08:00–12:00) or `D02` (10:30–17:00) drove >30 min waits to 67.74% and 68.07%; on-time shift replacement restored normal SLA compliance, whereas a 30-minute delayed replacement failed for `D01` (10.08% > 30 min) but passed for `D02` (8.83%). Absence of closing physician `D03` (14:00–18:00) required an **authorized** replacement (`D05`) to prevent unfinished visits.
- **Normal-day cost of standing dispatch:** On normal days (`S0`), B4's base schedule cost **85.32** relative units/day (versus 85.33 on the separate Phase 3 validation panel). Leaving real-time dispatch (`A2`, 30-min lead) permanently enabled on normal days triggered alerts on 69.27% of days and executed on 55.87%, raising expected daily cost from **85.32 to 94.30** (+8.99 units/day). Standing dispatch should therefore not be confused with B4's base operating cost.

## Selected Visualizations

The three core decision charts below summarize the recommended employee schedule, independent validation against baselines, and the development cost–service trade-off (the Shift Gantt chart also appears in the Executive Summary above):

![Independent validation comparing B0 through B4 on physician-hours, daily labor cost, mean wait, and SLA violation rate](figures/05_staffing.png)

![Development cost-service Pareto frontier across 112 legal employee rosters with recommended roster B4 highlighted](figures/06_pareto.png)

Additional curated visuals included in `figures/` and discussed in the technical and management reports:
- [Value Stream Map (RFID Sample B)](figures/01_value_stream.png) — station waiting, service, and transfer breakdown across 473 observed visits
- [Marginal Resource Intervention Gains](figures/02_resource_intervention.png) — paired waiting-time savings per added staff member across demand scenarios D0–D3
- [Time-Varying Demand vs. Staffing](figures/04_demand_staff.png) — half-hour workload against planned B4 headcount across all three stations
- [Frozen Rosters Under Demand Stress](figures/07_stress.png) — B0, B1, and B4 under normal demand (S0), +30% growth (S1), and morning concentration (S3)
- [Contingency Response Comparison](figures/08_response.png) — day-ahead fallback, fixed reinforcement, and live threshold dispatch under S1 and S3
- [Time-Varying Infinite-Server Offered Load](figures/09_offered_load.png) — uncongested pointwise $m(t)$, 30-min interval average, downstream peak lag, and post-18:00 residual work across all three nodes
- [Capacity Estimation Comparison](figures/10_capacity_comparison.png) — Original Phase 3 vs. $M_t/G/\infty$ offered-load initial demand shifts, MILP/SimPy effort, and frozen holdout cost & SLA across D0, D1, and D3

## Repository Structure

| Path | Description |
|---|---|
| [demo.py](demo.py) | Standalone single-day synthetic demonstration (32 fictional visits; no private inputs required) |
| [phase0_audit.py](phase0_audit.py), [phase1_calibration.py](phase1_calibration.py) | Local private-input auditing, SHA-1 blob checks, and RFID/Medscheduler calibration |
| [phase2/](phase2/) | SimPy three-station engine, dispatch policies (`Q0`–`Q4`), analytical M/M/c checks, and capacity experiments |
| [phase3/](phase3/) | Legal shift template generator, HiGHS MILP optimizer, `PaidWorker` accounting, feedback loop, and validation |
| [phase4/](phase4/) | Stress scenarios (`S0`–`S3`), causal dispatch adapter, finite-shift clearance replay, and holdout verification |
| [queueing_analysis/](queueing_analysis/) | Empirical $M_t/G/\infty$ offered-load estimator, $M/M/\infty$ & $M/D/\infty$ analytical checks, controlled comparison, and unit tests |
| [value_stream.py](value_stream.py) | Reproducible script rendering the English value stream figure from reviewed aggregate CSVs |
| [inputs/](inputs/) | Extracted historical policy curves (`policies.csv`, 82 definitions) and excluded calendar dates (`excluded_dates.csv`, 100 dates) |
| [results/](results/) | Reviewed aggregate CSV outputs organized under `calibration/`, `simulation/`, `optimization/`, `contingency/`, and `queueing/` |
| [figures/](figures/) | Ten curated high-resolution PNG figures (all English) |
| [docs/](docs/) | [Final Project Report](docs/final_project_report.md), [Methodology](docs/methodology.md), [Offered Load Analysis](docs/offered_load_analysis.md), [Management Summary](docs/management_summary.md), [Data Sources](docs/data_sources.md), [Reproducibility](docs/reproducibility.md), and [Limitations](docs/limitations.md) |
| [data/README.md](data/README.md) | Local private-data directory layout and exclusion policy |
| `test_phase0_audit.py`, `test_phase1_calibration.py`, `phase*/test_phase*.py`, `queueing_analysis/test_infinite_server.py` | Automated unit, invariant, accounting, analytical queueing, and delivery-lock test suites (101 tests total) |

## Quick Start

Verified on **64-bit CPython 3.13** (Windows PowerShell). The public demonstration and unit/invariant tests require no private data.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe demo.py
.\.venv\Scripts\python.exe -B -m unittest discover -v
```

On macOS or Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.

- **What `demo.py` does:** Solves one illustrative half-hour coverage request using the study's exact `Planner` MILP, runs 32 fictional patients with four hand-written duration patterns through `phase4.adapter.full_day` (SimPy + `PaidWorker`), verifies shift legality and payroll conservation, and prints the resulting shift table and aggregate KPIs. **Demo outputs are purely synthetic and illustrative—they do not estimate or reproduce the formal research results.**
- **Full research reproduction:** Obtain the third-party datasets independently and follow the step-by-step private workflow in [docs/reproducibility.md](docs/reproducibility.md) and [docs/data_sources.md](docs/data_sources.md). Never substitute demo inputs for `phase1/phase2_parameters.json`.

## Reproducibility and Validation

- **Deterministic seeding and paired evaluation:** Each phase uses explicit `numpy.random.SeedSequence` streams (`20261221` for Phases 1–2, `20261222` for Phase 3, `20261224` for Phase 4). Common random numbers pair every schedule against identical patient cohorts on each date and replication.
- **Temporal and panel isolation:** Phase 3 development (40 dates, 2022–2024), Phase 3 validation (50 dates, 2025), and Phase 4 validation (50 disjoint 2025 dates) exclude all Phase 2 dates and the 100 legacy sampled dates (`inputs/excluded_dates.csv`). SHA-256 lock files verify that frozen schedules and source hashes do not change before validation runs.
- **Date-clustered bootstrap inference:** All confidence intervals and one-sided 95% upper confidence bounds resample whole dates (4,000 draws), keeping all within-day replications and paired strategies together.
- **Analytical and conservation verification:** Steady-state M/M/1 and M/M/3 benchmarks match Erlang C theory within **1.07% maximum relative error** across 12 metrics (`p_wait`, `mean_wait`, `Lq`, `L`, `utilization`, and Little's Law check; [theory.csv](results/simulation/theory.csv)). Finite-day runs enforce patient conservation, elapsed-time decomposition, non-overlapping staff schedules, paid-hours reconciliation, and causal pre-trigger prefix identity for live dispatch.
- **Automated testing:** The full internal research workspace passes all **101 automated tests** (91 core Phase 0–4 tests + 10 infinite-server offered-load and analytical queueing tests). In a clean public release checkout (without private source files or full-run `phase*/results/` artifacts), the suite reports **83 passed and 18 explicitly skipped** (`unittest` skip conditions mark tests requiring private inputs or local full-run locks; no tests are deleted or weakened).

## Limitations

- **Synthetic demand and cross-source calibration:** Appointment schedules and check-in offsets come from a synthetic generator (`medscheduler`), while service and transfer durations come from a separate hospital's 29-day RFID sample (473 visits). Combining them creates a disciplined benchmark scenario, not a verified digital twin of a single clinic.
- **Assumed operational and economic parameters:** Hourly wage ratios (1 : 1.5 : 4), 1.5× overtime pricing, 30-minute unpaid breaks, 4–8 hour shift rules, zero standby retainers, 10% / 45-minute service limits, and standby response leads are modeling assumptions.
- **No external hospital validation or live deployment:** Holdout validation tests temporal generalization within the synthetic calendar under a fixed input model; it does not establish clinical performance in a real outpatient department.
- **Heuristic outer search:** Individual MILP subproblems are solved to optimality for fixed coverage targets, but the simulation-feedback loop does not prove global optimality across all possible rosters.
- **Unmodeled disruptions and probabilities:** Phase 4 evaluates conditional shock responses without estimating annual shock probabilities, patient balking/reneging, physician-specific service speeds, room-capacity limits, or multi-stage vitals reinforcement.

See [docs/limitations.md](docs/limitations.md) for a detailed scope and risk assessment.

## Data Sources and References

### External Data Sources
- **Outpatient Scheduling Dataset (Synthetic Demand):** Carolina González Galtier, `outpatient-scheduling-dataset` (generated via `medscheduler` v0.2.2), GitHub snapshot `83646c2487cf7c4449300f4e8ef2ac61d10fd224` — [github.com/carogaltier/outpatient-scheduling-dataset](https://github.com/carogaltier/outpatient-scheduling-dataset) (`medscheduler` generator licensed under MIT).
- **RFID Timestamp & Survey Dataset:** Saria Safdar (2021), *RFID timestamp and electronic survey data for patient experience*, Mendeley Data, V1 — DOI: [10.17632/r8fx32jpzy.1](https://doi.org/10.17632/r8fx32jpzy.1) · [data.mendeley.com/datasets/r8fx32jpzy/1](https://data.mendeley.com/datasets/r8fx32jpzy/1) (CC BY 4.0; raw files excluded from this repository).
- **NAMCS 2019 Public Use Data File (External Reference Only):** National Center for Health Statistics (NCHS), Centers for Disease Control and Prevention (CDC) — [ftp.cdc.gov/pub/Health_Statistics/NCHS/Dataset_Documentation/NAMCS/2019/](https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Dataset_Documentation/NAMCS/2019/) (subject to Section 308(d) of the Public Health Service Act; statistical analysis only, no re-identification).

### Methodological References
- Little, J. D. C. (1961). A Proof for the Queuing Formula: $L = \lambda W$. *Operations Research*, 9(3), 383–387. DOI: [10.1287/opre.9.3.383](https://doi.org/10.1287/opre.9.3.383).
- Efron, B. (1979). Bootstrap Methods: Another Look at the Jackknife. *The Annals of Statistics*, 7(1), 1–26. DOI: [10.1214/aos/1176344552](https://doi.org/10.1214/aos/1176344552).
- Huangfu, Q., & Hall, J. A. J. (2018). Parallelizing the dual revised simplex method (HiGHS). *Mathematical Programming Computation*, 10, 119–142. DOI: [10.1007/s12532-017-0130-5](https://doi.org/10.1007/s12532-017-0130-5).

### Licensing Notice
Original source code and documentation in this repository are released under the [MIT License](LICENSE). Code licensing is strictly independent of third-party datasets and libraries, which retain their respective licenses and terms of use (see [docs/data_sources.md](docs/data_sources.md)).
