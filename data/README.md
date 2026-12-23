# Local Data Directory Policy

No raw patient-level datasets, third-party clinical spreadsheets, or derived five-dimensional joint frequency tables are stored in this public repository.

## What Is Excluded (and Ignored by `.gitignore`)
- Synthetic appointment CSVs (`appointments.csv`, `slots.csv`, `patients.csv`) in the repository root
- External clinical files under `data_external/` (`rfid/RFID data.xlsx`, `rfid/survey data.xlsx`, `namcs/NAMCS2019-stata.dta`, `namcs/doc2019-508.pdf`, `queuing/data.xlsx`)
- Locally generated private calibration files (`phase0/private/RFID_B.csv`, `phase0/private/RFID_C.csv`, `phase1/phase2_parameters.json`)
- Any temporary or private files placed under `data/` (everything in `/data/*` except this `data/README.md` is ignored by `.gitignore`)

## What Is Included in the Public Repository
- Reviewed aggregate tables under [`results/`](../results/) (`calibration/`, `simulation/`, `optimization/`, `contingency/`)
- Structural non-patient inputs under [`inputs/`](../inputs/) (`policies.csv`, `excluded_dates.csv`)
- Curated English figures under [`figures/`](../figures/)
- A fully self-contained fictional demonstration in [`demo.py`](../demo.py) requiring no external files

## Obtaining Source Data for Full Reproduction
See [`docs/data_sources.md`](../docs/data_sources.md) for official upstream URLs, DOIs, expected file paths, SHA-1 blob verification hashes, and third-party licensing terms, and [`docs/reproducibility.md`](../docs/reproducibility.md) for the exact local generation sequence.
