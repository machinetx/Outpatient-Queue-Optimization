# Appointment and service process reconstruction

## Appointment grain and validation

The cleaned file contains 110,508 unique appointment IDs and retains original status, normalized outcome, resolution and validation flags. The arrival file contains 85,380 unique attended appointments with valid check-in and a matching slot. The two timestamp columns distinguish the scheduled appointment from the check-in. Appointment dates supply the calendar date for the source clock fields. The data do not carry a timezone or independent check-in date.

| outcome | records |
| --- | --- |
| attended | 85380 |
| no_show | 6653 |
| cancelled | 17840 |
| rescheduled | 0 |
| other | 635 |

Unresolved and pending outcomes are visible in the clean Parquet and summarized separately here.

| status | resolution | records |
| --- | --- | --- |
| scheduled | pending | 178 |
| unknown | unresolved | 457 |

Explicit rebooked or rescheduled statuses would map to rescheduled. The extract contains neither. A cancellation followed by another record for a patient or slot does not establish a rescheduling link. Other records remain outside the resolved attendance denominator.

| Check | Records |
| --- | --- |
| Missing or invalid scheduled timestamps | 0 |
| Missing slot joins | 0 |
| Slot timestamp disagreements | 0 |
| Booking dates after scheduled date or invalid | 0 |
| Attended missing check-in | 0 |
| Attended start before check-in | 0 |
| Attended recorded duration zero | 14 |
| Attended negative elapsed consultation | 0 |
| Attended elapsed vs recorded difference >0.10 minutes | 0 |

## Slot exposure, attendance and arrival offsets

The historical period includes appointment and slot dates before December 1, 2025. Left-joining historical bookings to the unique slot calendar retains empty slots. Unique-slot utilization is the fraction with at least one historical booking record, including a cancellation. Booking intensity gives records per slot and per exposed slot date. A reused slot may have several records. Attended-slot utilization counts unique slots with an attended record. The source availability flag is shown separately as its export state.

Time bins use scheduled clock time. The hourly output uses the scheduled hour, and offset samples include actual arrival hour and period separately. Attendance probability is attended divided by attended plus no-show. The cancellation share uses all historical booking records. Arrival offsets equal check-in minus scheduled time in minutes. Negative offsets represent early arrivals.

| scheduled_period | slots | reused_slots | unique_slot_utilization | realized_attended_slot_utilization | records_per_slot |
| --- | --- | --- | --- | --- | --- |
| 08?11 | 41376 | 3119 | 0.9877 | 0.8255 | 1.0674 |
| 12?14 | 31032 | 2206 | 0.9890 | 0.8262 | 1.0645 |
| 15?17 | 31032 | 2310 | 0.9883 | 0.8245 | 1.0669 |

| scheduled_period | booking_records | resolved_attendance_denominator | attendance_probability | no_show_probability | cancellation_share |
| --- | --- | --- | --- | --- | --- |
| 08?11 | 44164 | 36764 | 0.9290 | 0.0710 | 0.1633 |
| 12?14 | 33034 | 27670 | 0.9266 | 0.0734 | 0.1586 |
| 15?17 | 33108 | 27599 | 0.9271 | 0.0729 | 0.1621 |

| scheduled_period | n | mean_min | p05_min | p50_min | p95_min |
| --- | --- | --- | --- | --- | --- |
| 08?11 | 34154 | -10.0304 | -26.2667 | -10.0167 | 6.0833 |
| 12?14 | 25639 | -10.0632 | -26.0167 | -10.0833 | 6.0167 |
| 15?17 | 25587 | -10.0572 | -26.3333 | -10.0167 | 6.1667 |

## Service reconstruction and held-out comparison

The synthetic appointment duration is the generated consultation duration in minutes. The validation requires an attended appointment, valid check-in, start at or after check-in, positive finite recorded and elapsed durations and agreement within 0.10 minutes. It retains 85,366 synthetic rows and excludes 14 attended rows. Nonattended records are ineligible. The Hangu reference contributes 6,637 positive estimates; 0 source rows failed the positivity and finite-value check. Hangu ServTime uses the smaller of the within-session time to the next consultation start and the elapsed time to prescription payment when both exist. Its release already excludes durations below three or above 60 minutes. The Parquet records source, sample key, duration and split. Hangu keys are source row positions and synthetic keys are appointment IDs. [Medscheduler fields](https://medscheduler.readthedocs.io/en/latest/user-guide/outputs_overview.html) ? [Hangu methods](https://doi.org/10.3390/data8030047)

Each source has its own chronological holdout, the latest roughly 20% of distinct dates or Hangu sessions. The empirical CDF uses training samples. Exponential, Gamma and Lognormal fits use maximum likelihood with location fixed at zero. The maximum CDF distance and median/p95 accuracy are descriptive checks on held-out samples. The CSV also gives summary moments and percentiles. HospitalOPD proxies were excluded from service calibration.

All 14 excluded attended synthetic records had zero recorded duration. The positive synthetic samples averaged 17.50 minutes with CV 0.633, and the Hangu samples averaged 13.37 minutes with CV 0.465. Keep the sources separate when sampling. [Pinned Hangu Data.csv](https://github.com/fenghaolin/HanguData)

| source | distribution | train_n | holdout_n | holdout_cdf_distance | fitted_p95_min | holdout_p95_min |
| --- | --- | --- | --- | --- | --- | --- |
| hangu_consultation | Lognormal | 5225 | 1412 | 0.0581 | 24.9699 | 24.7133 |
| hangu_consultation | Empirical | 5225 | 1412 | 0.0618 | 25.0000 | 24.7133 |
| hangu_consultation | Gamma | 5225 | 1412 | 0.0741 | 24.1020 | 24.7133 |
| hangu_consultation | Exponential | 5225 | 1412 | 0.3037 | 40.2952 | 24.7133 |
| synthetic_appointment | Empirical | 68262 | 17104 | 0.0051 | 38.4000 | 38.3000 |
| synthetic_appointment | Gamma | 68262 | 17104 | 0.0463 | 41.6724 | 38.3000 |
| synthetic_appointment | Lognormal | 68262 | 17104 | 0.0890 | 54.5449 | 38.3000 |
| synthetic_appointment | Exponential | 68262 | 17104 | 0.1409 | 52.4116 | 38.3000 |

## HospitalOPD visit pathways and timestamp ordering

The pathway audit found repeated event rows, multiple orders per visit, missing endpoints, and conflicting timestamps. Stage intervals describe elapsed time between recorded milestones. Encounter anchors and stage intervals were used for descriptive context. [HospitalOPD source](https://data.mendeley.com/datasets/j2hd2239dr/1)

## Renewal and renewal-reward suitability

Use the synthetic calendar day as a candidate simulation boundary. Hangu?s recorded half-day session is a separate candidate for consultation-process analysis. HospitalOPD provides dates but no confirmed staffed session boundaries. Within synthetic days, consecutive check-in gaps have lag-one correlation -0.256 over 80,208 adjacent gap pairs. Synthetic service durations ordered by start have lag-one correlation 0.003 over 82,780 within-day pairs. The Hangu comparator gives 0.064 over 6,256 within-session pairs. These are descriptive and can reflect scheduling, patient mix or shared measurement. They do not establish iid renewal cycles.

The first check-in interval omits the gap from session start, and the last observed gap is truncated by the boundary. Missing attendance, delayed check-ins and daily changes in appointment intensity undermine a single renewal law. Hangu estimates omit direct endpoints and filter extreme durations. HospitalOPD has minute resolution, missing endpoints and uncertain staffing. Report finite-session throughput, waiting minutes, service minutes and overtime as simulation rewards. An empirical long-run renewal-reward ratio requires evidence of regeneration and consistently observed cycle intervals and rewards.

## Recommended assumptions for the upgraded simulation

Use the historical slot calendar as the schedule and distinct slots as capacity opportunities. For a generated schedule, use weekday and scheduled period for unique-slot utilization, then assign at most one active booking per slot after cancellation and rebooking. For a retrospective replay, use the realized attended records and their observed check-ins. For a forward simulation, model cancellation separately and apply the weekday-by-period show probability among resolved outcomes. Draw arrival offsets from the matching attended empirical pool, falling back to pooled scheduled period if the weekday-period pool is empty. Allow early arrivals, including those before 08:00, to wait until service opens. Treat scheduled and check-in times as different events.

Use positive synthetic empirical consultation durations as the primary same-source service model. Draw independently of arrival offsets as an explicit baseline, and use the Hangu empirical and Lognormal distributions as external sensitivities. Use minutes, a single work-conserving FIFO queue ordered by check-in, and appointment ID as a deterministic tie-break. Test three interchangeable servers as a staffing scenario. Set opening from the first scheduled slot and nominal closing fifteen minutes after the last slot, begin each modeled day empty, admit the day?s generated eligible arrivals including early and late arrivals, and allow service to finish after nominal closing. Record overtime separately. Verify staffing, opening rules, abandonment, carryover and cancellation/rebooking policies before treating these scenario assumptions as operational facts.

Inputs and prior simulation outputs were hash-checked. The Hangu reference SHA-256 is bf4e377c0fd9b4adf65a53b2b2a53d60391808dfdc6d752877c28b6b05956bc8. No machine learning models were trained.

[Slot utilization](../results/eda/slot_utilization.csv) ? [No-show rates](../results/eda/no_show_by_period.csv) ? [Arrival offsets](../results/eda/arrival_offset_distribution.csv) ? [Service fits](../results/eda/service_distribution_comparison.csv)
