# Queueing-Theoretic Enhancement: $M_t/G/\infty$ Offered Load & Capacity Estimation

This note documents a scoped queueing-theoretic enhancement evaluating whether an **Empirical Infinite-Server Offered Load** estimator (inspired by the time-varying $M_t/G/\infty$ model) improves initial capacity estimation, simulation-optimization efficiency, and out-of-sample staffing decisions relative to the original Phase 3 workload heuristic. Original Phase 0–4 implementations and frozen results remain unchanged.

---

## 1. Audit of the Original Phase 3 Workload Estimator

In `phase3/optimizer.py` (`workload(groups)`), initial half-hour coverage targets $d_{r,k}$ are generated from uncongested downstream arrival propagation combined with two heuristic approximations:
1. **Lump-sum entry-slot allocation:** Each patient's entire service duration $S_{p,j}$ is credited to the single half-hour bin $k = \text{clip}(\lfloor t_{p,j}/30\rfloor, 0, 19)$ in which uncongested service begins, rather than split by exact interval overlap across bins.
2. **Fluid carryover approximation:** Excess minutes above bin capacity (`max(0, load - 30 * d)`) are carried forward pathwise into bin $k+1$, mixing finite-capacity backlog heuristics into initial workload estimation.
3. **Post-close folding:** Services beginning at or after 18:00 ($t \ge 600$) and service tails crossing 18:00 are folded into the final operating bin `17:30–18:00`.

Because of these three structural differences, the original Phase 3 routine is **not** equivalent to an Empirical Infinite-Server Offered Load estimator. An independent module (`queueing_analysis/infinite_server.py`) was therefore built for controlled head-to-head evaluation.

---

## 2. Theoretical Bridge: Classical $M_t/G/\infty$ vs. Appointment-Based Clinics

For a non-homogeneous Poisson arrival process with rate $\lambda(t)$ and i.i.d. service distribution $G(s)$ starting empty with infinite servers:

$$m(t) = \int_0^t \lambda(u)\bigl[1 - G(t - u)\bigr]\,du, \qquad N(t) \sim \text{Poisson}(m(t))$$

Because outpatient clinics operate on scheduled appointment calendars with attendance probabilities $p_i$, empirical check-in offsets $D_i$, and joint 5D RFID service/transfer vectors, arrivals are **not** a non-homogeneous Poisson process. Nevertheless, the expected uncongested occupancy at station $r \in \{\text{Registration}, \text{Vitals}, \text{Doctor}\}$ satisfies the exact expectation identity:

$$m_r(t) = \mathbb{E}[N_r(t)] = \sum_i p_i\,\mathbb{P}\bigl(A_{i,r} \le t < B_{i,r} \mid \text{attended}\bigr)$$

where $[A_{i,r}, B_{i,r})$ propagates upstream service and transfer durations with no queueing delay and pre-opening arrivals starting at 08:00 ($t=0$). Over each 30-minute staffing bin $[k\Delta, (k+1)\Delta)$, the interval-average offered load equals the exact overlap occupancy divided by $\Delta = 30$:

$$\bar{m}_{r,k} = \frac{1}{\Delta}\int_{k\Delta}^{(k+1)\Delta} m_r(u)\,du = \mathbb{E}\!\left[\frac{1}{\Delta}\sum_i \max\bigl(0,\, \min(B_{i,r}, (k+1)\Delta) - \max(A_{i,r}, k\Delta)\bigr)\right]$$

Post-closing occupancy on $[600, \infty)$ is tracked separately as $W_{\text{post}, r}$, preserving exact workload conservation $\sum_{k=0}^{19} \Delta\,\bar{m}_{r,k} + W_{\text{post}, r} = \mathbb{E}[\sum_i S_{i,r}]$.

**Non-Poisson underdispersion check:** In pure Poisson $M/M/\infty$ and $M/D/\infty$ benchmarks (3,000 replications), the variance-to-mean ratio $\text{Var}(N(t)) / \mathbb{E}[N(t)]$ is **1.001** and **1.015**. Under the real appointment calendar (`D0`, 480 simulated days), the daytime mean dispersion ratio is **0.922** (Registration), **0.874** (Vitals), and **0.785** (Doctor, range 0.640–0.942). Scheduled appointments induce substantial underdispersion, confirming that the model should borrow the infinite-server **offered-load expectation** without asserting a Poisson marginal distribution or asymptotic square-root staffing (which is ill-suited for small 2–4 physician pools). Initial staffing retains the exact Phase 3 conversion rule $d_{r,k} = \text{clip}(\lceil \bar{m}_{r,k} / 0.85 \rceil, 1, \text{cap}_r)$.

---

## 3. Analytical Verification and Workload Conservation

Strictly separated from the appointment model, the core overlap and pointwise occupancy engine was benchmarked against closed-form $M/M/\infty$ and $M/D/\infty$ solutions (3,000 replications each, $T = 300$ min; [`analytical_summary.csv`](../results/queueing/analytical_summary.csv)):

| Model | Parameters | Analytic $m(\infty)$ | Empirical $m(\infty)$ | Steady-State Rel. Error | Max Pointwise Rel. Error | Max 30-Min Interval Rel. Error | Mean $\text{Var}/\mathbb{E}$ | Max Path Conservation Error |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| $M/M/\infty$ | $\lambda=0.2,\ \mu=0.05$ | 4.0000 | 4.0403 | **1.01%** | 1.51% | 1.26% | 1.001 | $9.09\times 10^{-13}$ |
| $M/D/\infty$ | $\lambda=0.1,\ s=45$ min | 4.5000 | 4.4580 | **0.93%** | 1.00% | 1.34% | 1.015 | $4.55\times 10^{-13}$ |

Across all 480 development paths in `D0`, `D1`, and `D3`, station-level workload conservation holds to machine precision ($\le 2.27 \times 10^{-13}$; [`conservation_audit.csv`](../results/queueing/conservation_audit.csv)). Uncongested post-18:00 physician residual work equals **13.36 min (`D0`)**, **20.64 min (`D1`)**, and **4.61 min (`D3`)**, whereas the original Phase 3 method recorded only arrivals starting at or after 18:00 (`7.76 / 12.70 / 2.78` min) and folded all post-close work into the `17:30–18:00` bin.

![Time-Varying Infinite-Server Offered Load](../figures/09_offered_load.png)

---

## 4. Controlled Comparison Experiment (Method A vs. Method B)

**Protocol:** Only the initial workload estimator varies between **Method A** (`phase3.optimizer.workload`) and **Method B** (`queueing_analysis.infinite_server.offered_load`). Both pipelines share identical CRN cohorts, RFID B 5D joint draws, 2022–2024 training cells, legal shift templates, employee pools, wage rates, SLA limits ($\le 10\%$ waiting $>30$ min, P95 $\le 45$ min), HiGHS MILP settings, and Phase 3 feedback rules (fresh `Planner` and `Bank` per run).
- **Development panel:** Reuses Phase 3's exact 40 development dates (2022–2024, 12 reps/date = 480 days/scenario).
- **Frozen holdout panel:** 50 newly drawn 2025 historical dates (10 per weekday, 30 reps/date = 1,500 days/scenario, seed `20261225`) disjoint from every date used in Phases 2, 3, and 4 and legacy optimization.

### 4.1 Initial Capacity and Optimization Effort (Development)

| Scenario | Method | Init Doctor Hours | First SLA Iter | Feedback Iters | MILP Solves | SimPy Evals | Dev Wall Time (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| D0 · Normal | Method A (Original) | 19.5 | 1 | 4 | 45 | 34 | 40.5 |
| D0 · Normal | Method B (Infinite-Server) | **18.5** | 1 | **3** | **41** | **32** | **15.2** |
| D1 · +30% Demand | Method A (Original) | 20.0 | 1 | **2** | **27** | **25** | 29.5 |
| D1 · +30% Demand | Method B (Infinite-Server) | **19.5** | 1 | 3 | 38 | 33 | **23.5** |
| D3 · AM Peak | Method A (Original) | 19.5 | 1 | 4 | 42 | 29 | 26.5 |
| D3 · AM Peak | Method B (Infinite-Server) | **17.5** | 1 | **3** | **32** | **19** | **12.1** |

*Data: [`development_comparison.csv`](../results/queueing/development_comparison.csv), [`offered_load_profile.csv`](../results/queueing/offered_load_profile.csv).*

### 4.2 Independent Frozen Holdout Outcomes (50 New 2025 Dates × 30 Replications)

| Scenario | Stage | Method | Doctor Hours | Expected Cost / Day | Mean Wait (min) | P95 Wait (min) | Wait > 30 min | One-Sided 95% UCB | Pass (Point / UCB) |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| **D0** | Initial | Method A | 19.5 | 106.66 | 3.75 | 18.37 | 1.47% | 1.65% | PASS / PASS |
| **D0** | Initial | Method B | **18.5** | **103.10** | 4.35 | 20.72 | 2.01% | 2.23% | PASS / PASS |
| **D0** | Final | Method A | 14.0 | 85.17 | **9.44** | **37.35** | **8.56%** | **9.04%** | **PASS / PASS** |
| **D0** | Final | Method B | 14.0 | **84.82** | 10.03 | 39.33 | 9.59% | 10.16% | PASS / FAIL |
| **D1** | Initial | Method A | 20.0 | 110.70 | 7.52 | 30.00 | 5.00% | 5.30% | PASS / PASS |
| **D1** | Initial | Method B | **19.5** | **108.68** | 7.65 | 30.18 | 5.08% | 5.40% | PASS / PASS |
| **D1** | Final | Method A | 18.0 | 102.75 | 10.43 | 39.97 | 9.77% | 10.32% | PASS / FAIL |
| **D1** | Final | Method B | **17.5** | **100.06** | 10.50 | **38.36** | **9.27%** | **9.78%** | **PASS / PASS** |
| **D3** | Initial | Method A | 19.5 | 109.95 | 4.76 | 20.05 | 1.33% | 1.48% | PASS / PASS |
| **D3** | Initial | Method B | **17.5** | **102.07** | 5.94 | 22.94 | 2.04% | 2.28% | PASS / PASS |
| **D3** | Final | Method A | 17.0 | 97.86 | 11.68 | 38.82 | 10.32% | 11.28% | **FAIL / FAIL** |
| **D3** | Final | Method B | **16.5** | **96.35** | **10.79** | **35.85** | **8.89%** | **9.70%** | **PASS / PASS** |

*Data: [`holdout_evaluation.csv`](../results/queueing/holdout_evaluation.csv), [`holdout_paired.csv`](../results/queueing/holdout_paired.csv).*

![Capacity Estimation Comparison](../figures/10_capacity_comparison.png)

---

## 5. Key Takeaways

1. **Consistent initial-capacity improvement:** Across all three demand profiles, eliminating lump-sum bin spikes, artificial carryover, and post-close folding cuts initial scheduled physician-hours by **0.5–2.0 hours/day** and initial cost by **2.0–7.9 units/day** while keeping initial SLA comfortably within 2%–5%.
2. **Flat normal demand (`D0`) shows a classic local-search trade-off:** Both methods converge to 14.0 physician-hours. Method B saves 0.36 cost units/day via lower overtime, but its final roster has tighter SLA headroom (9.59%, UCB 10.16% vs. Method A's 8.56%, UCB 9.04%). Phase 3's frozen `B4` recommendation remains sound for `D0`.
3. **High-load (`D1`) and time-varying surge (`D3`) scenarios show clear operational gains:** Starting from a physically accurate offered-load profile guides the MILP-feedback loop to cleaner three-shift physician schedules, simultaneously lowering final holdout cost (**−2.69 units/day** in `D1`, **−1.50 units/day** in `D3`), reducing P95 waiting (**−1.61 min** in `D1`, **−2.97 min** in `D3`), turning `D3` from an out-of-sample SLA failure (**10.32%**) into a confident pass (**8.89%**, UCB **9.70%**), and cutting `D3` SimPy evaluations by **34.5%**.
