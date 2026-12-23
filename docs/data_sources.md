# Data Sources, Provenance, and Licensing

This repository publishes **only** reviewed aggregate tables (`results/`), curated figures (`figures/`), extracted structural inputs (`inputs/`), and code. Raw third-party datasets, patient-level records, reconstructed duration tables, and `phase1/phase2_parameters.json` are excluded for privacy and third-party licensing hygiene.

To reproduce the full research pipeline locally, obtain each third-party dataset independently from its official source and place the files at the paths expected by `phase0_audit.py` and `phase1_calibration.py`.

---

## 1. Source Inventory and Classification

| Dataset | Nature | Role in Study | Included in Public Repo? | Official Source |
|---|---|---|---|---|
| **Outpatient Scheduling Dataset** (`medscheduler` v0.2.2) | **Synthetic** | Appointment slot calendar, attendance outcomes, check-in timing offsets | **No** (aggregate counts only in [`calendar.csv`](../results/calibration/calendar.csv)) | [github.com/carogaltier/outpatient-scheduling-dataset](https://github.com/carogaltier/outpatient-scheduling-dataset) |
| **RFID Timestamp & Survey Dataset** (Safdar, 2021) | **Real observed** | Primary calibration of 3 service durations and 2 inter-station transfer intervals (Sample B: 473 visits; Sample C: 376 visits). Survey excluded. | **No** (aggregate stats only in [`flow.csv`](../results/calibration/flow.csv) & [`fit_validation.csv`](../results/calibration/fit_validation.csv)) | [data.mendeley.com/datasets/r8fx32jpzy/1](https://data.mendeley.com/datasets/r8fx32jpzy/1) · DOI: `10.17632/r8fx32jpzy.1` |
| **NCHS NAMCS 2019 Public Use Data** | **Real survey** | External plausibility reference for physician contact time only (not used as simulation input) | **No** (unweighted summary only in [`namcs_reference.csv`](../results/calibration/namcs_reference.csv)) | [ftp.cdc.gov/pub/Health_Statistics/NCHS/Dataset_Documentation/NAMCS/2019/](https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Dataset_Documentation/NAMCS/2019/) |
| **Archived Queuing Workbook** (`data.xlsx`) | **Real/external** | Audited in Phase 0 and **archived / excluded** from all modeling and release | **No** | Excluded (undocumented waiting-time units and ambiguous progress columns) |
| **Demo Fictional Patterns** (`demo.py`) | **Hand-written synthetic** | 4 illustrative duration vectors and 32 deterministic visits for software verification only | **Yes** (hardcoded in [`demo.py`](../demo.py)) | Authored for this repository; not research data |

---

## 2. Expected Local File Placement and Fields

When running the full private reproduction pipeline (`phase0_audit.py` → `phase1_calibration.py` → Phases 2–4), place the downloaded files in the repository root as follows (all of these paths are ignored by [`.gitignore`](../.gitignore)):

```text
<repo-root>/
├── appointments.csv
├── slots.csv
└── data_external/
    ├── rfid/
    │   └── RFID data.xlsx
    └── namcs/
        ├── NAMCS2019-stata.dta
        └── doc2019-508.pdf
```

### 2.1 Medscheduler Synthetic Appointment Files (Repository Root)
- **Pinned upstream commit:** `83646c2487cf7c4449300f4e8ef2ac61d10fd224`
- **Verified Git blob SHA-1 hashes** (checked automatically by `phase0_audit.py`; preserve original line endings):
  - `appointments.csv`: `3116150b356e5b7e6abc6af489ef63dadec21f4a`
  - `slots.csv`: `376fa93b06c9af5fa87f01eb2ba87251288b5c12`
- **Key fields used:**
  - `slots.csv`: `slot_id`, `appointment_date`, `appointment_time`, `is_available` (104,360 slots across 2,609 weekdays, 2016–2025).
  - `appointments.csv`: `slot_id`, `appointment_date`, `appointment_time`, `status` (`attended`, `did not attend`, `cancelled`, `unknown`, `scheduled`), `scheduling_date`, `check_in_time` (110,508 records).

### 2.2 RFID Event Log (`data_external/rfid/RFID data.xlsx`)
- **Required sheet and columns (`Sheet1`, 500 rows × 10 columns):**
  - Column 0: Patient/record identifier (`Mr No`, used only for in-memory deduplication/strict-filter checks; never exported).
  - Columns 1–9 (US 12-hour timestamps): `registration arrival time`, `registration process start time`, `registration process end time`, `vitals arrival time`, `vitals process start time`, `vitals process end time`, `doctor station arrival time`, `doctor station process start time`, `doctor station process end time`.
- **Why `survey data.xlsx` is excluded from modeling:** Phase 0 linkage auditing showed no visit date or encounter key between RFID and Survey, type collisions across numeric/string IDs, and systematic differences between strict 1:1 matched records and unmatched records (e.g., 2021 share 23.96% vs. 1.75%, mean doctor wait 17.01 vs. 9.87 min). Survey data is therefore never used to calibrate waiting penalties or satisfaction models.

### 2.3 NAMCS 2019 (`data_external/namcs/`)
- **Files:** `NAMCS2019-stata.dta` (8,250 rows × 979 columns) and official codebook `doc2019-508.pdf`.
- **Key fields verified by `phase0_audit.py`:** `TIMEMD` (physician contact minutes, 0–89 and top-coded at 90), `TIMEMDFL` (imputation flag), `PHYS`, `PHYCODE`, `SPECCAT` (specialty category; `1` = primary care), `SENBEFOR`, `PASTVIS`, `PATWT`, `PHYSWT`, `CSTRATM`, `CPSUM`.
- **Usage boundary:** Provides unweighted external plausibility summaries only; never linked to RFID or Medscheduler and never used as a simulation input.

---

## 3. Privacy Review and Local Generation of `phase2_parameters.json`

During release privacy review, `phase1/phase2_parameters.json` was found to contain five-dimensional joint duration frequency tables with many unique combinations (**396 unique 5-tuples among 473 visits in Sample B** and **357 among 376 visits in Sample C**). Even without patient identifiers or dates, publishing near-unique multi-dimensional clinical duration tuples creates avoidable re-identification risk relative to the source workbook.

Therefore:
- `phase1/phase2_parameters.json`, `phase0/private/RFID_B.csv`, and `phase0/private/RFID_C.csv` are **excluded from Git and ignored by `.gitignore`**.
- Users reproducing the full study locally regenerate them from their own copies of the source files by running:

```powershell
.\.venv\Scripts\python.exe -B phase0_audit.py
.\.venv\Scripts\python.exe -B phase1_calibration.py
```

These commands create `phase0/` and `phase1/` locally without modifying the reviewed public tables under `results/`.

---

## 4. Third-Party Licensing and Attribution

Code licensing for this repository is **strictly independent** of third-party datasets and Python packages. Users must comply with the original terms of every external source:

1. **Outpatient Scheduling Dataset / `medscheduler`:**
   - Author: Carolina González Galtier (2025).
   - Generator library (`carogaltier/medscheduler`, v0.2.2): **MIT License**.
   - Dataset repository (`carogaltier/outpatient-scheduling-dataset`): Verify upstream repository terms before redistributing raw CSV files.
   - Citation: *Carolina González Galtier. medscheduler: A synthetic outpatient appointment simulator, 2025.* `https://github.com/carogaltier/medscheduler`
2. **RFID Timestamp and Electronic Survey Data for Patient Experience:**
   - Author: Saria Safdar (2021), Mendeley Data, V1. DOI: `10.17632/r8fx32jpzy.1`.
   - License: **Creative Commons Attribution 4.0 International (CC BY 4.0)** — attribution required when citing or using the dataset.
   - Citation: *Safdar, Saria (2021), "RFID timestamp and electronic survey data for patient experience", Mendeley Data, V1, doi: 10.17632/r8fx32jpzy.1.*
3. **National Ambulatory Medical Care Survey (NAMCS) 2019 Public Use Data File:**
   - Source: National Center for Health Statistics (NCHS), Centers for Disease Control and Prevention (CDC).
   - Terms of use: Governed by **Section 308(d) of the Public Health Service Act** — restricted strictly to statistical reporting and analysis; any attempt to identify or link individuals, physicians, or medical establishments is prohibited.
   - Disclaimer: *This study used data from the 2019 National Ambulatory Medical Care Survey (NAMCS) obtained from the National Center for Health Statistics (NCHS). Findings and conclusions are those of the authors and do not represent the views of NCHS or CDC.*
4. **Repository Code License:**
   - Original source code and documentation in this repository are licensed under the [MIT License](../LICENSE) (Copyright (c) 2026 machinetx). This license applies solely to original code and documentation, never to excluded third-party datasets.
