# Final Project Report: Outpatient Operations Optimization

**Discrete-Event Simulation, Employee-Level Workforce Scheduling, and Operational Resilience**

> **Document scope:** Technical synthesis of Phases 0–4 based on the frozen research pipeline and reviewed aggregate outputs. No new experiments were run during release preparation. All numerical results are drawn directly from verified CSV exports under [`results/`](../results/).

---

## 1. Executive Synthesis

This study evaluates how an appointment-based outpatient clinic operating from 08:00 to 18:00 across three sequential stations—**Registration**, **Vitals**, and **Physician Consultation**—can reduce daily labor cost without violating patient waiting-time targets, and how the resulting schedule performs under operational disruptions.

Key findings across the four-phase pipeline:

1. **Empirical process structure (Phase 0 & Phase 1):** Across **473 audited RFID visits** spanning 29 collection dates (Sample B), mean end-to-end visit lead time was **65.01 minutes** (29.99 min waiting, 26.44 min service, 8.58 min inter-station transfer). Physician consultation carried the largest *absolute* waiting burden (15.29 min), while Vitals carried the highest *relative* waiting share within stage (60.95%; 1.561 waiting-to-service ratio).
2. **Capacity intervention & queueing dynamics (Phase 2):** Across **34,200 simulated operating days** and **1,288,426 simulated visits** (deduplicated), adding physician capacity dominated waiting reductions under baseline and stressed demand (+30%, +60%, and morning arrival concentration). Expanding upstream Vitals capacity without matching physician capacity shifted queues downstream during morning surges.
3. **Workforce scheduling optimization (Phase 3):** Combining an employee-level HiGHS MILP (738 legal shift templates; 3,444 binary variables across three roles) with SimPy feedback screened 112 legal employee rosters on 40 development dates (2022–2024). On 50 independent frozen validation dates (2025; 1,500 simulated days, 49,880 completed visits per roster), the selected seven-employee schedule **B4** (`S185`) reduced expected daily labor cost by **21.59%** (108.82 → 85.33 relative units) and scheduled physician-hours by **30%** (20 → 14 hours) relative to executable all-day two-physician baseline **B0**. Mean total wait rose from **3.64 to 9.79 minutes** (+6.15 min), while both service targets passed point and one-sided 95% upper confidence bound (UCB) checks (9.02% > 30 min, UCB 9.51% ≤ 10%; P95 38.00 min, UCB 38.83 min ≤ 45 min).
4. **Operational resilience & contingency limits (Phase 4):** On a disjoint 50-date 2025 holdout panel, **B4** proved fragile to unmitigated shocks: +30% volume growth (`S1`) drove > 30 min waits to 26.43% (only day-ahead fallback to **B0** restored compliance at 4.99%), morning arrival concentration (`S3`) drove > 30 min waits to 68.21% (**no tested response restored compliance**), and losing B4's closing physician (`D03`) without an *authorized* closing replacement (`D05`) left 1,424 to 8,462 simulated visits unfinished.

---

## 2. Data Foundation and Process Calibration (Phases 0–1)

### 2.1 Synthetic Appointment Calendar (Demand)

Appointment demand derives from the pinned `medscheduler` v0.2.2 snapshot (`appointments.csv`, `slots.csv`), spanning 2,609 weekdays (2016–2025) with 40 fifteen-minute slots per day (08:00–17:45). Historical analysis before `2025-12-01` covers 2,586 days ([`calendar.csv`](../results/calibration/calendar.csv)):

| Calendar Metric | All 2,609 Days | Historical 2,586 Days | Historical Daily Mean |
|---|---:|---:|---:|
| Published slots | 104,360 | 103,440 | 40.00 |
| Booking records (incl. cancellations) | 110,508 | 110,306 | 42.66 |
| Cancelled records | 17,840 | 17,816 | 6.89 |
| Resolved bookings (attended + no-show) | 92,033 | 92,033 | 35.59 |
| Attended check-ins | 85,380 | 85,380 | 33.02 |
| No-shows | 6,653 | 6,653 | 2.57 |

Conditional attendance among resolved bookings was **92.77%** (no-show rate 7.23%). Because 7,635 slots contained multiple historical records (rebookings after cancellation), raw booking rows overcount arrivals; stochastic demand therefore samples only resolved, non-cancelled daily rosters and draws attendance and empirical check-in offsets by `(weekday, period)` cell (`08:00–12:00`, `12:00–15:00`, `15:00–18:00`).

### 2.2 Empirical Value Stream and Duration Calibration (RFID)

From 500 raw rows (`RFID data.xlsx`, Sample A), stepwise auditing removed 2 exact duplicates, 1 cross-day record, 22 records with negative intervals, and 2 extreme duration outliers (> 360 min stage or > 480 min total), yielding **Sample B (n = 473, 29 days)**. Strict Sample C (**n = 376**) additionally removed 24 zero-minute service rows, 50 shared-track rows across distinct IDs, and 23 repeated/missing ID rows.

![Value stream map for RFID Sample B](../figures/01_value_stream.png)

| Stage / Component (Sample B, n = 473) | Mean (min) | SD (min) | Median (min) | P90 (min) | P95 (min) |
|---|---:|---:|---:|---:|---:|
| Registration waiting | 3.71 | 5.51 | 2.0 | 10.0 | 15.0 |
| Registration service | 3.41 | 2.85 | 3.0 | 7.0 | 9.0 |
| Registration → Vitals transfer | 4.58 | 10.68 | 2.0 | 9.0 | 20.8 |
| Vitals waiting | 10.99 | 15.89 | 6.0 | 25.0 | 35.4 |
| Vitals service | 7.04 | 5.77 | 6.0 | 13.0 | 16.0 |
| Vitals → Physician transfer | 4.00 | 7.50 | 1.0 | 10.0 | 14.0 |
| Physician waiting | 15.29 | 18.50 | 9.0 | 39.8 | 53.0 |
| Physician service | 15.99 | 8.94 | 15.0 | 26.0 | 32.4 |
| **Total waiting** | **29.99** | **24.95** | **22.0** | **67.0** | **83.4** |
| **Total service** | **26.44** | **11.60** | **25.0** | **41.0** | **47.0** |
| **Total transfer** | **8.58** | **13.65** | **4.0** | **20.0** | **30.8** |
| **Total lead time** | **65.01** | **32.93** | **59.0** | **108.0** | **125.4** |

*Source: [`flow.csv`](../results/calibration/flow.csv).*

Leave-one-date-out cross-validation across all 29 dates ([`fit_validation.csv`](../results/calibration/fit_validation.csv)) showed that empirical discrete distributions and flexible right-skewed parametric mixtures (Gamma for physician service, Lognormal for vitals) strongly outperformed Exponential assumptions (which severely inflated P95 tail errors: 19.80 min MAE vs. 7.79 min for Gamma on physician service). Because within-visit durations exhibit positive dependence (e.g., Spearman $\rho = 0.366$ between the two transfers), the baseline simulator samples the five non-waiting durations **jointly** from Sample B's empirical frequency table. Historical RFID waits are never sampled as inputs.

External benchmarking against **NAMCS 2019** ([`namcs_reference.csv`](../results/calibration/namcs_reference.csv)) confirmed comparable relative dispersion ($\text{CV} = 0.559$ in RFID B vs. $0.551$ in unweighted non-imputed NAMCS, $n = 5,487$), while NAMCS reported longer means (22.56 min overall; 20.35 min primary care `SPECCAT=1`, $n = 2,031$) due to differing boundary definitions and 5-minute reporting heaping.

---

## 3. Three-Station Simulation & Capacity Findings (Phase 2)

### 3.1 Analytical Verification

Before evaluating clinic scenarios, the SimPy core was verified against exact steady-state Erlang C formulas (`M/M/1` and `M/M/3` at $\mu = 1$, $\rho = 0.75$; 20 replications × 50,000-minute observation windows after 5,000-minute warm-up; [`theory.csv`](../results/simulation/theory.csv)):

| Queueing Benchmark | Metric | Analytical | Simulated Estimate | 95% CI | Rel. Error |
|---|---|---:|---:|---|---:|
| M/M/1 | Wait probability | 0.7500 | 0.7478 | [0.7451, 0.7505] | 0.30% |
| M/M/1 | Mean wait | 3.0000 | 2.9679 | [2.8949, 3.0409] | **1.07%** |
| M/M/1 | Mean queue $L_q$ | 2.2500 | 2.2268 | [2.1687, 2.2849] | 1.03% |
| M/M/3 | Wait probability | 0.5678 | 0.5669 | [0.5644, 0.5694] | 0.16% |
| M/M/3 | Mean wait | 0.7570 | 0.7528 | [0.7386, 0.7670] | 0.56% |
| M/M/3 | Mean queue $L_q$ | 1.7033 | 1.6935 | [1.6604, 1.7266] | 0.57% |

All 12 analytical checks passed with maximum relative error **1.07%** (tolerance 5.0%).

### 3.2 Capacity Interventions Across Demand Scenarios

Phase 2 evaluated six full-day staffing templates (`R0` = 1/1/1 through `R5` = 2/2/2) across four demand regimes—`D0` (baseline, 32.94/day), `D1` (+30% Poisson volume, 42.97/day), `D2` (+60% volume, 52.87/day), and `D3` (morning arrival concentration, 32.94/day)—over 30 stratified dates × 30 replications ([`kpis.csv`](../results/simulation/kpis.csv)):

| Staffing (Reg/Vit/Doc) | D0 Mean Wait (min) | D0 > 30 min | D1 (+30%) Mean Wait | D2 (+60%) Mean Wait | D3 (AM Peak) Mean Wait | D3 Doctor Wait |
|---|---:|---:|---:|---:|---:|---:|
| R0 (1/1/1) | 24.85 | 32.83% | 72.88 | 139.37 | 106.87 | 92.52 |
| R1 (2/1/1) | 24.27 | 32.00% | 71.97 | 138.26 | 105.61 | 92.64 |
| R2 (1/2/1) | 21.94 | 28.21% | 68.97 | 135.40 | 102.93 | **100.51** |
| R3 (1/1/2) | 3.88 | 1.57% | 8.30 | 15.38 | 24.99 | 10.64 |
| R4 (1/2/2) | 1.80 | 0.17% | 4.15 | 8.47 | 16.48 | **14.06** |
| R5 (2/2/2) | 1.42 | 0.16% | 3.44 | 7.37 | 15.20 | 14.04 |

![Marginal waiting savings per added staff member across D0–D3](../figures/02_resource_intervention.png)

Two structural results emerged:
1. **Physician dominance:** Moving `R0 → R3` saved **20.97 min** of mean wait in `D0`, **64.57 min** in `D1`, **123.99 min** in `D2`, and **81.88 min** in `D3`—far exceeding Registration (`R0 → R1`: 0.58–1.25 min) or Vitals (`R0 → R2`: 2.91–3.98 min).
2. **Downstream queue transfer:** Under morning concentration (`D3`), expanding Vitals (`R0 → R2`) cut Vitals wait from 12.77 to 0.84 min but *increased* Physician wait from 92.52 to 100.51 min (+7.99 min). Even with two physicians (`R3 → R4`), adding a Vitals nurse reduced overall > 30 min waits (35.07% → 21.23%) while increasing Physician wait from 10.64 to 14.06 min.

### 3.3 Physician Dispatch Policies and Duration Input Sensitivity

Under baseline `R0` with 35% return visits and 10% missed-call probability (`Q0`–`Q4`; [`kpis.csv`](../results/simulation/kpis.csv)), dispatch rules primarily redistributed waiting across patient subgroups rather than reducing aggregate wait (all five policies stayed between 26.83 and 27.15 min mean total wait):
- `Q1` (appointment priority) penalized patient-late arrivals (+36.99 min physician wait vs. `Q0`) for a minor gain among on-time arrivals (−0.45 min).
- `Q2` (2:1 weighted round robin) shifted wait from first-visit to return-visit patients.
- `Q4` (30-min wait protection) trimmed extreme P95 tails relative to `Q3` (79.46 vs. 87.15 min total P95) at the expense of raising total > 30 min share (36.57% vs. 32.51%) because protection activates only after the 30-minute threshold is breached.

Input sensitivity confirmed that exponential service assumptions substantially overstate congestion (`R0` mean wait 36.73 min, P95 124.61 min vs. 24.85 min / 75.77 min under Sample B joint resampling), while breaking within-visit correlation (`independent`) slightly understated wait (23.76 min).

---

## 4. Workforce Scheduling Optimization (Phase 3)

### 4.1 Optimization Trajectory and Validation Comparison

Using 40 development dates (2022–2024; 12 replications/date), the feedback loop started from workload-estimated initial MILP solution **B3** (`S158`, 19.5 physician-hours, cost 106.76) and converged in four iterations ([`iterations.csv`](../results/optimization/iterations.csv)):

| Iteration | Candidate ID | Coverage Reduction Action | Physician-Hours | Dev Cost | Dev Mean Wait | Dev > 30 min |
|---:|---|---|---:|---:|---:|---:|
| 1 | `S158` (B3) | Initial uncongested workload MILP | 19.5 | 106.76 | 3.67 min | 1.22% |
| 2 | `S165` | Reduce physician 08:30–10:30 | 17.5 | 98.23 | 5.86 min | 3.94% |
| 3 | `S180` | Reduce physician 12:00–16:00 | 15.0 | 88.19 | 8.70 min | 7.54% |
| 4 | `S185` (B4) | Reduce physician 17:00–18:00 (stop: no cheaper feasible neighbor) | **14.0** | **85.37** | **9.65 min** | **8.85%** |

Across 112 evaluated legal development candidates, **40 rosters** formed the four-metric non-dominated Pareto frontier (cost, mean wait, P95, > 30 min share; [`pareto_frontier.csv`](../results/optimization/pareto_frontier.csv)). Candidate rosters were locked by SHA-256 hash and evaluated on 50 independent 2025 validation dates × 30 replications (49,880 completed visits per roster; [`validation.csv`](../results/optimization/validation.csv), [`intervals.csv`](../results/optimization/intervals.csv)):

| Roster | Physician-Hours | Scheduled Cost | Expected Cost | Mean Wait (min) | P95 (min) | Wait > 30 min | Rate UCB (95%) | P95 UCB (95%) | Both UCB Pass? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| R0 (Single doc) | 10.0 | 65.0 | 70.35 | 23.33 | 70.40 | 31.04% | 32.81% | 73.83 | No |
| B0 (All-day 2 doc) | 20.0 | 105.0 | 108.82 | 3.64 | 17.83 | 1.32% | 1.47% | 18.35 | Yes |
| B1 (Historical 2–1–2) | 18.0 | 97.0 | 101.08 | 5.36 | 24.73 | 3.14% | 3.44% | 25.63 | Yes |
| B2 (Re-screened 1–2–2) | 16.0 | 89.0 | 92.25 | 9.33 | 39.95 | 9.47% | 10.21% | 41.37 | **No** |
| B3 (Initial MILP) | 19.5 | 103.0 | 106.84 | 3.74 | 18.18 | 1.38% | 1.52% | 18.73 | Yes |
| **B4 (Selected)** | **14.0** | **81.0** | **85.33** | **9.79** | **38.00** | **9.02%** | **9.51%** | **38.83** | **Yes** |

![Time-varying demand vs. planned B4 staffing](../figures/04_demand_staff.png)

### 4.2 Recommended Employee Roster (B4 / `S185`)

| Employee | Role | Shift | Unpaid Break | Net Hours | Authorized Closer | Scheduled Cost | Expected Cost (w/ OT) |
|---|---|---|---|---:|---|---:|---:|
| `R01` | Registration | 08:00–13:00 | — | 5.0 | No | 5.00 | 5.01 |
| `R02` | Registration | 13:00–18:00 | — | 5.0 | **Yes** | 5.00 | 5.00 |
| `V01` | Vitals | 08:00–13:00 | — | 5.0 | No | 7.50 | 7.59 |
| `V02` | Vitals | 13:00–18:00 | — | 5.0 | **Yes** | 7.50 | 7.68 |
| `D01` | Physician | 08:00–12:00 | — | 4.0 | No | 16.00 | 16.58 |
| `D02` | Physician | 10:30–17:00 | 14:30–15:00 | 6.0 | No | 24.00 | 24.59 |
| `D03` | Physician | 14:00–18:00 | — | 4.0 | **Yes** | 16.00 | 18.88 |
| **Total** | **7 staff** | | | **34.0** | **3 closers** | **81.00** | **85.33** |

*Source: [`rosters.csv`](../results/optimization/rosters.csv).* Two physicians overlap across 10:30–12:00, 14:00–14:30, and 15:00–17:00 (4.0 overlap hours). `D03` covers `D02`'s 14:30–15:00 break and clears late arrivals after 18:00.

### 4.3 Cost Sensitivity and Matched 4-Hour Marginal Returns

- **Wage & overtime robustness ([`cost_sensitivity.csv`](../results/optimization/cost_sensitivity.csv)):** Re-pricing all development candidates and re-solving B4's coverage target kept `S185` (B4) optimal across physician wage rates 2, 4, 6, and 8 and overtime multipliers 1.25×, 1.5×, and 2.0×. Introducing a 25% short-shift premium shifted the MILP to longer staggered front-desk shifts (`S190`, cost 97.08, 14 physician-hours); a 50% short-shift premium eliminated all short shifts (`S191`, cost 103.08, 17.5 physician-hours).
- **Matched 4-hour interventions ([`resource_returns.csv`](../results/optimization/resource_returns.csv)):** Adding one 10:00–14:00 shift on top of legal `R0` yielded 0.26 min wait reduction for Registration (0.064 min/cost), 1.27 min for Vitals (0.212 min/cost), and 11.38 min for Physician (0.727 min/cost). Moreover, **B4** achieved 9.79 min mean wait with 14 physician-hours versus 11.95 min for a naive 10:00–14:00 overlay with the same 14 physician-hours—demonstrating the value of staggered shift timing.

---

## 5. Operational Stress Testing and Resilience (Phase 4)

Frozen rosters `B0`, `B1`, and `B4` were stress-tested on a disjoint 50-date 2025 validation panel (1,500 simulated days per case; [`stress_summary.csv`](../results/contingency/stress_summary.csv), [`dispatch_audit.csv`](../results/contingency/dispatch_audit.csv)). Any unfinished visit automatically failed the operational pass criterion.

![Frozen rosters under normal, +30% growth, and morning concentration stress](../figures/07_stress.png)

### 5.1 Demand Shocks (`S1` and `S3`)

- **Baseline check (`S0`, 49,096 visits):** B4 achieved 9.48 min mean wait, 37.47 min P95, 8.64% > 30 min (UCB 9.20%), and 85.32 cost/day. Permanently enabling real-time dispatch (`A2`, 30-min lead) on normal days fired on 69.27% of days (executed 55.87%), cutting > 30 min waits to 6.36% but raising daily cost by **+8.99 units to 94.30**.
- **+30% volume growth (`S1`, 63,994 visits, +30.34% realized):** Unmitigated B4 (`A0`) deteriorated to 26.43% > 30 min (63.75 min P95). Fixed 08:00–12:00 reinforcement (`A1`) reached 17.44%; real-time dispatch (`A2`, 30-min lead) reached 14.61% (134 of 1,413 alerts came after 13:30, too late for a 4-hour shift before 18:00); day-ahead `B1` reached 12.08%. **Only day-ahead `B0` passed** (4.99% > 30 min, 29.99 min P95, cost 110.72).
- **Morning arrival concentration (`S3`, 49,096 visits, 53.46% before 10:00):** Unmitigated B4 reached 57.32 min mean wait and 68.21% > 30 min. Day-ahead `A1` (08:00–12:00 extra physician) performed best at 26.80% > 30 min (mean wait 20.38 min, of which 12.46 min occurred at Vitals). Reactive dispatch (`A2`, 30-min lead) reached 52.42% because 477 patient-minutes of total wait accrued before the backup arrived (mean start 10:02). Even full `B0` failed (32.63% > 30 min).

![Comparison of day-ahead and live contingency responses under S1 and S3](../figures/08_response.png)

### 5.2 Physician Absence and Clearance Authority (`S2`)

| B4 Absence & Response | Completed / 49,096 | Unfinished | Completed > 30 min | Failure Rate (Incl. Unfinished) | Cost / Day | Passes UCB? |
|---|---:|---:|---:|---:|---:|---|
| `D01` absent · No cover (`A0`) | 49,096 | 0 | 67.74% | 67.74% | 68.83 | No |
| `D01` absent · On-time cover (`Replace`) | 49,096 | 0 | 8.64% | 8.64% | 85.32 | **Yes** |
| `D01` absent · 30-min late (`Late`) | 49,096 | 0 | 10.08% | 10.08% | 85.27 | No |
| `D02` absent · No cover (`A0`) | 49,096 | 0 | 68.07% | 68.07% | 68.28 | No |
| `D02` absent · On-time cover (`Replace`) | 49,096 | 0 | 8.64% | 8.64% | 85.32 | **Yes** |
| `D02` absent · 30-min late (`Late`) | 49,096 | 0 | 8.83% | 8.83% | 85.02 | **Yes** |
| `D03` absent · No cover (`A0`) | 40,634 | **8,462** | 25.22% | 38.10% | 66.84 | No |
| `D03` absent · Ordinary cover (`Replace`) | 47,672 | **1,424** | 7.96% | 10.63% | 83.19 | No |
| `D03` absent · **Authorized guard (`Guard`)** | **49,096** | **0** | **8.64%** | **8.64%** | **85.32** | **Yes** |

*Source: [`stress_summary.csv`](../results/contingency/stress_summary.csv).* Losing `D03` created 1.5 hours of zero-physician coverage (14:30–15:00 and 17:00–18:00) and stripped closing authorization. An ordinary replacement (`D04`) restored nominal shift hours yet failed to clear 1,424 late patients across 999 simulated days; assigning an authorized closing backup (`D05`) restored 100% completion for +2.13 cost units/day over ordinary replacement (representing 0.48 h of paid clearance overtime).

---

## 6. Operational Recommendations and Decision Boundaries

1. **Normal days:** Operate **B4** (14 physician-hours, cost 85.33 / 85.32), maintaining a verified backup roster rather than leaving reactive call-ins permanently active. Choose **B1** (18 physician-hours, cost 101.08, mean wait 5.36 min) if leadership prefers wider SLA margin.
2. **Known day-ahead volume surge (~+30%):** Switch day-ahead to **B0**; partial reinforcements (`A1`, `A2`, `B1`) mitigate waiting but do not satisfy the 10% / 45-minute service limits.
3. **Unscheduled physician absence:** Cover the exact shift immediately; for closing shifts (`D03`), verify **closing authorization** explicitly—an unauthorized replacement masks unfinished visits behind low completed-visit wait metrics.
4. **Concentrated morning arrivals:** Manage arrival pacing upstream (appointment slotting and Vitals capacity); physician-only contingencies cannot restore SLA compliance once half the day's arrivals compress before 10:00.

All recommendations remain bounded by the modeling assumptions in [`limitations.md`](limitations.md).
