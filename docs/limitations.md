# Scope, Assumptions, and Limitations

This study is a research-grade operations modeling framework designed to compare staffing schedules and contingency rules under controlled assumptions. It is **not** a validated clinical deployment for a specific hospital.

---

## 1. Data and External Validity Limitations

1. **Synthetic demand calendar:** Appointment slots, cancellation history, attendance probabilities, and check-in offsets originate from the synthetic `medscheduler` v0.2.2 dataset (`appointments.csv`, `slots.csv`), not real hospital electronic health records.
2. **Cross-source input combination:** Service and inter-station transfer durations come from a separate hospital's 29-day RFID sample (Sample B: 473 visits across 23 days in 2019 and 6 days in 2021, five of which were Saturdays). Combining a synthetic booking calendar with an external RFID sample creates a coherent benchmark scenario, but does **not** establish a single hospital's true arrival intensity, staffing level, or utilization.
3. **No single-hospital external validation:** Phase 3 and Phase 4 holdout panels test temporal generalization to disjoint 2025 synthetic dates under the same fixed RFID duration model. They do not validate predictions against unseen real-world clinic operations.
4. **Minute-level timestamp resolution and day-level correlation:** RFID timestamps are recorded at 1-minute resolution (zero-minute services and transfers occur in Sample B). Sampling visits independently across a day preserves within-visit 5D correlation, but does not capture day-wide shocks shared across all patients on a given date (e.g., an EHR outage or a slower attending physician).
5. **Excluded behavioral datasets:** Patient experience survey records (`survey data.xlsx`) were excluded due to missing encounter keys and documented selection bias between matched and unmatched records. The external queuing workbook (`data_external/queuing/data.xlsx`) was archived due to undocumented units.

---

## 2. Modeling and Operational Assumptions

1. **Assumed economic parameters:** Relative hourly wages (Registration `1.0`, Vitals `1.5`, Physician `4.0`), overtime multiplier (`1.5×`), zero short-shift premium in baseline, zero fixed attendance fee, unpaid absence, and zero standby retainer fee are modeling assumptions (`ASSUMED`). Real clinic budgets must incorporate actual compensation structures and on-call retainers.
2. **Assumed shift and labor rules:** The 4–8 net hour bounds, 5-hour continuous-work cap, 30-minute unpaid break (2 hours minimum on each side), fixed staff pools (`3 / 3 / 8`), concurrency ceilings (`2 / 2 / 4`), and single authorized closer per role are stylized rules—not legal compliance certification under any specific jurisdiction.
3. **Interchangeable servers and simplified clinical pathways:** All physicians draw from the same consultation duration distribution; specialty mix, exam-room constraints, multi-stage lab/imaging loops, walk-in triage acuity, and patient balking/reneging (leaving without being seen) are not modeled.
4. **Capacity and scheduling experiments use FIFO without missed calls:** Although `phase2/policies.py` implements appointment priority (`Q1`), weighted round robin (`Q2`), missed-call reinsertion (`Q3`), and waiting-time protection (`Q4`), all Phase 3 optimization and Phase 4 stress experiments run under `Q0` (FIFO) without missed calls to isolate staffing and contingency effects cleanly.
5. **Fixed contingency menu:** Phase 4 tests physician-side interventions only (`A1`, `A2`, `A3`, shift replacement, closing guard). Under morning arrival concentration (`S3`), single-nurse Vitals waiting alone averaged 12.46 minutes; multi-station Vitals reinforcement and upstream appointment reslotting were not optimized in Phase 4.

---

## 3. Optimization and Statistical Inference Boundaries

1. **No proof of global simulation optimality:** Each role-level MILP subproblem in `phase3/optimizer.py` is solved to proven global optimality (`mip_rel_gap = 0`) for its given half-hour coverage vector $d_{rt}$. However, the outer SimPy-guided feedback loop evaluates a finite neighborhood (112 legal development rosters) and provides **no guarantee of global optimality** over the full stochastic simulation space.
2. **Conditional shock evaluation without incident probabilities:** Phase 4 evaluates performance *given* that a shock (`S1`, `S2`, or `S3`) occurs. Because empirical annual frequencies of demand surges, morning arrival bunching, and unscheduled absences are unknown, the study cannot compute expected annual contingency cost or optimal yearly standby headcount.
3. **Bootstrap uncertainty scope:** Date-clustered bootstrap intervals (4,000 draws over 50 validation dates) quantify sampling variability across the synthetic calendar and Monte Carlo noise. They do not incorporate parameter-estimation uncertainty from the 29-day RFID sample, structural model error, or simultaneous multiple-comparison adjustments across the two SLA thresholds.
4. **Demo disclaimer:** `demo.py` uses four hand-written fictional duration vectors and 32 synthetic visits strictly to verify code execution. Its metrics must never be cited as study findings.
