# Technical Methodology

This document details the empirical calibration, discrete-event simulation mechanics, mixed-integer workforce scheduling model, simulation-optimization feedback loop, contingency replay adapter, and statistical inference methods used across Phases 0–4.

---

## 1. Demand Reconstruction and Empirical Duration Calibration

### 1.1 Appointment Demand Model

Let $\mathcal{D}_{\text{hist}}$ denote the historical appointment calendar prior to `2025-12-01` ($|\mathcal{D}_{\text{hist}}| = 2{,}586$ weekdays, 40 slots/day at 15-minute intervals from 08:00 to 17:45). For any sampled calendar date $d$, let $\mathcal{B}_d$ be the set of resolved, non-cancelled bookings (`status` $\in \{\text{attended}, \text{did not attend}\}$). Each booking $b \in \mathcal{B}_d$ has scheduled time $\tau_b$ (minutes relative to 08:00), weekday $w(d) \in \{0,\dots,4\}$, and time-of-day period $p(\tau_b) \in \{0,1,2\}$ partitioned at 12:00 and 15:00.

- **Mode A (Historical Replay):** Retains observed attended visits on date $d$ at their exact recorded check-in offset $a_b = t_b^{\text{check-in}} - 08{:}00$.
- **Mode B (Stochastic Appointment Demand, primary):** For each resolved booking $b \in \mathcal{B}_d$, attendance is drawn once as $I_b \sim \text{Bernoulli}(\hat{p}_{w,p})$. If $I_b = 1$, a check-in offset $\Delta_b$ is sampled from the empirical distribution of historical `(check_in_time - appointment_time)` seconds within cell $(w, p)$ and converted to minutes, yielding arrival time:

$$a_b = \tau_b + \frac{\Delta_b}{60}$$

Pre-opening arrivals ($a_b < 0$) are preserved and accumulate waiting time from arrival until 08:00. In Phase 3 and Phase 4, cell parameters $(\hat{p}_{w,p}, \hat{F}^{\Delta}_{w,p})$ are estimated strictly on 2022–2024 development dates (`27,858` resolved bookings, `25,813` attended) so held-out 2025 validation dates do not leak check-in or attendance outcomes.

### 1.2 Five-Dimensional Joint Duration Resampling

From the audited RFID event log (Sample B, $n = 473$ complete visits across 29 dates), each visit $v$ yields a nonnegative five-dimensional vector of exogenous durations (in minutes):

$$\mathbf{z}_v = \bigl(s^{\text{reg}}_v,\; \delta^{\text{reg}\to\text{vit}}_v,\; s^{\text{vit}}_v,\; \delta^{\text{vit}\to\text{doc}}_v,\; s^{\text{doc}}_v\bigr) \in \mathbb{R}_{\ge 0}^5$$

Let $\{(\mathbf{u}_m, f_m)\}_{m=1}^M$ be the empirical joint frequency table of unique 5-tuples with $\sum_{m=1}^M f_m = n$. For each simulated visit, one row index $m$ is drawn with probability $f_m / n$, preserving exact marginal distributions, zero-minute probabilities, and within-visit rank correlations. Historical observed waiting times are excluded from $\mathbf{z}_v$ and never sampled.

Marginal distribution candidates (`Empirical`, zero-inflated `Gamma`, zero-inflated `Lognormal`, zero-inflated `Exponential`) were compared via 29-fold leave-one-date-out cross-validation using the discrete Ranked Probability Score (RPS) over integer thresholds $k \in \{0, 1, \dots, 240\}$:

$$\text{RPS}(F, y) = \sum_{k=0}^{240} \Bigl(F(k) - \mathbf{1}[y \le k]\Bigr)^2$$

where $F(0) = \hat{p}_0$ and positive parametric draws are rounded to the nearest integer $\ge 1$ to match RFID minute resolution.

---

## 2. Three-Station Discrete-Event Simulation

### 2.1 System Dynamics and State Conservation

The SimPy engine (`phase2/simulator.py`) models each clinic day on continuous time $t$ (minutes since 08:00, closing at $T = 600$). Each patient $p$ follows:

$$\text{Arrival } (a_p) \longrightarrow \text{Registration } (s_p^{(0)}) \xrightarrow{\;\delta_p^{(0)}\;} \text{Vitals } (s_p^{(1)}) \xrightarrow{\;\delta_p^{(1)}\;} \text{Physician } (s_p^{(2)}) \longrightarrow \text{Departure}$$

At station $r \in \{0,1,2\}$, let $e_p^{(r)}$, $b_p^{(r)}$, and $f_p^{(r)}$ denote queue entry, service start, and service completion. For every completed visit, exact elapsed-time decomposition holds:

$$w_p^{(r)} = b_p^{(r)} - e_p^{(r)}, \qquad W_p = \sum_{r=0}^{2} w_p^{(r)}, \qquad f_p^{(2)} - a_p = W_p + \sum_{r=0}^{2} s_p^{(r)} + \sum_{r=0}^{1} \delta_p^{(r)}$$

Service is **non-preemptive**: an employee reaching a scheduled break or shift end finishes the active patient first. If a break starts late, the worker still receives the scheduled break length truncated at shift end, and any lost break duration counts as paid overtime. Ordinary staff cease accepting new work at shift end; one designated **authorized closer** per station (shift ending at $T = 600$) remains active until all accepted patients clear the station and upstream stages.

Simultaneous events at clock time $t$ execute in deterministic order: (1) active service completions, (2) new arrivals, zero-transfer entries, eligibility unlocks, and missed-call rechecks (tie-broken by `pid`), (3) worker shift/break/clearance status updates, and (4) station dispatch.

### 2.2 Physician Queue Policies (`Q0`–`Q4`)

Registration and Vitals always operate under FIFO. At the Physician station (`phase2/policies.py`), five dispatch rules are implemented:
- **`Q0` (FIFO):** Serve earliest doctor-queue arrival. Used for all Phase 2 capacity/input studies and Phases 3–4.
- **`Q1` (Appointment priority):** Eligible starting at $\tau_p - 15$ min; patients arriving at Registration within $\tau_p + 10$ min (`on_time`) are served by scheduled slot ahead of patient-late arrivals.
- **`Q2` (Weighted Round Robin):** Alternates two first-visit calls per return-visit call (skipping empty classes); within each class, on-time patients precede late arrivals in FIFO order.
- **`Q3` (Missed-call reinsertion):** Under missed-call probability 0.10 (10-min delay, max 3 calls), returning missed-call patients are reinserted behind two eligible peers of the same class and punctuality tier.
- **`Q4` (Waiting-time protection):** Any eligible patient with doctor wait $\ge 30$ min preempts the round-robin selection (earliest doctor-queue entry first) without advancing the round-robin cursor.

### 2.3 Paid-Time Accounting (`PaidWorker`)

In Phase 3 and Phase 4, `PaidWorker` (`phase3/shifts.py`) tracks regular and overtime hours per employee without altering event ordering. For each employee shift with planned span $L$, planned unpaid break $B_{\text{plan}}$, actual unpaid break $B_{\text{act}}$, post-shift active service $O_{\text{svc}}$, and post-shift clearance idle time $O_{\text{idle}}$:

$$H_{\text{plan}} = L - B_{\text{plan}}, \qquad H_{\text{ot}} = O_{\text{svc}} + (B_{\text{plan}} - B_{\text{act}}) + O_{\text{idle}}, \qquad H_{\text{paid}} = H_{\text{plan}} + H_{\text{ot}}$$

Total daily labor cost across all employees $i$ in role $r(i)$ with hourly rate $w_{r(i)}$, overtime multiplier $\gamma = 1.5$, short-shift premium $\pi$ (0 in baseline), and fixed attendance fee $\phi$ (0 in baseline) is:

$$C = \sum_i \Bigl(w_{r(i)} H_{\text{plan}, i} (1 + \pi \mathbf{1}[H_{\text{plan}, i} \le 5]) + \phi + \gamma w_{r(i)} H_{\text{ot}, i}\Bigr)$$

Baseline relative wage rates are $w = (1.0, 1.5, 4.0)$ for Registration, Vitals, and Physician.

---

## 3. Employee-Level MILP and Simulation-Optimization Loop

### 3.1 Legal Shift Templates

Shifts align to the 20 half-hour bins $t \in \{0,\dots,19\}$ covering 08:00–18:00. A shift template $s$ is legal (`phase3/shifts.py`) if and only if:
1. Net working duration satisfies $4 \le h_s \le 8$ hours.
2. Continuous work without a break is at most 5 hours.
3. If $h_s \le 5$ hours, the shift has no unpaid break; if $h_s > 5$ hours, it has exactly one 30-minute unpaid break with at least 2.0 hours of work on each side.

This enumeration yields **246 legal templates per role** (**738 templates** total).

### 3.2 Exact Role-Decomposed MILP

Because employee pools are role-dedicated ($\mathcal{I}_{\text{reg}} = 3$, $\mathcal{I}_{\text{vit}} = 3$, $\mathcal{I}_{\text{doc}} = 8$), the daily roster problem decomposes without loss of optimality into three independent binary linear programs (`phase3/optimizer.py`), solved via `scipy.optimize.milp` (HiGHS, `mip_rel_gap = 0.0`, `time_limit = 15s`).

Let $x_{is} \in \{0,1\}$ denote assigning employee $i \in \mathcal{I}_r$ to eligible template $s \in \mathcal{S}_r(i)$ (respecting skills and unavailability windows), $a_{st} \in \{0,1\}$ indicate whether template $s$ is actively working during half-hour bin $t$, $\text{auth}_{is} \in \{0,1\}$ indicate whether employee $i$ is closer-qualified and template $s$ ends at 18:00, and $c_{is}$ denote the scheduled cost of assignment $(i,s)$. Given target half-hour coverage $d_{rt}$ and role concurrency ceiling $\text{cap}_r \in \{2, 2, 4\}$:

$$\min_{x} \sum_{i \in \mathcal{I}_r} \sum_{s \in \mathcal{S}_r(i)} \Bigl(\lfloor 10^4 c_{is} \rceil (|\mathcal{I}_r| + 1) + 1\Bigr) x_{is}$$

subject to:

$$\sum_{s \in \mathcal{S}_r(i)} x_{is} \le 1 \qquad \forall i \in \mathcal{I}_r$$

$$\max(1, d_{rt}) \le \sum_{i \in \mathcal{I}_r} \sum_{s \in \mathcal{S}_r(i)} a_{st} x_{is} \le \text{cap}_r \qquad \forall t \in \{0,\dots,19\}$$

$$\sum_{i \in \mathcal{I}_r} \sum_{s \in \mathcal{S}_r(i)} \text{auth}_{is} x_{is} \ge 1$$

$$x_{is} \in \{0,1\} \qquad \forall i \in \mathcal{I}_r,\; s \in \mathcal{S}_r(i)$$

The scaled integer objective implements exact lexicographic minimization: primary scheduled cost to $10^{-4}$ precision, secondary minimum active headcount. In the baseline pool, the three subproblems contain $738 + 738 + 1{,}968 = 3{,}444$ binary variables and $24 + 24 + 29 = 77$ linear constraints.

### 3.3 Workload Initialization and Simulation Feedback

1. **Initial coverage (`B3`):** For each development sample path, uncongested downstream arrival times are propagated forward using service and transfer durations; workload minutes $W_{rt}$ (including carryover $\max(0, W_{r,t-1} - 30 d_{r,t-1})$) yield initial target $d_{rt}^{(0)} = \text{clip}\bigl(\lceil \bar{W}_{rt} / (30 \times 0.85) \rceil, 1, \text{cap}_r\bigr)$.
2. **Congestion pressure signal:** Each SimPy evaluation computes per-bin pressure combining mean queue length $\bar{Q}_{rt}$, bin-end backlog $\bar{B}_{rt}$, pending work $\bar{P}_{rt}$, and excess released work $\max(0, \bar{R}_{rt} - 30 n_{rt})$:

$$\Pi_{rt} = 30 \bar{Q}_{rt} + 15 \bar{B}_{rt} + \bar{P}_{rt} + \max(0, \bar{R}_{rt} - 30 n_{rt}), \qquad \tilde{\Pi}_{rt} = \Pi_{rt} + 0.5 \Pi_{r, t+1}$$

3. **Neighborhood updates:** If the incumbent violates either SLA target ($\text{P}(W > 30) > 10\%$ or $\text{P95}(W) > 45$ min), the loop tests 1-hour coverage additions at the three highest-pressure expandable windows. If feasible, it tests 1-, 2-, 4-, and 8-bin reductions across edge, interior, and lowest-pressure surplus bins, re-solving the MILP for each unique request and retaining the cheapest SLA-feasible move. Iteration halts when no cheaper feasible neighbor exists (or after 8 rounds).

> **Optimality boundary:** Each MILP call is solved to proven optimality for its fixed vector $d_{rt}$. The outer simulation-feedback loop is a structured local search over evaluated legal rosters and provides no global optimality guarantee over the stochastic simulation space.

---

## 4. Contingency Replay and Causal Information Constraints (Phase 4)

### 4.1 Real-Time Causal Dispatch (`A2`)

Real-time dispatch (`phase4/adapter.py`) samples the physician station every 15 minutes (`08:00` to `18:00`) after processing all same-timestamp events, observing only `(minute, queue_length, longest_current_wait)`—never future arrivals or service times. An alert fires once when either:
- Two consecutive 15-minute checks satisfy `queue_length >= 3`, or
- `longest_current_wait >= 20` minutes.

Given minimum response lead $\ell \in \{15, 30, 60\}$ minutes (baseline 30 min), backup start time rounds up to the next half-hour:

$$t_{\text{start}} = 30 \left\lceil \frac{t_{\text{alert}} + \ell}{30} \right\rceil$$

Execution succeeds only if $t_{\text{start}} + 240 \le 600$ (latest start `14:00`), reserve physician `D04` is unscheduled and available, and the concurrency ceiling is not exceeded. Prefix-identity checks verify that every doctor-station event prior to $t_{\text{start}}$ matches the unmitigated `A0` path identically.

### 4.2 Finite-Shift Clearance Replay (Lost Authorization)

When an absence removes the sole authorized closing physician (`D03`), the full engine's clearance invariant is intentionally violated. Because upstream stations have no reverse blocking, `finite_doctor` (`phase4/adapter.py`) reuses the paired upstream event stream (`Registration` and `Vitals` unchanged) and replays only the terminal physician station with finite non-closing shifts. Simulation stops at $\max(600, t_{\text{last upstream release}}, t_{\text{last in-service finish}})$. Remaining queued patients are counted as **unfinished** (`no_authorized_closer`), evaluated via conservative wait lower bounds at cutoff, and counted as failures in the all-arrival failure rate:

$$\text{Failure Rate} = \frac{\#\{\text{completed with } W > 30\} + \#\{\text{unfinished}\}}{\#\{\text{all arrivals}\}}$$

---

## 5. Verification, Common Random Numbers, and Bootstrap Inference

### 5.1 Analytical Queueing Benchmarks

Steady-state `M/M/c` benchmarks (`phase2/experiments.py`) compare SimPy resource runs ($\mu = 1$, $\rho = 0.75$, $\lambda = c \mu \rho$, $a = \lambda/\mu$) against exact Erlang C theory:

$$P(\text{wait}) = \frac{\dfrac{a^c}{c!(1-\rho)}}{\displaystyle\sum_{k=0}^{c-1}\frac{a^k}{k!} + \frac{a^c}{c!(1-\rho)}}, \qquad W_q = \frac{P(\text{wait})}{c\mu - \lambda}, \qquad L_q = \lambda W_q, \qquad L = L_q + a$$

Little's Law ($L_q = \lambda W_q$) is independently cross-checked via time-integrated queue area versus arrival-rate product.

### 5.2 Common Random Numbers and Date-Clustered Bootstrap

Deterministic `numpy.random.SeedSequence([SEED, day_index, rep, stream_id])` streams ensure every competing policy experiences identical arrivals, no-show draws, and 5D durations on each `(date, replication)` pair (`SEED` = `20261221` in Phases 1–2, `20261222` in Phase 3, `20261224` in Phase 4).

Uncertainty intervals use **date-clustered paired bootstrap** with $B = 4{,}000$ multinomial draws over whole evaluation dates (retaining all 30 within-day replications as a block and sharing the same date weight vector across compared rosters). Two-sided 95% intervals take the 2.5th and 97.5th percentiles; one-sided 95% upper confidence bounds (UCBs) for SLA compliance ($\text{P}(W > 30) \le 10\%$, $\text{P95}(W) \le 45$ min) take the 95th percentile.
