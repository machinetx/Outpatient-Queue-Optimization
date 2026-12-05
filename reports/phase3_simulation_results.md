# Phase 3 simulation results

Each stochastic scenario used 200 replications of the same 25 historical slot dates. Matched historical replay uses the same dates. Full-calendar replay is reported separately. Reported intervals quantify Monte Carlo uncertainty under the model assumptions.

## Three-server comparisons

| scenario | policy | replications | perceived_mean | perceived_mean_lower95 | perceived_mean_upper95 | perceived_p95 | operational_mean | utilization_pct | overtime_service_hours | planned_staff_hours |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| historical_replay_matched_complete_case | Fixed_3 | 1 | 0.285 | — | — | 0.000 | 0.018 | 31.735 | 1.422 | 750.000 |
| historical_replay_full_complete_case | Fixed_3 | 1 | 0.354 | — | — | 0.000 | 0.041 | 31.949 | 118.976 | 77,580.000 |
| historical_replay_full_14_sampled_sensitivity | Fixed_3 | 1 | 0.354 | — | — | 0.000 | 0.041 | 31.954 | 118.976 | 77,580.000 |
| appointment_independent_synthetic | Fixed_3 | 200 | 0.429 | 0.419 | 0.438 | 0.380 | 0.088 | 31.737 | 1.251 | 750.000 |
| appointment_day_block_synthetic | Fixed_3 | 200 | 0.349 | 0.341 | 0.357 | 0.006 | 0.038 | 31.814 | 1.263 | 750.000 |
| appointment_hangu_empirical | Fixed_3 | 200 | 0.362 | 0.354 | 0.371 | 0.005 | 0.021 | 24.326 | 0.405 | 750.000 |
| appointment_hangu_lognormal | Fixed_3 | 200 | 0.362 | 0.353 | 0.371 | 0.005 | 0.021 | 24.330 | 0.390 | 750.000 |
| appointment_hangu_empirical_mean_matched | Fixed_3 | 200 | 0.411 | 0.402 | 0.421 | 0.205 | 0.071 | 31.808 | 0.923 | 750.000 |
| appointment_hangu_lognormal_mean_matched | Fixed_3 | 200 | 0.410 | 0.401 | 0.420 | 0.191 | 0.070 | 31.814 | 0.897 | 750.000 |
| homogeneous_poisson_empirical | Fixed_3 | 200 | 3.185 | 3.123 | 3.247 | 27.803 | 0.687 | 28.792 | 24.250 | 750.000 |
| nhpp_empirical | Fixed_3 | 200 | 1.423 | 1.386 | 1.459 | 8.176 | 0.533 | 31.608 | 3.578 | 750.000 |

The matched three-server replay averaged 0.285 minutes of perceived waiting, versus 0.429 [0.419, 0.438] for the primary stochastic design. Replay is a fixed historical reconstruction.

The full complete-case replay retains 85,380 attended appointments in its attendance denominator, serves 85,366 and reports 14 excluded zero-duration records. The seeded full-replay sensitivity assigns an empirical duration to each of those 14 records and completes all 85,380. These two replay outputs are fixed reconstructions with no Monte Carlo interval.

## Staffing trade-offs

Among fixed staffing levels, Fixed_4 minimizes mean perceived waiting at 0.345 minutes [0.337, 0.353], using 40.0 planned clinician hours per day. The best two-hour reinforcement by the same criterion is Support_12_14. Its mean perceived waiting is 19.865 minutes [19.568, 20.162], using 12.0 planned clinician hours per day. Waiting alone ranks staffing and supplies no cost optimum.

Adding the fourth server reduced mean perceived waiting by 0.083 minutes (paired 95% interval 0.079–0.088 minutes) while adding 10 planned clinician hours per day. Planned utilization fell from 31.7% to 23.8%. At equal staffing hours, moving reinforcement from 13:00–15:00 to 12:00–14:00 reduced mean perceived waiting by 0.303 minutes (paired 95% interval 0.149–0.458), while adding 1.713 clinician-hours of overtime service per 25 days (paired 95% interval 1.561–1.866).

| policy | replications | perceived_mean | perceived_mean_lower95 | perceived_mean_upper95 | perceived_p95 | operational_mean | utilization_pct | overtime_service_hours | planned_staff_hours |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Fixed_1 | 200 | 36.396 | 35.748 | 37.043 | 111.531 | 36.055 | 88.514 | 17.989 | 250.000 |
| Fixed_2 | 200 | 1.636 | 1.606 | 1.666 | 11.912 | 1.295 | 47.582 | 1.367 | 500.000 |
| Fixed_3 | 200 | 0.429 | 0.419 | 0.438 | 0.380 | 0.088 | 31.737 | 1.251 | 750.000 |
| Fixed_4 | 200 | 0.345 | 0.337 | 0.353 | 0.000 | 0.004 | 23.803 | 1.248 | 1,000.000 |
| Baseline_1doctor | 200 | 36.396 | 35.748 | 37.043 | 111.531 | 36.055 | 88.514 | 17.989 | 250.000 |
| Two_doctors_all_day | 200 | 1.636 | 1.606 | 1.667 | 11.912 | 1.296 | 47.582 | 1.367 | 500.000 |
| Support_08_10 | 200 | 24.224 | 23.758 | 24.689 | 89.035 | 23.883 | 73.921 | 17.513 | 300.000 |
| Support_09_11 | 200 | 21.552 | 21.172 | 21.932 | 80.246 | 21.211 | 74.235 | 16.571 | 300.000 |
| Support_10_12 | 200 | 20.571 | 20.229 | 20.913 | 74.013 | 20.230 | 74.603 | 15.466 | 300.000 |
| Support_11_13 | 200 | 19.938 | 19.626 | 20.250 | 69.575 | 19.597 | 74.999 | 14.277 | 300.000 |
| Support_12_14 | 200 | 19.865 | 19.568 | 20.162 | 68.490 | 19.524 | 75.469 | 12.868 | 300.000 |
| Support_13_15 | 200 | 20.168 | 19.838 | 20.498 | 69.384 | 19.828 | 76.040 | 11.155 | 300.000 |
| Support_14_16 | 200 | 21.325 | 20.952 | 21.697 | 74.070 | 20.984 | 76.787 | 8.912 | 300.000 |
| Support_15_17 | 200 | 23.566 | 23.127 | 24.005 | 81.121 | 23.225 | 77.695 | 6.190 | 300.000 |
| Support_16_18 | 200 | 27.308 | 26.811 | 27.805 | 88.597 | 26.967 | 78.968 | 2.371 | 300.000 |

The original Support_13_15 policy averages 20.168 minutes and changes mean perceived waiting by -16.227 minutes versus the one-doctor policy (paired 95% interval [-16.639, -15.816]).

Best observed two-hour reinforcement by scenario, with paired differences from Support_13_15.

| scenario | policy | perceived_mean_delta_vs_support13 | perceived_mean_delta_vs_support13_lower95 | perceived_mean_delta_vs_support13_upper95 |
| --- | --- | --- | --- | --- |
| appointment_hangu_lognormal | Support_08_10 | -0.169 | -0.292 | -0.046 |
| appointment_hangu_empirical | Support_08_10 | -0.148 | -0.274 | -0.021 |
| appointment_day_block_synthetic | Support_12_14 | -0.483 | -0.607 | -0.359 |
| appointment_independent_synthetic | Support_12_14 | -0.303 | -0.458 | -0.149 |
| homogeneous_poisson_empirical | Support_08_10 | -2.281 | -2.793 | -1.769 |
| nhpp_empirical | Support_12_14 | -1.063 | -1.276 | -0.851 |

Support_13_15 results under each arrival and service sensitivity.

| scenario | policy | replications | perceived_mean | perceived_mean_lower95 | perceived_mean_upper95 | perceived_p95 | operational_mean | utilization_pct | overtime_service_hours | planned_staff_hours |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| appointment_independent_synthetic | Support_13_15 | 200 | 20.168 | 19.838 | 20.498 | 69.384 | 19.828 | 76.040 | 11.155 | 300.000 |
| appointment_day_block_synthetic | Support_13_15 | 200 | 17.650 | 17.363 | 17.936 | 60.451 | 17.339 | 76.565 | 10.175 | 300.000 |
| appointment_hangu_empirical | Support_13_15 | 200 | 6.917 | 6.807 | 7.026 | 29.270 | 6.576 | 60.196 | 2.263 | 300.000 |
| appointment_hangu_lognormal | Support_13_15 | 200 | 6.852 | 6.744 | 6.960 | 28.853 | 6.512 | 60.220 | 2.205 | 300.000 |
| homogeneous_poisson_empirical | Support_13_15 | 200 | 30.633 | 30.082 | 31.185 | 100.832 | 28.136 | 68.519 | 34.634 | 300.000 |
| nhpp_empirical | Support_13_15 | 200 | 31.443 | 30.781 | 32.106 | 102.152 | 30.554 | 74.402 | 17.433 | 300.000 |

## Service distribution sensitivity

| scenario | service_population_mean_min | perceived_mean | perceived_mean_lower95 | perceived_mean_upper95 | perceived_p95 | operational_mean | utilization_pct | overtime_service_hours | planned_staff_hours |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| appointment_independent_synthetic | 17.504 | 0.429 | 0.419 | 0.438 | 0.380 | 0.088 | 31.737 | 1.251 | 750.000 |
| appointment_hangu_empirical | 13.365 | 0.362 | 0.354 | 0.371 | 0.005 | 0.021 | 24.326 | 0.405 | 750.000 |
| appointment_hangu_lognormal | 13.365 | 0.362 | 0.353 | 0.371 | 0.005 | 0.021 | 24.330 | 0.390 | 750.000 |
| appointment_hangu_empirical_mean_matched | 17.504 | 0.411 | 0.402 | 0.421 | 0.205 | 0.071 | 31.808 | 0.923 | 750.000 |
| appointment_hangu_lognormal_mean_matched | 17.504 | 0.410 | 0.401 | 0.420 | 0.191 | 0.070 | 31.814 | 0.897 | 750.000 |

The source comparisons retain each reference mean. The mean-matched comparisons scale both Hangu variants to the synthetic mean. Mean matching isolates the influence of service-distribution shape and variability within the fixed simulated queue and arrival design.

## Analytical benchmark

| servers | arrival_rate_per_hour | service_rate_per_server_hour | utilization | steady_state_wait_probability | steady_state_mean_queue_wait_min | steady_state_stable |
| --- | --- | --- | --- | --- | --- | --- |
| 3 | 2.751 | 3.428 | 0.268 | 0.052 | 0.418 | True |

The M/M/3 row is a stationary Erlang-C calculation using the homogeneous rate and exponential service with the synthetic mean. It has no appointments, session transitions, early-arrival waits or overtime. Poisson and NHPP simulated rows use the empirical synthetic service distribution.

## Scope and uncertainty

The 25 dates are a deterministic calendar design, not random independent hospital observations. The simulation intervals concern replication variability conditional on the fitted inputs and selected dates. They exclude parameter estimation, staffing and transport uncertainty. Intervals are nominal, with no adjustment for selecting the minimum across policies. Three servers is a scenario assumption.

[Aggregated scenario metrics](../results/simulation/scenario_comparison.csv) · [Staffing metrics and paired intervals](../results/simulation/staffing_comparison.csv) · [Analytical benchmark](../results/simulation/mm3_analytical_benchmark.csv) · [Staffing figure](../results/figures/phase3_staffing_wait.png) · [Distribution figure](../results/figures/phase3_service_distributions.png)
