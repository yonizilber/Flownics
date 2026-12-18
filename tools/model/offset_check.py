"""Where does the run-level offset come from? Each run predicted out of fold, its offset set against what the run was.

Offset = mean(measured − predicted) over the run's steps (positive: heart rate higher than expected
for that pace and day). Predictions are out of fold (5-fold by run, M3 of train.py), so no run is
predicted by a model that saw it. Each candidate cause is a property of the run, known or measurable:
structure (the app's RunStructure type), duration, pace and its spread, hills, pauses, weather,
season, GPS pace noise, and signs of wrist-sensor trouble (heart rate locked to cadence; jumps).
Writes <data>/dataset/offsets.parquet (one row per run) for the report.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.model_selection import GroupKFold

from train import DAY, RUN_INPUTS, lgbm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    df = pd.read_parquet(args.data / "dataset" / "features.parquet")
    df["outdoor"] = df["temperature_2m"].notna().astype(int)
    full = df.copy()
    df = df[df["hr"].notna() & df["gap"].notna() & (df["t"] >= 60)].reset_index(drop=True)
    cols = RUN_INPUTS + DAY
    pred = np.zeros(len(df))
    for a, b in GroupKFold(5).split(df, groups=df["run"]):
        pred[b] = lgbm(cols).fit(df.iloc[a][cols], df.iloc[a]["hr"]).predict(df.iloc[b][cols])
    df["pred"] = pred
    df["res"] = df["hr"] - df["pred"]

    # The app's structure of each run.
    con = sqlite3.connect(args.data / "phone" / "db" / "flownics.db")
    st = {ext: json.loads(js) for ext, js in con.execute("select a.externalId, r.json from run_structures r join activities a on a.id = r.activityId")}

    rows = []
    for run, g in df.groupby("run"):
        f = full[full["run"] == run]
        s = st.get(run, {})
        hr, cad = f["hr"], f["cadence"]
        rows.append({
            "run": run,
            "date": g["date"].iloc[0],
            "offset": g["res"].mean(),
            "mae": g["res"].abs().mean(),
            # The first 10 minutes against the rest: a wrist sensor often reads wrong early on.
            "offset_first10": g.loc[g["t"] < 600, "res"].mean(),
            "offset_after10": g.loc[g["t"] >= 600, "res"].mean(),
            "type": s.get("type", "?"),
            "minutes": f["t"].max() / 60,
            "km": f["dist_km"].max(),
            "pace_mean": g["gap"].mean(),
            "pace_spread": g["gap"].std(),
            "hilliness": g["gradePercent"].abs().mean(),
            "climb_m": f["climb_m"].max(),
            "paused_share": (f["t"].diff() > 5).sum() * 1.0 / max(1, len(f)),
            "gps_pace_noise": s.get("paceErrorRms"),
            "temperature": g["temperature_2m"].iloc[0],
            "outdoor": int(g["outdoor"].iloc[0]),
            "month": pd.Timestamp(g["date"].iloc[0]).month,
            "hr_mean": g["hr"].mean(),
            "hr_max": f["hr"].max(),
            # Optical heart rate "locked" to the cadence: within 3 of steps/min while running.
            "cadence_lock": ((hr - cad).abs() <= 3).where(cad > 140).mean(),
            "hr_jumps": (hr.diff().abs() > 12).mean(),
            "form": g["form_hr_per_speed"].iloc[0],
            "hrv_vs_base": g["hrv_vs_base"].iloc[0],
            "sleep_h": g["sleep_h"].iloc[0],
            "load_7d": g["load_7d"].iloc[0],
        })
    runs = pd.DataFrame(rows).sort_values("date")
    runs.to_parquet(args.data / "dataset" / "offsets.parquet")

    rng = np.random.default_rng(0)
    out = []
    for c in ["minutes", "km", "pace_mean", "pace_spread", "hilliness", "climb_m", "paused_share", "gps_pace_noise", "temperature", "month",
              "hr_max", "cadence_lock", "hr_jumps", "form", "hrv_vs_base", "sleep_h", "load_7d"]:
        x = runs[[c, "offset"]].dropna()
        rho = spearmanr(x[c], x["offset"]).statistic
        boots = []
        for _ in range(1000):
            i = rng.choice(len(x), len(x))
            boots.append(spearmanr(x[c].iloc[i], x["offset"].iloc[i]).statistic)
        out.append((c, len(x), rho, np.nanpercentile(boots, 2.5), np.nanpercentile(boots, 97.5)))
    cor = pd.DataFrame(out, columns=["property", "runs", "rho", "lo", "hi"]).sort_values("rho", key=abs, ascending=False)
    pd.set_option("display.width", 200)
    print("offset: mean %.2f sd %.2f, |offset| mean %.2f" % (runs["offset"].mean(), runs["offset"].std(), runs["offset"].abs().mean()))
    print("first 10 min vs after: |offset| %.2f vs %.2f" % (runs["offset_first10"].abs().mean(), runs["offset_after10"].abs().mean()))
    print(cor.round(2).to_string(index=False))
    print(runs.groupby("type")["offset"].agg(["count", "mean", "std", lambda x: x.abs().mean()]).round(2))
    print(runs.groupby("outdoor")["offset"].agg(["count", "mean", "std"]).round(2))
    # Does the offset carry from run to run (a slow state the inputs miss) or is it independent each time?
    o = runs["offset"].to_numpy()
    print("lag-1 correlation of offsets (by date): %.2f" % np.corrcoef(o[:-1], o[1:])[0, 1])
    print(runs.reindex(runs["offset"].abs().sort_values(ascending=False).index).head(15)[
        ["date", "type", "minutes", "pace_mean", "pace_spread", "temperature", "offset", "offset_first10", "offset_after10", "cadence_lock", "hr_jumps", "hr_max"]].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
