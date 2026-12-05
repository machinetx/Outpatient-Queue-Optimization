# Project Guide

## Read the study

Start with the [final research report](reports/final_research_report.md) and [final results summary](reports/final_results_summary.md). Use the [methodology](reports/final_methodology_and_assumptions.md) for the calibration split, weighting, cost formula, and uncertainty. The [held-out comparison](results/validation/out_of_sample_comparison.csv) and [service intervals](results/validation/service_level_confidence_intervals.csv) contain the numeric evidence behind the two validation figures.

## Navigate the release

| Location | Purpose |
| --- | --- |
| [reports/](reports/) | Research narrative, model design, input provenance, and publication audit |
| [scripts/](scripts/) | SimPy dispatcher (05), experiments (06), cost accounting (07), optimization (08), and held-out validation (09) |
| [results/eda/](results/eda/) | Selected synthetic attendance, exposure and arrival summaries, plus aggregated service-fit diagnostics |
| [results/simulation/](results/simulation/) | Aggregated simulation comparisons and the Erlang C benchmark |
| [results/optimization/](results/optimization/) | Scenario-level cost, Pareto, and robustness outputs |
| [results/validation/](results/validation/) | Frozen policy selections and aggregated development and held-out metrics |
| [results/figures/](results/figures/) | Original aggregate simulation, optimization, and validation figures |

## Run the data-free checks

In an isolated Python 3.13 environment, run the following from the release root. The direct dependencies record versions from the archived analysis environment.

```sh
python -m pip install -r requirements.txt
python -B scripts/05_build_queue_simulator.py
python -B scripts/07_staffing_cost_model.py
```

These checks exercise the queue engine and cost model using built-in examples. The tables and figures can be reviewed directly from this snapshot.

## Archived experiment reproduction

The full experiments require an independent private working copy and the matching archived inputs. Scripts 06–09 are preserved as research code, and the experiment drivers write generated outputs in their working tree.

- Scripts 06 and 08 require the source slot calendar and the archived `clean_appointments.parquet`, `appointment_arrivals.parquet`, and `service_time_samples.parquet` under `results/processed/`, plus the included service-fit summary.
- Script 09 additionally requires the archived `results/optimization/sampled_calendar_dates.csv`. It reconstructs the development/validation split and refits the synthetic calibration with validation dates excluded.
- The publication snapshot excludes those local inputs. The archive has no complete raw-to-Parquet build pipeline. Downloading the cited source data alone is insufficient for an exact rerun.

## Source attribution

- **Synthetic appointment inputs.** Caroline Galtier's Synthetic Outpatient Scheduling Dataset, generated with Medscheduler v0.2.2, supplies appointments, patients, and slots. The publisher lists CC BY 4.0. [Dataset and license](https://github.com/carogaltier/outpatient-scheduling-dataset#licensing-and-reuse)
- **External service-time sensitivity.** Feng et al. (2023), *A Dataset of Service Time and Related Patient Characteristics from an Outpatient Clinic*, Data 8(3), 47. The article is CC BY 4.0 and the Hangu dataset is separately CC BY-NC-SA 4.0. The study reports aggregate duration-fit and queue-sensitivity results. [Article](https://doi.org/10.3390/data8030047) · [Dataset and terms](https://github.com/fenghaolin/HanguData)
- **Process context.** Batool, Mehmood, and Zafar, *HospitalOPD*, version 1, Mendeley Data. The source lists CC BY 4.0. Its real-world event records are excluded from this release. [Publisher record and license](https://data.mendeley.com/datasets/j2hd2239dr/1)

[Publication audit](reports/github_release_audit.md) · [File manifest](reports/github_release_files.txt)
