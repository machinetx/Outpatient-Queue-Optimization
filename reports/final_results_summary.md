# Final results and project checklist

- **Primary cost optimum** — Development selected 2–1–2 staffing. It kept the lowest primary cost in the frozen validation panel at 20.72 hypothetical units per day. Mean perceived wait was 4.59 minutes, P95 was 26.53 minutes, and 3.83% waited over 30 minutes.
- **Cross-scenario choice** — Development selected the historical two-clinician all-day policy. Both uncertainty bounds supported the 10% over-30 target in all 12 validation scenarios. The 2–1–2 schedule met the point-estimate target in 11 and had interval support in 10.
- **Waiting minimum** — Four clinicians all day delivered 0.34 minutes of mean primary wait at 40.26 hypothetical units per day. It also had interval support in all 12 scenarios.
- **Reinforcement** — The earlier two-hour shift lowered mean wait relative to the later shift in 10 of 12 validation scenarios. Each shift met the target with interval support in only two scenarios.

## Project checklist

- [x] Audit input provenance, timestamp consistency and exposure.
- [x] Reconstruct arrivals, attendance, duration samples and process stages.
- [x] Verify the finite-session SimPy queue and compare demand and service assumptions.
- [x] Enumerate staffing schedules, test hypothetical prices and compute Pareto frontiers.
- [x] Split dates by weekday and volume, refit without holdout dates and freeze development selections.
- [x] Compare held-out waiting, costs, overtime, uncertainty, service reliability and rank stability.
- [x] Deliver the research report, methodology, decision summary, résumé summary, CSVs and figures.
- [x] Verify earlier inputs, scripts and results were preserved.

## Remaining reproducibility limits

Phase 5 runs from archived calibration inputs and Phase 4’s sampled calendar. The verified package versions are recorded in the methodology. The project relies on those intermediates and does not provide a fresh environment lock or a single raw-to-report build. The historical parent sample informed Phase 4, and the split contains only two validation dates per stratum. A new calendar sample or independently observed clinic data would be needed for external validation. The study uses synthetic appointments and hypothetical costs. [Research report](final_research_report.md) · [Methodology](final_methodology_and_assumptions.md)
