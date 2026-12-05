# Outpatient queue data suitability audit

## Scope and provenance

The audit read the full local appointments, slots, patient-registry and HospitalOPD tables. The three scheduling tables match the publisher?s Git blob hashes. They are synthetic Medscheduler data, so their weekday and attendance effects are generator behavior. The patient registry is a join reference. The slot calendar defines nominal schedule exposure. Existing FIFO, staffing, policy and M/M/c result folders contain simulated outputs and were excluded from calibration. In particular, the M/M/c model?s eight arrivals per hour, 15-minute exponential mean and three doctors are assumptions. [Synthetic dataset and field definitions](https://github.com/carogaltier/outpatient-scheduling-dataset) ? [Medscheduler documentation](https://medscheduler.readthedocs.io/en/latest/user-guide/outputs_overview.html)

HospitalOPD matches the public event-log description by filename, row count and process fields. The audit uses its appointment key as the visit unit and does not join it to the synthetic scheduling tables. The Hangu publication is a separate single-physician consultation reference and its public Data.csv was read from a pinned commit in a temporary directory. None of these sources establishes a shared clinic population. [HospitalOPD data record](https://data.mendeley.com/datasets/j2hd2239dr/1) ? [Hangu dataset repository](https://github.com/fenghaolin/HanguData) ? [Hangu methodology](https://doi.org/10.3390/data8030047)

## Appointments, attendance and arrivals

The file contains **110,508 appointment records**, 110,508 unique appointment IDs and 0 exact duplicate rows. Scheduled visits run from 2016-01-01 through 2025-12-23. Bookings run from 2015-12-02 through 2025-12-01. The slots file covers 2,609 dates from 2016-01-01 through 2025-12-31, and the patient registry has 37,467 rows. Reused slots and repeated patient/date/time combinations are reported separately from duplicate IDs because cancellation and rebooking can reuse a slot.

The resolved attendance denominator includes attended and did-not-attend rows. Cancelled, unknown and still-scheduled rows remain visible. The historical cohort for subgroup rates ends before the generator reference date of December 1, 2025. The output includes scheduled hour, weekday, year and booking lead-time groups.

| scope | group | records | attended | no_show | cancelled | unknown | scheduled | no_show_rate_resolved |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| overall | all | 110508 | 85380 | 6653 | 17840 | 457 | 178 | 0.072 |
| historical | before 2025-12-01 | 110306 | 85380 | 6653 | 17816 | 457 | 0 | 0.072 |
| weekday | Friday | 21532 | 16682 | 1340 | 3428 | 82 | 0 | 0.074 |
| weekday | Monday | 22250 | 17198 | 1342 | 3618 | 92 | 0 | 0.072 |
| weekday | Thursday | 22101 | 17129 | 1312 | 3562 | 98 | 0 | 0.071 |
| weekday | Tuesday | 22220 | 17266 | 1294 | 3571 | 89 | 0 | 0.070 |
| weekday | Wednesday | 22203 | 17105 | 1365 | 3637 | 96 | 0 | 0.074 |

The arrival profile uses **85,380 attended check-ins**, dated by the appointment day because the field contains a clock time only. Exposure uses 2,586 companion calendar dates from the first appointment day through the last attended appointment day (2025-11-28). Each covered date contributes one bin at each clock hour, including zero-count bins. The file also reports in-slot-calendar rates using only date-hour cells containing a slot. The busiest clock hour is 09:00?10:00 with 8,611 check-ins. Mean and SD of attended check-in offset from scheduled time are -10.05 and 9.79 minutes. Offset p05/p50/p95 are -26.20, -10.03 and 6.08 minutes.

| weekday | days | checkins | per_day |
| --- | --- | --- | --- |
| Friday | 518 | 16682 | 32.205 |
| Monday | 517 | 17198 | 33.265 |
| Thursday | 517 | 17129 | 33.132 |
| Tuesday | 517 | 17266 | 33.397 |
| Wednesday | 517 | 17105 | 33.085 |

Across calendar dates the mean check-in count is 33.02 and the variance-to-mean ratio is 0.18. Across scheduled date-hour cells pooled across the week the ratio is 0.35; weekday-hour cell dispersion is in the CSV. Same-day successive check-ins have gap CV 0.70 and 19 ties. These descriptive checks exclude overnight gaps and do not establish independent increments or iid interarrival times.

### Timestamp and duration checks

The generator documents check-in as simulated arrival, start and end as simulated consultation timestamps, and appointment_duration and waiting_time in minutes. The audit compares recorded duration with end minus start and recorded waiting time with start minus check-in. The 0.10-minute tolerance accommodates rounding. The same-date convention leaves midnight rollover unresolved. Missing attended time fields and malformed values are separated from structural missingness on other statuses. The existing FIFO loader uses appointment_duration as an input; the audit does not change that choice.

| field | check | value |
| --- | --- | --- |
| check_in_time | before_slot | 72345 |
| check_in_time | on_slot | 39 |
| check_in_time | after_slot | 12996 |
| check_in_time | valid_range_start | 2016-01-01 07:58:19 |
| check_in_time | valid_range_end | 2025-11-28 17:24:51 |
| check_in_time | outside_08_to_18 | 2532 |
| start_time | before_check_in | 0 |
| end_time | before_start | 0 |
| end_time | equal_start | 14 |
| appointment_duration | nonblank_invalid | 0 |
| appointment_duration | negative | 0 |
| appointment_duration | zero | 14 |
| appointment_duration | over_60_minutes | 0 |
| appointment_duration | differs_from_elapsed_by_over_0.10_min | 0 |
| appointment_duration | paired_with_elapsed | 85380 |
| waiting_time | differs_from_elapsed_by_over_0.10_min | 0 |
| scheduling_date | after_appointment_date | 0 |
| scheduling_interval | differs_from_date_delta | 0 |
| patient_id+appointment_date+appointment_time | duplicate_extra_rows | 0 |
| slot_id | duplicate_extra_rows | 8079 |
| slot_id | attended_duplicate_extra_rows | 0 |
| patient_id | missing_registry_join | 0 |
| slot_id | missing_slot_join | 0 |

## HospitalOPD visit and process reconstruction

HospitalOPD supplied contextual evidence about outpatient pathways. Encounter anchors and stage intervals can reflect documentation, batching, or administrative work. Verified physical arrivals and staffed exposure would be required for queue calibration. [HospitalOPD source](https://data.mendeley.com/datasets/j2hd2239dr/1)

## Service-time reference and distribution checks

Hangu Data.csv contains 6,637 rows across 381 half-day sessions. The authors define ServTime in seconds as the smaller of the within-session gap to the next consultation start and the elapsed time from consultation start to prescription payment. They use the available interval when the other is missing. They removed derived times below 3 or above 60 minutes and records with missing duration, so the released distribution reflects those limits. The audit converts ServTime to minutes. StartTime marks chart opening and PayTime marks payment. The clinic did not directly record consultation end or patient arrival. The Hangu weekday and session fields describe the focal physician's observed sessions. [Hangu data descriptor and derivation](https://doi.org/10.3390/data8030047)

The table reports paired usable durations before removing zero or negative values, plus positive-only statistics in minutes. Values over 60, 240 and 1,440 minutes are diagnostic thresholds, not trimming rules. The CSV gives p05, p25 and p75 in addition to the displayed percentiles. Positive long intervals remain in their original distribution.

| source | paired_n | zero_n | negative_n | over_60_n | over_240_n | over_1440_n | maximum_paired | mean | sd | cv | p50 | p90 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Synthetic appointment_duration | 85380 | 14 | 0 | 0 | 0 | 0 | 58.600 | 17.504 | 11.085 | 0.633 | 15.800 | 33.400 | 38.400 | 46.400 |
| Synthetic end minus start | 85380 | 14 | 0 | 0 | 0 | 0 | 58.600 | 17.504 | 11.085 | 0.633 | 15.800 | 33.400 | 38.400 | 46.400 |
| Hangu derived ServTime | 6637 | 0 | 0 | 0 | 0 | 0 | 57.617 | 13.365 | 6.215 | 0.465 | 12.083 | 21.167 | 24.970 | 34.678 |

Exponential, Gamma and Lognormal fits fix location at zero and use maximum likelihood on the earliest roughly 80% of observed dates or Hangu sessions. The remaining dates or sessions are held out. The empirical candidate is the training empirical CDF. The ranking uses the maximum CDF distance on holdout, lower is closer. Parametric AIC is evaluated on the training subset only. AIC is blank for the empirical CDF. CDF distances are descriptive and have no iid p-value interpretation here. Positive-only fits do not capture the zero mass and a close fit does not establish that a timestamp difference measures active service.

| source | distribution | train_n | holdout_n | holdout_cdf_distance |
| --- | --- | --- | --- | --- |
| Hangu derived ServTime | Lognormal | 5225 | 1412 | 0.058 |
| Synthetic appointment_duration | Empirical | 68262 | 17104 | 0.005 |
| Synthetic end minus start | Empirical | 68262 | 17104 | 0.005 |

## Suitability and recommended source by component

| Component | Recommendation and limitation |
| --- | --- |
| Homogeneous Poisson | Keep as a mathematical benchmark over a specified interval. The synthetic check-ins are tied to scheduled slots and their rate changes with the clock. The pooled dispersion and gap statistics do not validate stationarity or independent increments. |
| NHPP | Use appointments.csv check-ins and slots.csv exposure for a weekday/hour intensity benchmark. Validate against held-out days and inspect within-stratum dispersion and residual dependence. For the primary synthetic scheduling replay, generate attendance and arrival offsets conditional on assigned appointments. A hospital arrival NHPP needs a verified arrival timestamp and opening/capture calendar. |
| M/M/3 | Retain as an analytical baseline with three servers as a scenario parameter. Check CV, tails and the exponential CDF distance before using it for service-time calibration. Current inputs do not demonstrate three interchangeable clinicians, a shared queue, exponential service, or a stationary arrival stream. |
| M/G/3 and simulation | For synthetic replay, use appointment_duration in minutes and validate against start/end. Use Hangu ServTime as an external sensitivity distribution, with an empirical resample and the supported fitted alternatives. Estimate clinician capacity separately. If arrivals are time-varying, study the time-varying three-server system explicitly. |
| Hospital pathways | Use HospitalOPD for visit-level routing and stage-specific timestamp sensitivity. Use unique appointment IDs for visits and retain the documented event-key exclusions. Seek validated active-service start/end and resource rosters before treating the process differences as server times. |
| No-show | Use historical appointments.csv resolved outcomes for transparent weekday, scheduled-hour and lead-time effects and to test method behavior. Model cancellation and rebooking separately. Real-world calibration requires booked appointments including missed visits. HospitalOPD?s observed visits and Hangu consultations cannot provide that denominator. |
| Renewal and renewal reward | Use same-day or same-session interarrival/service diagnostics and consider like-for-like session or day cycles with observed opening boundaries. For simulation rewards, define throughput, staffed minutes, waiting or overtime per cycle and check regeneration, dependence and censoring. Appointment schedules, returning patients and changing staffing can violate iid cycles. Hangu consecutive starts approximate service and cannot identify arrival renewals. HospitalOPD lacks verified arrival and staffing exposure, so empirical renewal reward claims need additional data. |

The full synthetic files support weekday and hourly profiling at their recorded precision, and support variability in simulated service. Hangu supports service variability across its observed sessions, with a single-physician and proxy-measurement limitation. HospitalOPD supports descriptive visit timing and registered stages. It cannot independently establish staffed-hour rates, complete arrivals or clinical service durations.

## Deliverables and integrity

[Hourly rates](../results/eda/arrival_rate_by_hour.csv) ? [Attendance summaries](../results/eda/attendance_summary.csv)

No raw rows or identifiers were exported. All four local CSV input hashes were verified unchanged after the audit. Existing simulation scripts and simulation outputs were left in place.
