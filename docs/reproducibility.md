# Reproducibility Guide

This guide documents two execution paths:
1. **Public verification path (no private data required):** Runs the standalone synthetic demonstration (`demo.py`), renders the English value stream chart from reviewed aggregates (`value_stream.py`), and executes the data-free automated test suite.
2. **Full local research reproduction (requires user-obtained private inputs):** Regenerates Phases 0–4 from raw third-party sources in strict order.

---

## 1. Environment and Dependencies

All release checks were verified on **64-bit CPython 3.13.9** (Windows PowerShell 5.1) with seven direct dependencies pinned in [`requirements.txt`](../requirements.txt):

| Package | Pinned Version | Role |
|---|---|---|
| `numpy` | `2.4.6` | Deterministic `SeedSequence` streams, vectorized quantiles, matrix assembly |
| `pandas` | `2.3.3` | Calendar/RFID auditing, CSV/Stata ingestion, aggregate tables |
| `scipy` | `1.16.3` | `scipy.optimize.milp` (HiGHS 1.8.0), parametric fits, Spearman correlation |
| `simpy` | `4.1.2` | Discrete-event simulation engine |
| `matplotlib` | `3.10.6` | Report figures and English value stream diagram |
| `openpyxl` | `3.1.5` | Reading `RFID data.xlsx` in local Phase 0/1 runs |
| `pypdf` | `6.19.0` | Verifying NAMCS codebook fields in `doc2019-508.pdf` |

Create an isolated virtual environment from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On macOS or Linux, substitute `.venv/bin/python` for `.\.venv\Scripts\python.exe`.

---

## 2. Public Verification Path (No Private Inputs)

### 2.1 Standalone Synthetic Demo
Runs one fictional clinic day (32 deterministic visits, 4 hand-written duration vectors) through the production MILP shift solver (`phase3.optimizer.Planner`), SimPy engine (`phase4.adapter.full_day`), and `PaidWorker` payroll ledger:

```powershell
.\.venv\Scripts\python.exe demo.py
```

- **Expected output:** Prints the legal shift assignment table (with local start/end times, breaks, and authorized closers), `Completed 32/32`, planned/paid hours, relative labor cost, per-station mean waits, and total wait summary (`Mean`, `P95`, `Above 30 min`).
- **Scope note:** `demo.py` never writes into `results/` or `figures/`, and its output is strictly an engineering sanity check—not a research estimate.

### 2.2 Automated Test Suite
Run all unit, invariant, accounting, MILP, and dispatch-causality tests via Python's built-in `unittest` runner (or `pytest` if installed in your environment):

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -v
```

- **Expected result in a clean public checkout:** **101 tests discovered → 83 passed, 18 skipped (`OK (skipped=18)`)**.
- **Why 18 tests are explicitly skipped:**
  - `test_phase1_calibration.py` (**4 skipped**): `test_calendar_balance`, `test_date_coverage_and_intervals`, `test_json_round_trip`, `test_time_conservation` — require local `phase0/` and `phase1/` outputs.
  - `phase2/test_phase2.py` (**6 skipped**): `test_coupling`, `test_historical_replay`, `test_mixture` (require private Phase 1 calibration and source calendar) plus `test_staff_balance`, `test_trace_reconstruction`, `test_volume_and_crn` (require local `phase2/results/kpi.csv` full-run outputs).
  - `phase3/test_phase3.py` (**4 skipped**): `test_crn` and `test_isolation` (require local Phase 2 experiment panel), `test_frozen_recommendation` (requires `phase3/results/freeze.json`), and `test_locked_validation` (requires `phase3/results/validation_lock.txt`).
  - `phase4/test_phase4.py` (**3 skipped**): `test_date_isolation` and `test_input_pairing` (require local Phase 3 `validation_lock.txt`), and `test_delivery` (requires local Phase 4 `validation_lock.txt`).
  - `queueing_analysis/test_infinite_server.py` (**1 skipped**): `test_date_split_isolation` (requires local Phase 1–4 date panels); all 9 analytical $M/M/\infty$, $M/D/\infty$, conservation, and small-sample tests pass with no private data.
- **Full research environment:** When all local Phase 0–4 inputs and outputs exist, all **101 tests pass (0 skipped)**.

### 2.3 Regenerating the English Value Stream Figure
The English value stream chart ([`figures/01_value_stream.png`](../figures/01_value_stream.png)) reads only reviewed Sample B aggregates from [`results/calibration/flow.csv`](../results/calibration/flow.csv):

```powershell
.\.venv\Scripts\python.exe -B value_stream.py
```

---

## 3. Full Private Research Reproduction (Phases 0–4)

### 3.1 Prerequisites
1. Download the third-party datasets listed in [`data_sources.md`](data_sources.md) and place them at:
   - `appointments.csv` and `slots.csv` in the repository root (preserving exact Git blob SHA-1 hashes)
   - `data_external/rfid/RFID data.xlsx`
   - `data_external/namcs/NAMCS2019-stata.dta` and `data_external/namcs/doc2019-508.pdf`
2. Ensure no stale `phase0/`, `phase1/`, `phase2/results/`, `phase3/results/`, or `phase4/results/` folders exist before starting a clean reproduction.

### 3.2 Exact Execution Order

Run each stage sequentially from the repository root (`-B` avoids writing `__pycache__` files):

```powershell
# Phase 0: Audit source inputs, check SHA-1 blobs, export private RFID B/C durations
.\.venv\Scripts\python.exe -B phase0_audit.py

# Phase 1: Calendar reconstruction, leave-one-date-out fits, local phase2_parameters.json
.\.venv\Scripts\python.exe -B phase1_calibration.py
.\.venv\Scripts\python.exe -B phase1_calibration.py --verify

# Phase 2: Pilot check, Erlang C theory check, full 34,200-day simulation, verification & figures
.\.venv\Scripts\python.exe -B -m phase2.experiments pilot
.\.venv\Scripts\python.exe -B -m phase2.experiments theory
.\.venv\Scripts\python.exe -B -m phase2.experiments full
.\.venv\Scripts\python.exe -B -m phase2.experiments verify
.\.venv\Scripts\python.exe -B -m phase2.experiments figures

# Phase 3: Pilot, Phase 2 reconciliation, MILP+SimPy development & freeze, holdout validation, figures
.\.venv\Scripts\python.exe -B -m phase3.experiments all

# Phase 4: Audit, pilot, contingency selection & lock, holdout stress validation, figures & full replay check
.\.venv\Scripts\python.exe -B -m phase4.experiments all
.\.venv\Scripts\python.exe -B -m phase4.verify

# Queueing-theoretic enhancement (analytical M/M/inf & M/D/inf check + controlled comparison)
.\.venv\Scripts\python.exe -B -m queueing_analysis.infinite_server all

# Full automated verification (expects 101 passed, 0 skipped)
.\.venv\Scripts\python.exe -B -m unittest discover -v
```

### 3.3 Random Seeds, Parallelism, and Expected Outputs

| Phase | Config File | Master Seed | Workers | Local Output Directory (Git-Ignored) |
|---|---|---:|---:|---|
| Phase 0 | — | — | 1 | `phase0/` (`data_quality_summary.csv`, `private/RFID_{B,C}.csv`) |
| Phase 1 | — | `20261221` | 1 | `phase1/` (`phase2_parameters.json`, `calendar_daily.csv`, `flow.csv`, `fit_validation.csv`) |
| Phase 2 | [`phase2/config.json`](../phase2/config.json) | `20261221` | 5 | `phase2/results/` (`kpi.csv`, `theory.csv`, `dates.csv`, `paired.csv`, `staff.csv`) |
| Phase 3 | [`phase3/config.json`](../phase3/config.json) | `20261222` | 5 | `phase3/results/` (`freeze.json`, `validation_lock.txt`, `baseline_comparison.csv`, `selected_roster.csv`) |
| Phase 4 | [`phase4/config.json`](../phase4/config.json) | `20261224` | 5 | `phase4/results/` (`policy_lock.json`, `validation_lock.txt`, `stress_summary.csv`, `dispatch_audit.csv`) |

### 3.4 Environment and Reproducibility Caveats
- **HiGHS tie-breaking:** Exact MILP optimal objective values are deterministic to machine precision (`mip_rel_gap = 0`), though minor tie-breaking among symmetric solutions can vary across HiGHS library versions. `phase3/optimizer.py` canonicalizes interchangeable employees deterministically, and `freeze.json` / `policy_lock.json` lock exact schedules via SHA-256 before validation.
- **Runtime:** Full multi-process simulation across Phases 2–4 takes several minutes on a modern 5-core workstation (Phase 2 full ~25–30 seconds; Phase 3 development + validation ~1–3 minutes; Phase 4 + replay verification ~2–4 minutes).
- **Protected public aggregates:** None of the reproduction commands overwrite the reviewed public CSVs in `results/` or the curated figures in `figures/`; local outputs are written strictly under `phase0/`, `phase1/`, and `phase[234]/{results,figures}/`, all of which are excluded by `.gitignore`.
