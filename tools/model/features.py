"""From the app-made dataset to the model's table: one row per 5-s step of every run, with what was known.

Reads <data>/dataset/ (made by the app's own code: DatasetExport), adds weather, writes
<data>/dataset/features.parquet. Every input is something known before that moment of the run:

  in the run (causal):  pace history as grade-adjusted speed averaged over the last 15 s…5 min
                        (heart rate follows effort with a lag of about a minute), grade, altitude,
                        time and distance since the start, climb so far, effort so far
  the day before:       last night's sleep (length, stages, score, respiration, stress), HRV last
                        night and against its own baseline, resting HR the day before, stress and
                        steps the day before, Body Battery at wake (Garmin gives it since Aug 2026)
  training load:        Edwards TRIMP (the app's zones) in the last 24 h / 48 h / 7 d / 28 d, all
                        kinds of activity, the 7-d against the 28-d, hours since the last activity
  fitness-fatigue:      Banister's impulses: every activity's TRIMP decaying with time, summed at the
                        start, for time constants 1, 3, 7, 14, 28, 42 days (fitness ≈ the slow ones,
                        fatigue ≈ the fast ones; "form" = 42-d minus 7-d, as in CTL/ATL/TSB)
  the previous activity: minutes since it ended, its TRIMP, whether it was a run, and the warmth
                        left from activity in the last hours (TRIMP decaying with a 30-min constant)
  recent form:          heart rate per unit of grade-adjusted speed in the runs of the 21 days before
                        (from the 5th minute on; the inverse of the "efficiency factor"), and how many
  the conditions:       time of day; temperature, dew point, humidity, feels-like, wind, rain, sun
                        at the hour of the run (Open-Meteo, ERA5 archive; the start rounded to 0.1°,
                        about 10 km — only that and the date leave this computer)

Not used, because only known after (leaky): the run's own heart rate, its averages, Garmin's
training effect and anything Garmin computes from the finished run; the day's own resting HR (it
counts the hours after the run). The target is the heart rate of each step.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path

import fitdecode
import numpy as np
import pandas as pd

TZ = "Asia/Jerusalem"
EWM_TAUS = [15, 30, 60, 120, 300]
HOURLY = ["temperature_2m", "dew_point_2m", "relative_humidity_2m", "apparent_temperature", "wind_speed_10m", "precipitation", "shortwave_radiation"]


def start_position(path: Path) -> tuple[float, float] | None:
    with fitdecode.FitReader(str(path)) as fr:
        for m in fr:
            if isinstance(m, fitdecode.FitDataMessage) and m.name == "record":
                lat, lon = m.get_value("position_lat", fallback=None), m.get_value("position_long", fallback=None)
                if lat is not None and lon is not None:
                    return lat * 180 / 2**31, lon * 180 / 2**31
    return None


def weather(cache: Path, lat: float, lon: float, day: str) -> dict | None:
    """One day of hourly weather at a point rounded to 0.1°, cached; ERA5 lags ~5 days, then the forecast API's past days."""
    lat, lon = round(lat, 1), round(lon, 1)
    f = cache / f"{lat}_{lon}_{day}.json"
    if f.exists():
        return json.loads(f.read_text())
    for base in ["https://archive-api.open-meteo.com/v1/archive", "https://api.open-meteo.com/v1/forecast"]:
        url = f"{base}?latitude={lat}&longitude={lon}&start_date={day}&end_date={day}&hourly={','.join(HOURLY)}&timezone=UTC"
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                d = json.loads(r.read())
        except Exception:
            continue
        if d.get("hourly") and any(v is not None for v in d["hourly"]["temperature_2m"]):
            f.write_text(json.dumps(d))
            time.sleep(0.3)
            return d
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    ds = args.data / "dataset"
    acts = pd.read_csv(ds / "activities.csv")
    bins = pd.read_csv(ds / "run_bins.csv")
    well = pd.DataFrame([json.loads(l) for l in (ds / "wellness.jsonl").read_text().splitlines()])
    well["date"] = pd.to_datetime(well["date"]).dt.date
    well = well.set_index("date")
    cache = args.data / "weather"
    cache.mkdir(exist_ok=True)

    acts["start"] = pd.to_datetime(acts["startMillis"], unit="ms", utc=True)
    acts["end"] = acts["start"] + pd.to_timedelta(acts["durationS"], unit="s")
    runs = acts[acts["type"] == "RUN"].copy()
    # Each run's heart rate per m/s of grade-adjusted speed (5th minute on): its own, used only by later runs.
    steady = bins[(bins["t"] >= 300) & bins["hr"].notna() & (bins["gap"] > 1.5)]
    per_run_ef = steady.groupby("externalId").apply(lambda g: g["hr"].mean() / g["gap"].mean() if len(g) >= 60 else np.nan)
    runs["hr_per_speed"] = runs["externalId"].map(per_run_ef)
    rows = []
    problems = []
    for _, r in runs.iterrows():
        b = bins[bins["externalId"] == r["externalId"]].sort_values("t").copy()
        if b["hr"].notna().sum() < 60:
            problems.append(f"{r['file']}: too little heart rate")
            continue
        start = r["start"]
        local = start.tz_convert(TZ)
        day = local.date()

        # In the run, causal: averages of what came before each step (gaps = pauses, carried over).
        dt = b["t"].diff().fillna(5).clip(lower=5)
        g = b["gap"].fillna(0).to_numpy()
        for tau in EWM_TAUS:
            out = np.zeros(len(g))
            acc = g[0]
            for i, (x, d) in enumerate(zip(g, dt.to_numpy())):
                # A pause is rest: the effort decays toward 0 over its length, then the new step counts.
                if d > 5:
                    acc *= np.exp(-(d - 5) / tau)
                a = 1 - np.exp(-5 / tau)
                acc = acc + a * (x - acc)
                out[i] = acc
            b[f"gap_ewm{tau}"] = out
        b["paused_before"] = (dt > 5).astype(int)
        # How long the last pause was, and how long ago it ended (heart rate falls in a pause and climbs back after).
        pause_len = dt.where(dt > 5, 0) - 5 * (dt > 5)
        last_end = b["t"].where(dt > 5).ffill()
        b["last_pause_s"] = pause_len.where(dt > 5).ffill().fillna(0)
        b["since_pause_s"] = (b["t"] - last_end).fillna(b["t"]).clip(upper=1800)
        b["elapsed_min"] = b["t"] / 60
        b["moving_min"] = (dt.where(dt <= 5, 5)).cumsum() / 60
        b["dist_km"] = (b["speed"].fillna(0) * dt.where(dt <= 5, 5)).cumsum() / 1000
        climb = b["altitude"].diff().clip(lower=0).fillna(0)
        b["climb_m"] = climb.cumsum()
        b["work_sofar"] = (b["gap"].fillna(0) ** 2 * dt.where(dt <= 5, 5)).cumsum() / 1000
        b["grade_ewm30"] = b["gradePercent"].fillna(0).ewm(halflife=30 / 5 * np.log(2)).mean()

        # The day before / last night (the app's own day records).
        def w(d, col):
            return well[col].get(d) if col in well.columns and d in well.index else None
        prev = day - pd.Timedelta(days=1)
        ctx = {
            "sleep_h": (w(day, "sleepSeconds") or np.nan) / 3600,
            "deep_h": (w(day, "deepSeconds") or np.nan) / 3600,
            "rem_h": (w(day, "remSeconds") or np.nan) / 3600,
            "sleep_score": w(day, "sleepScore"),
            "sleep_resp": w(day, "sleepAvgRespiration"),
            "sleep_stress": w(day, "sleepAvgStress"),
            "hrv": w(day, "hrvLastNight"),
            "hrv_weekly": w(day, "hrvWeeklyAvg"),
            "hrv_vs_base": (w(day, "hrvLastNight") or np.nan) - np.nanmean([w(day, "hrvBaselineLow") or np.nan, w(day, "hrvBaselineHigh") or np.nan]),
            "rhr_prev": w(prev, "restingHr"),
            "stress_prev": w(prev, "stressAvg"),
            "steps_prev": w(prev, "steps"),
            "bb_wake": w(day, "bodyBatteryAtWake"),
            "vo2max_known": well.loc[:day, "vo2Max"].dropna().iloc[-1] if "vo2Max" in well and well.loc[:day, "vo2Max"].notna().any() else np.nan,
            "hour": local.hour + local.minute / 60,
        }
        # Training load before the start (all kinds; the run itself excluded).
        before = acts[(acts["start"] < start) & acts["trimp"].notna()]
        ago_h = (start - before["start"]).dt.total_seconds() / 3600
        for name, h in [("load_24h", 24), ("load_48h", 48), ("load_7d", 168), ("load_28d", 672)]:
            ctx[name] = before.loc[ago_h <= h, "trimp"].sum()
        ctx["acwr"] = ctx["load_7d"] / (ctx["load_28d"] / 4) if ctx["load_28d"] > 0 else np.nan
        ctx["hours_since_last"] = ago_h.min() if len(ago_h) else np.nan
        ctx["history_days"] = (start - acts["start"].min()).days
        # Banister impulses: each activity's load, decaying exponentially since it was done.
        ago_d = ago_h / 24
        for tau in [1, 3, 7, 14, 28, 42]:
            ctx[f"imp_{tau}d"] = float((before["trimp"] * np.exp(-ago_d / tau)).sum())
        ctx["form_tsb"] = ctx["imp_42d"] - ctx["imp_7d"]
        # The activity just before: how long since it ended, how hard, a run or not, and warmth left.
        ended = acts[(acts["end"] <= start + pd.Timedelta(minutes=1)) & (acts["start"] < start)]
        if len(ended):
            p = ended.sort_values("end").iloc[-1]
            ctx["since_prev_end_min"] = min(720.0, (start - p["end"]).total_seconds() / 60)
            ctx["prev_trimp"] = p["trimp"]
            ctx["prev_was_run"] = int(p["type"] == "RUN")
            gap_min = (start - ended["end"]).dt.total_seconds() / 60
            ctx["warmth"] = float((ended["trimp"].fillna(0) * np.exp(-gap_min.clip(lower=0) / 30)).sum())
        recent = runs[(runs["start"] < start) & (runs["start"] >= start - pd.Timedelta(days=21))]["hr_per_speed"].dropna()
        ctx["form_hr_per_speed"] = recent.median() if len(recent) else np.nan
        ctx["form_runs"] = len(recent)

        # Weather at the start, at the hour.
        pos = start_position(args.data / r["file"]) if "!" not in r["file"] else None
        if pos:
            wx = weather(cache, *pos, str(start.date()))
            if wx:
                i = min(start.hour, len(wx["hourly"]["time"]) - 1)
                for k in HOURLY:
                    ctx[k] = wx["hourly"][k][i]
            else:
                problems.append(f"{r['file']}: no weather")
        else:
            problems.append(f"{r['file']}: no position (indoor?)")

        for k, v in ctx.items():
            b[k] = np.nan if v is None else v
        b["run"] = r["externalId"]
        b["date"] = pd.Timestamp(day)
        b["start"] = start
        rows.append(b)

    feat = pd.concat(rows, ignore_index=True)
    feat.to_parquet(ds / "features.parquet")
    # One row per run with its own efficiency (for the fitness-fatigue fit: the target, never an input to its own run).
    runs[["externalId", "start", "hr_per_speed"]].to_parquet(ds / "run_efficiency.parquet")
    (ds / "features_problems.txt").write_text("\n".join(problems))
    print(f"runs {feat['run'].nunique()}, steps {len(feat)}, columns {feat.shape[1]}; problems {len(problems)}")
    print(feat.groupby("run").first()[[c for c in feat.columns if c in ("sleep_h", "hrv", "load_7d", "temperature_2m", "bb_wake")]].describe().round(1).to_string())


if __name__ == "__main__":
    main()
