# Management Summary: Outpatient Staffing and Operational Resilience

**Executive Decision Brief for Clinic Operations and Workforce Planning Leadership**

> **Purpose:** This brief translates the quantitative simulation and scheduling study into practical operational guidance without mathematical notation. All performance and cost estimates are derived from a three-station outpatient clinic model calibrated to observed clinical process times and synthetic appointment demand under assumed relative wage rates.

---

## 1. The Operational Dilemma

Outpatient clinic leaders routinely face a difficult trade-off:
- **Keep two physicians on duty all day (10 hours × 2 = 20 physician-hours):** Patient waits stay very low (under 4 minutes on average), but physicians sit idle more than half the day during early opening and afternoon troughs.
- **Trim physician hours informally:** Labor spend drops quickly, yet queues back up during mid-morning and afternoon waves, breaks are skipped or delayed, and—if the wrong closing shift is removed—patients who checked in before closing can be left stranded after 18:00.

This project tested whether **smarter shift timing**—staggering start times, breaks, and overlap windows while keeping Registration and Vitals at one employee each—can capture substantial labor savings without breaching patient-experience targets, and how that leaner schedule behaves when real-world disruptions hit.

---

## 2. Headline Recommendation for Normal Clinic Days

Under normal demand, we recommend adopting schedule **B4**—a seven-employee daily roster using **14 scheduled physician-hours** instead of 20.

![Recommended B4 employee shift schedule](../figures/03_shift_gantt.png)

### How B4 Works in Practice
- **Front Desk & Vitals (unchanged):** Two staggered 5-hour shifts per station (08:00–13:00 and 13:00–18:00), keeping one staff member on duty continuously with an authorized closer on the afternoon shift.
- **Physicians (staggered 14-hour coverage):**
  - Morning physician (`D01`): **08:00–12:00** (4 hours)
  - Midday bridge physician (`D02`): **10:30–17:00** with a scheduled **14:30–15:00** unpaid break (6 net hours)
  - Afternoon closing physician (`D03`): **14:00–18:00** (4 hours, **authorized to clear remaining patients after 18:00**)
- **Targeted overlap:** Two physicians work together for **4 peak hours** (`10:30–12:00`, `14:00–14:30`, and `15:00–17:00`), right when upstream patients reach the consultation stage—and `D03` seamlessly covers `D02`'s break.

### Expected Performance Trade-Off (Independent Validation)

Evaluated across 50 held-out synthetic clinic dates (30 runs per date, 49,880 completed visits per schedule) against our two service standards (**at most 10% of patients waiting over 30 minutes**, and **95% of patients waiting 45 minutes or less**):

| Schedule Option | Physician-Hours | Daily Labor Cost (Rel. Units) | Savings vs. B0 | Mean Wait | 95th Percentile Wait | Waiting > 30 min | Meets Service Standards? |
|---|---:|---:|---:|---:|---:|---:|---|
| **B0 · Two physicians all day** | 20.0 | 108.82 | Baseline | 3.64 min | 17.83 min | 1.32% | Yes (high margin) |
| **B1 · Historical 2–1–2** | 18.0 | 101.08 | −7.1% | 5.36 min | 24.73 min | 3.14% | Yes (moderate margin) |
| **B2 · Best 1–2–2 rule** | 16.0 | 92.25 | −15.2% | 9.33 min | 39.95 min | 9.47% | **Borderline / Fails 95% risk bound** |
| **B4 · Optimized staggered roster** | **14.0** | **85.33** | **−21.6%** | **9.79 min** | **38.00 min** | **9.02%** | **Yes (passes point & 95% risk bound)** |

![Independent comparison of baseline and optimized staffing schedules](../figures/05_staffing.png)

**What management buys—and gives up—with B4:**
- **Benefit:** An estimated **21.59% reduction in daily labor cost** (including overtime) and a **30% reduction in scheduled physician-hours** relative to all-day two-physician coverage (**B0**), under assumed relative wages (Registration 1.0, Vitals 1.5, Physician 4.0; overtime 1.5×).
- **Trade-off:** Average patient waiting increases by **6.15 minutes** (from 3.64 to 9.79 minutes), and the share of visits waiting over 30 minutes rises from 1.32% to 9.02%—leaving roughly **0.5 percentage points of safety margin** against the 10% upper-risk threshold (9.51% one-sided 95% upper bound).
- **Conservative alternative:** If leadership wants faster service or greater day-to-day cushion, **B1** (18 physician-hours, cost 101.08) cuts mean wait to **5.36 minutes** and keeps > 30 min waits at **3.14%** while still saving 7.1% versus B0.

---

## 3. Four Operational Lessons for Clinic Leaders

1. **Put extra budget at the physician bottleneck first.** In matched four-hour midday reinforcements, adding one physician hour saved **nearly 9× more waiting time per hour** than adding a vitals nurse and **44× more** than adding a registration clerk (11.38 vs. 1.27 vs. 0.26 minutes of mean wait saved across the day). Even adjusting for a 4× physician wage rate, physician time delivered more than triple the wait reduction per cost unit of Vitals.
2. **Speeding up Vitals alone can make physician waiting worse.** During morning arrival surges, adding a second Vitals nurse without adding physician capacity drained the Vitals queue (12.77 → 0.84 minutes) only to dump patients faster into the physician queue (raising physician waiting from 92.52 to 100.51 minutes). Capacity additions must be coordinated end-to-end.
3. **Bunched morning arrivals are far more damaging than simply having more patients.** Compressing the *same* number of daily appointments into the morning (53% arriving before 10:00) pushed B4's average wait to **57.3 minutes**—nearly three times worse than a **+30% surge in total daily patients** spread evenly across the day (20.4 minutes). Worse, morning surges finish before closing (17:39 average clear time), so managers watching only end-of-day overtime will miss the crisis entirely.
4. **Closing authority is a hidden single point of failure.** A lean roster relies on one physician (`D03`) to clear the clinic after 18:00. If `D03` calls out and is replaced by a physician who leaves promptly at 18:00 without overtime/closing authorization, the completed-patient wait report looks deceptively healthy (7.96% > 30 min)—yet nearly **one patient per day (1,424 simulated visits across 999 of 1,500 days)** is left unseen at cutoff.

---

## 4. Day-of-Operations Contingency Playbook

Because B4 removes idle buffer to save 21.6% in labor cost, **it cannot absorb major shocks on its own**. Stress testing on a separate 50-date panel produced a clear, information-based playbook:

| Operational Signal | Recommended Action | Expected Outcome & Realistic Limits |
|---|---|---|
| **Normal day (no warning)** | Run **B4**; verify standby roster is reachable. | Cost **85.32**, 8.64% > 30 min (passes). **Do not leave live call-in triggers permanently armed on normal days**—false/routine triggers raise average daily cost by **+8.99 units (to 94.30)**. |
| **Day-ahead warning of ~+30% volume surge** | Switch the full schedule to **B0** before opening. | **Only tested option that restores full SLA compliance** (4.99% > 30 min, 29.99 min P95, cost 110.72). Day-ahead B1 (12.08%) and single-shift add-ons still fail the 10% limit. |
| **Unexpected volume surge noticed mid-day** | Trigger **4-hour standby physician** when ≥ 3 patients wait at two consecutive 15-min checks, or any patient waits ≥ 20 min (latest call `13:30`). | **Damage control, not full recovery:** cuts > 30 min waits from 26.43% to **14.61%** (at 30-min arrival lead). Faster call-in leads (15 min) improve results modestly (13.77%). |
| **Day-ahead warning of heavy morning bunching** | Pre-schedule an extra **08:00–12:00 physician** AND alert leadership to service risk. | Best tested response, cutting > 30 min waits from 68.21% to **26.80%**, but **no physician-only response restores the 10% target** because Vitals alone averages 12.5 min wait. Prevention via appointment pacing is required. |
| **07:30 notice: Morning physician (`D01`) absent** | Fill the exact **08:00–12:00** shift immediately. | On-time replacement fully restores normal SLA (8.64%). Even a 30-minute arrival delay tips the clinic over target (10.08% > 30 min). |
| **10:00 notice: Midday physician (`D02`) absent** | Fill **10:30–17:00** on time (or **11:00–17:30** with 15:00–15:30 break if delayed 30 min). | Both on-time (8.64%) and 30-min delayed (8.83%) replacements pass service targets. |
| **13:30 notice: Closing physician (`D03`) absent** | Dispatch a **closing-authorized** physician (`D05`) for **14:00–18:00**. | Restores 100% patient completion and normal SLA (8.64%). An ordinary replacement without closing authority leaves 1,424 visits unfinished; a 30-min delay (`14:30`) cannot legally fit a 4-hour shift before 18:00. |

![Contingency response performance under +30% volume surge and morning arrival concentration](../figures/08_response.png)

---

## 5. What Must Be Verified Before Real-World Pilot Deployment

This study establishes a rigorous decision framework, **not** an out-of-the-box hospital roster. Before piloting B4 in an actual outpatient clinic, operations leadership should confirm five local inputs:

1. **Local demand and arrival profile:** Replace the synthetic appointment calendar with the clinic's actual hourly arrival volumes, walk-in share, and no-show rates.
2. **Actual wage, break, and standby contracts:** Confirm real pay ratios, overtime rules, labor-law break compliance, and whether on-call physicians require a daily standby retainer (assumed zero here).
3. **Closing-authorization governance:** Formally designate which physicians are permitted and compensated to clear patients past 18:00, and include closing authority in backup call lists.
4. **Incident frequency:** Track how often volume surges, morning arrival clusters, and physician absences actually occur per year to weigh B4's daily savings against annual contingency costs.
5. **Upstream appointment pacing:** Enforce balanced slot booking across morning and afternoon blocks so arrival bunching is prevented before it reaches Vitals.
