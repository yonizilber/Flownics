# Model tools (run on the PC)

Code for the run heart-rate and race-time model. **The data is never in this repo**: it lives in
`~/flownics-data/` (personal health data; the repo is public). Python env: `conda activate flownics_model`.

1. `pull_phone.py`: copies the app's FIT files, database and raw Garmin answers from the phone, read-only.
2. Put the Garmin account export (the zip from "Export Your Data") in `~/flownics-data/garmin-export/`.
3. `census.py`: lists every field of every source, with coverage, into `~/flownics-data/census/`
   (CSV, a catalog to decide on, and an HTML report). No field is dropped without a line in the catalog.
4. `features.py` (after the app's DatasetExport), `banister.py`, `monitoring.py`, `walking.py`: the model table
   and the day-level inputs, in `~/flownics-data/dataset/`.
5. `train.py` → `report.py`: the heart-rate model and its report. `improve.py`: the tries to improve it.
6. `fitness.py` → `fitness_report.py`: pace at heart rate 150 from everyday runs.
7. `insights.py`, `recovery_drift.py`: what moves heart rate, heat, the reverse prediction, recovery in
   stops, drift. Dev runs only (the last 20% are kept for one final check).
8. Reports in `~/flownics-data/reports/`: `insights_report.py` (the main summary), `science_report.py`
   (the findings as a short scientific report), `linkedin_card.py` (a 1080×1350 card and the post text).
