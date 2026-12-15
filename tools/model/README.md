# Model tools (run on the PC)

Code for the run heart-rate and race-time model. **The data is never in this repo**: it lives in
`~/flownics-data/` (personal health data; the repo is public). Python env: `conda activate flownics_model`.

1. `pull_phone.py`: copies the app's FIT files, database and raw Garmin answers from the phone, read-only.
2. Put the Garmin account export (the zip from "Export Your Data") in `~/flownics-data/garmin-export/`.
3. `census.py`: lists every field of every source, with coverage, into `~/flownics-data/census/`
   (CSV, a catalog to decide on, and an HTML report). No field is dropped without a line in the catalog.
