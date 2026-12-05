# GitHub Release Audit

## Scope and disposition

This review follows the Austin Crime Analytics workflow of selecting files explicitly, checking a standalone snapshot, and testing the staged inventory in a disposable Git repository. The outpatient archive was inspected recursively, including the final reports, research scripts, aggregated results, figures, and all four exploratory experiment directories. This folder is a release candidate for owner review. The audit grants no project-wide reuse license. Third-party source terms are documented separately.

| Source or output | Provenance, privacy and release decision |
| --- | --- |
| `appointments.csv` | Medscheduler synthetic data. The publisher lists CC BY 4.0 and confirms the data are generated. The table still contains linkable appointment, slot and patient keys, outcomes and visit timings. Excluded in favor of source attribution and aggregates. |
| `patients.csv` | Same synthetic source and license. The schema contains generated names, dates of birth, sex and patient IDs. Excluded as person-shaped microdata. |
| `slots.csv` | Same synthetic source and license. This is a date/time availability calendar that joins to appointments by slot key. Excluded as a raw source table. |
| `HospitalOPD-noname.csv` | Local schema and size match the project audit's identification of the Mendeley HospitalOPD record, whose license is CC BY 4.0. The local table includes linkable patient and visit IDs, exact timestamps, populated clinician-name fields, and lab, imaging, and medication descriptors. The filename and publisher's anonymization description do not resolve the local linkage and disclosure concerns. Excluded. |
| `data-08-00047-v2.pdf` | Feng et al. data descriptor. The article is CC BY 4.0. The separate Hangu dataset is CC BY-NC-SA 4.0 and has patient/session-linked clinical attributes. The release cites the descriptor and data source and excludes the PDF, underlying rows and derived service samples. |
| `fifo_results/` and `policy_comparison/` | Early replay and dynamic queue-priority experiments, including visit-level inputs, exclusions and per-patient changes. Entire directories excluded. |
| `mmc_results/` and `staffing_comparison/` | Early short-horizon and steady-state M/M/c checks and FIFO staffing replay, including simulation traces. Entire directories excluded. |
| `results/processed/`, exact-date tables and replication records | All three processed Parquets, sampled date and split lists, and replication-level simulation metrics excluded. |
| Research reports, numbered scripts and selected results | Retained research code 05–09, aggregate outputs and original figures. Public copies of the input-audit reports omit exact HospitalOPD time extrema, rare pathway tables, and individual-stage detail. The corresponding data-quality and service-duration CSVs stay in the archive. Release documentation redirects links to omitted artifacts. |
| Caches and machine-local files | Bytecode, temporary files, environment folders, editor files, credentials and machine-specific files excluded. |

[Sources and terms](../PROJECT_GUIDE.md#source-attribution) · [Exact release manifest](github_release_files.txt)

## Verification

| Check | Result |
| --- | --- |
| Original project | Before and after SHA-256 inventories matched for all 78 original files. |
| Research values | The final report and release README were checked against the archived aggregate held-out comparison and interval table for the three flagship policies. |
| Code and results | All included scripts, aggregate CSVs and figures match their archived originals byte for byte. |
| Disclosure and paths | Reviewed report content, all release CSV schemas and source schemas. Scanned release text for common credential formats, contact information and absolute local paths. Checked PNG structure, metadata and plotted content. |
| Links | All 93 local Markdown destinations resolve in the release. Six original figures passed structural and visual review. Key upstream data and license pages were checked at their publisher locations. |
| Environment | Ran the queue engine and cost-model self-checks using the release copy and the installed research versions. A fresh dependency install and full archive rerun were outside this snapshot verification. |
| Git staging | In a disposable standalone Git repository, staged the release copy, verified the exact path list and staged contents against the manifest and release files, and passed 17 excluded-path probes with Git. All 45 staged files matched the manifest. The temporary repository was removed after the check. No commit, remote, push, or publication occurred. The release directory contains no Git metadata. |

The scenario comparisons describe a synthetic outpatient model under hypothetical prices. They cannot establish real hospital staffing recommendations. The upstream project owner can select a code and documentation license before publication.

[README](../README.md) · [Project guide](../PROJECT_GUIDE.md)
