"""Pace at a fixed heart rate, run by run: a fitness measure from everyday (not maximal) runs.

The pace-only heart-rate model (M2: pace history, grade, time, climb, pauses; trees, HR only allowed
to rise with pace) is fitted on all runs. Each run's level against it (mean of measured minus
predicted, from minute 5) moves the curve up or down; the speed at which the moved curve reaches the
reference heart rate, under standard conditions (flat, steady, minute 20, no pauses), is that run's
"pace at HR <ref>". So it uses every run, whatever its pace: the curve comes from all runs.

The trees' curve is a staircase, nearly flat in places (also right around the reference), and
inverting a flat stretch is unstable. So a straight line is inverted instead: through the curve's
point at the reference heart rate, with the slope of a line fitted over the paces run most
(5th–95th percentile). Its slope sets the scale (seconds per km per bpm of
offset), not the order of runs or the trend's direction. A within-run estimate of the slope (steady
stretches only) comes out lower; with little pace range inside one steady run, GPS noise flattens it.

Checks: (1) split-half: the same number from the first and the second half of each run (how
repeatable one run's value is); (2) heat: how it moves with the feels-like temperature, against its
own 28-day trend — and the series again as at 20 °C feels-like; (3) against Garmin's own estimates from the account export (10-km race prediction
and VO2max), by month — a different method on the same watch, not ground truth.

Writes <data>/dataset/fitness.parquet and <data>/reports/fitness.json.
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

import train as T

REF_HR = 150
GRID = np.arange(1.8, 5.6, 0.005)  # m/s


def reference_curve(model, df):
    """Predicted HR at a steady speed s, flat, 20 minutes in, no pauses — for every s on the grid."""
    n = len(GRID)
    x = pd.DataFrame({c: np.repeat(GRID[:, None], 1, axis=1).ravel() for c in [c for c in T.RUN_INPUTS if c.startswith("gap_ewm")]})
    x["grade_ewm30"] = 0.0
    x["elapsed_min"] = 20.0
    x["moving_min"] = 20.0
    x["climb_m"] = 0.0
    x["work_sofar"] = GRID ** 2 * 1200 / 1000
    x["altitude"] = float(df["altitude"].median())
    x["paused_before"] = 0
    x["last_pause_s"] = 0.0
    x["since_pause_s"] = 1200.0
    curve = model.predict(x[T.RUN_INPUTS])
    return np.maximum.accumulate(curve)  # monotone by construction; this only removes float ties


def line_through(curve, df, ref=REF_HR):
    """A straight line through the point where the curve reaches ref (the middle of any flat stretch
    there), with the slope of a line fitted to the curve over the paces run most (5th–95th percentile)."""
    lo, hi = df["gap"].quantile([0.05, 0.95])
    m = (GRID >= lo) & (GRID <= hi)
    b = np.polyfit(GRID[m], curve[m], 1)[0]
    near = np.abs(curve - ref) <= 0.5
    s_ref = GRID[near].mean() if near.any() else GRID[np.argmin(np.abs(curve - ref))]
    return ref - b * s_ref, b, float(lo), float(hi)


def speed_at(line, offset, ref=REF_HR):
    """The speed where the line, moved by the run's offset, reaches ref."""
    a, b = line[0], line[1]
    return (ref - offset - a) / b


def garmin(data: Path):
    m = data / "garmin-export" / "extracted" / "DI_CONNECT" / "DI-Connect-Metrics"
    pred = pd.DataFrame([x for f in sorted(glob.glob(str(m / "RunRacePredictions_*.json"))) for x in json.loads(Path(f).read_text())])
    vo2 = pd.DataFrame([x for f in sorted(glob.glob(str(m / "MetricsMaxMetData_*.json"))) for x in json.loads(Path(f).read_text())])
    pred["date"] = pd.to_datetime(pred["calendarDate"])
    vo2 = vo2[vo2.get("sport", "RUNNING") == "RUNNING"].copy() if "sport" in vo2 else vo2
    vo2["date"] = pd.to_datetime(vo2["calendarDate"])
    return pred.drop_duplicates("date", keep="last"), vo2.drop_duplicates("date", keep="last")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    df, order, short, dev_runs, hold_runs = T.load(args.data)
    model = T.lgbm(T.RUN_INPUTS).fit(df[T.RUN_INPUTS], df["hr"])
    curve = reference_curve(model, df)
    line = line_through(curve, df)
    df["res"] = df["hr"] - model.predict(df[T.RUN_INPUTS])
    late = df[df["t"] >= 300]

    rows = []
    for run, g in late.groupby("run"):
        if len(g) < 120:  # at least 10 minutes after the first five
            continue
        half = len(g) // 2
        off, off1, off2 = g["res"].mean(), g["res"].iloc[:half].mean(), g["res"].iloc[half:].mean()
        rows.append({"run": run, "start": g["start"].iloc[0], "date": pd.Timestamp(g["date"].iloc[0]), "minutes": len(g) / 12 + 5,
                     "offset": off, "speed": speed_at(line, off), "speed_h1": speed_at(line, off1), "speed_h2": speed_at(line, off2),
                     "hr_mean": g["hr"].mean(), "gap_mean": g["gap"].mean(), "temp": g["apparent_temperature"].iloc[0]})
    f = pd.DataFrame(rows).sort_values("start").reset_index(drop=True)
    f["pace_s_km"] = 1000 / f["speed"]
    out = {"ref_hr": REF_HR, "runs": int(f["speed"].notna().sum()), "runs_left_out_short": int(late["run"].nunique() - len(f)),
           "outside_curve": int(f["speed"].isna().sum()), "slope_bpm_per_ms": float(line[1]), "line_range_ms": [line[2], line[3]]}

    # 1. Split-half repeatability.
    ok = f.dropna(subset=["speed_h1", "speed_h2"])
    out["split_half_r"] = float(np.corrcoef(ok["speed_h1"], ok["speed_h2"])[0, 1])
    out["split_half_sd_s_km"] = float((1000 / ok["speed_h1"] - 1000 / ok["speed_h2"]).std() / np.sqrt(2))

    # Trend: median of the runs in the 28 days up to each run (only earlier runs and itself).
    s = f.set_index("date")["speed"]
    f["trend"] = s.rolling("28D").median().to_numpy()
    f["trend_n"] = s.rolling("28D").count().to_numpy()

    # 2. Heat: the run against its own trend, by feels-like temperature (outdoor runs).
    h = f.dropna(subset=["temp", "speed"])
    dev = (1000 / h["speed"]) - (1000 / h["trend"])  # s/km slower (+) than the trend
    k = np.polyfit(h["temp"], dev, 1)[0]
    rng = np.random.default_rng(0)
    boots = [np.polyfit(h["temp"].iloc[i], dev.iloc[i], 1)[0] for i in (rng.integers(0, len(h), len(h)) for _ in range(2000))]
    out["heat_s_km_per_c"] = float(k)
    out["heat_ci"] = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]
    # The same, as at 20 °C feels-like (runs without weather — indoors — left as they are).
    f["pace_adj"] = 1000 / f["speed"] - k * (f["temp"].fillna(20) - 20)
    f["trend_adj"] = f.set_index("date")["pace_adj"].rolling("28D").median().to_numpy()

    # 3. Against Garmin, by month (months with at least 3 runs).
    pred, vo2 = garmin(args.data)
    f["month"] = f["date"].dt.to_period("M")
    mon = f.groupby("month").agg(speed=("speed", "median"), n=("speed", "count"))
    mon = mon[mon["n"] >= 3]
    pred["month"] = pred["date"].dt.to_period("M")
    mon["garmin_10k_speed"] = pred.groupby("month").apply(lambda x: (10000 / x["raceTime10K"]).median())
    vo2["month"] = vo2["date"].dt.to_period("M")
    mon["vo2max"] = vo2.groupby("month")["vo2MaxValue"].median()
    cmp = {}
    for c in ["garmin_10k_speed", "vo2max"]:
        x = mon.dropna(subset=[c])
        if len(x) >= 6:
            rho = spearmanr(x["speed"], x[c]).statistic
            b = [spearmanr(x["speed"].iloc[i], x[c].iloc[i]).statistic for i in (rng.integers(0, len(x), len(x)) for _ in range(2000))]
            cmp[c] = {"months": len(x), "rho": float(rho), "lo": float(np.nanpercentile(b, 2.5)), "hi": float(np.nanpercentile(b, 97.5))}
    out["vs_garmin"] = cmp
    out["monthly"] = [{"month": str(m), "pace_s_km": float(1000 / r.speed), "runs": int(r.n),
                       "garmin_10k_pace_s_km": None if pd.isna(r.garmin_10k_speed) else float(1000 / r.garmin_10k_speed),
                       "vo2max": None if pd.isna(r.vo2max) else float(r.vo2max)} for m, r in mon.iterrows()]
    out["per_run"] = [{"date": str(r.date.date()), "pace_s_km": None if pd.isna(r.speed) else float(1000 / r.speed),
                       "trend_s_km": None if pd.isna(r.trend) else float(1000 / r.trend), "hr_mean": float(r.hr_mean),
                       "adj_s_km": None if pd.isna(r.pace_adj) else float(r.pace_adj), "trend_adj_s_km": None if pd.isna(r.trend_adj) else float(r.trend_adj), "trend_n": int(r.trend_n),
                       "pace_run_s_km": float(1000 / r.gap_mean), "minutes": float(r.minutes), "temp": None if pd.isna(r.temp) else float(r.temp)}
                      for r in f.itertuples()]
    out["garmin_pred"] = [{"date": str(r.date.date()), "t5k": int(r.raceTime5K), "t10k": int(r.raceTime10K), "half": int(r.raceTimeHalf)} for r in pred.itertuples()]
    out["curve"] = {"speed": GRID[::20].round(3).tolist(), "hr": curve[::20].round(1).tolist(), "line": [float(line[0]), float(line[1])]}
    f.drop(columns=["month"]).to_parquet(args.data / "dataset" / "fitness.parquet")
    (args.data / "reports" / "fitness.json").write_text(json.dumps(out, default=float, indent=1), encoding="utf-8")
    pace = lambda v: f"{int(v // 60)}:{int(round(v % 60)):02d}"
    print(f"{out['runs']} runs ({out['runs_left_out_short']} too short); line slope {line[1]:.1f} bpm per m/s over {line[2]:.2f}-{line[3]:.2f} m/s")
    print(f"split-half r {out['split_half_r']:.2f}; one run's value ±{out['split_half_sd_s_km']:.0f} s/km")
    print(f"heat: {k:+.1f} s/km per °C feels-like [{out['heat_ci'][0]:+.1f}, {out['heat_ci'][1]:+.1f}]")
    print("vs Garmin by month:", {c: {kk: round(v, 2) for kk, v in d.items()} for c, d in cmp.items()})
    print("pace at HR %d, first and last 3 months:" % REF_HR, [(m["month"], pace(m["pace_s_km"])) for m in out["monthly"][:3]], [(m["month"], pace(m["pace_s_km"])) for m in out["monthly"][-3:]])


if __name__ == "__main__":
    main()
