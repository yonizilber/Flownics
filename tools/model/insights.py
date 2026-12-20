"""What the runs say, on the development runs only (the hold-out stays shut): answers for the report.

1. Typical error per run, comparable to published numbers (median over runs of each run's mean error).
2. What moves heart rate most: the chosen model (M3) fitted on development; each input moved from its
   10th to its 90th percentile (everything else as it was), mean change in predicted HR. Pace is in the
   list too, for scale. Then: each group of inputs left out of M3, 5-fold by run (does it help at all).
3. Heat: each run's level against the pace-only model (from minute 5) against the feels-like temperature
   — bpm per °C with a bootstrap interval, and by temperature band.
4. The reverse: pace from heart rate. Trees on heart-rate history (15 s–5 min), time, grade and the day;
   once with only the past (as during a run) and once also with the next 2 minutes (after the run, when
   the whole record is there). Error in % of speed and in s/km, next to the forward error in % of HR.

Writes <data>/reports/insights.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

import improve as I
import train as T

PDP_INPUTS = ["gap_ewm60", "apparent_temperature", "elapsed_min", "grade_ewm30", "banister_pred", "imp_7d", "imp_42d", "form_tsb",
              "load_7d", "sleep_h", "hrv_vs_base", "rhr_prev", "hour", "dew_point_2m", "since_pause_s", "form_hr_per_speed"]


def ewms(df, col, taus, future=False):
    out = {}
    for tau in taus:
        a = 1 - np.exp(-5 / tau)
        g = df.groupby("run")[col]
        if future:
            out[f"{col}_fut{tau}"] = g.transform(lambda s: s[::-1].ewm(alpha=a).mean()[::-1])
        else:
            out[f"{col}_ewm{tau}"] = g.transform(lambda s: s.ewm(alpha=a).mean())
    return pd.DataFrame(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    df, order, short, dev_runs, hold_runs = T.load(args.data)
    dev = df[df["run"].isin(dev_runs)].sort_values(["run", "t"]).reset_index(drop=True)
    m3 = T.RUN_INPUTS + T.DAY
    out = {"dev_runs": len(dev_runs)}

    # 1. Per-run error, as published (median over runs).
    p3 = I.oof(dev, m3)
    per_run = pd.Series(np.abs(p3 - dev["hr"].to_numpy())).groupby(dev["run"].to_numpy()).mean()
    live = T.live(dev, p3, 20)
    m2 = (dev["t"] >= 120).to_numpy()
    per_run_live = pd.Series(np.abs(live - dev["hr"].to_numpy())[m2]).groupby(dev["run"].to_numpy()[m2]).mean()
    out["per_run"] = {"median": float(per_run.median()), "q25": float(per_run.quantile(.25)), "q75": float(per_run.quantile(.75)),
                      "median_live": float(per_run_live.median()), "q25_live": float(per_run_live.quantile(.25)), "q75_live": float(per_run_live.quantile(.75)),
                      "hr_mean": float(dev["hr"].mean()), "hr_sd": float(dev["hr"].std())}
    print("1.", {k: round(v, 2) for k, v in out["per_run"].items()})

    # 2a. What moves HR: 10th -> 90th percentile of each input, on the model fitted on development.
    model = T.lgbm(m3).fit(dev[m3], dev["hr"])
    sample = dev.sample(20000, random_state=0)
    pdp = []
    for c in PDP_INPUTS:
        cols = [c] if c != "gap_ewm60" else [x for x in m3 if x.startswith("gap_ewm")]
        lo, hi = dev[c].quantile([0.1, 0.9])
        if pd.isna(lo) or lo == hi:
            continue
        a, b = sample.copy(), sample.copy()
        for x in cols:
            a[x], b[x] = lo, hi
        pdp.append({"input": c, "p10": float(lo), "p90": float(hi), "bpm": float((model.predict(b[m3]) - model.predict(a[m3])).mean())})
    out["pdp"] = sorted(pdp, key=lambda r: -abs(r["bpm"]))
    print("2a.", [(r["input"], round(r["bpm"], 1)) for r in out["pdp"]])

    # 2b. Each group of day inputs left out (5-fold by run): does it help at all?
    base = per_run
    groups = []
    for g, cols in T.GROUPS.items():
        p = I.oof(dev, [c for c in m3 if c not in cols])
        r = I.vs(pd.Series(np.abs(p - dev["hr"].to_numpy())).groupby(dev["run"].to_numpy()).mean(), base)
        groups.append({"group": g, "worse_without": r["diff"], "lo": r["lo"], "hi": r["hi"]})
    p = I.oof(dev, T.RUN_INPUTS)
    r = I.vs(pd.Series(np.abs(p - dev["hr"].to_numpy())).groupby(dev["run"].to_numpy()).mean(), base)
    groups.append({"group": "all day inputs", "worse_without": r["diff"], "lo": r["lo"], "hi": r["hi"]})
    out["groups"] = sorted(groups, key=lambda r: -r["worse_without"])
    print("2b.", [(r["group"], round(r["worse_without"], 2), round(r["lo"], 2), round(r["hi"], 2)) for r in out["groups"]])

    # 3. Heat: the run's level against the pace-only model, by feels-like temperature.
    p2 = I.oof(dev, T.RUN_INPUTS)
    lvl = pd.DataFrame({"run": dev["run"], "res": dev["hr"] - p2, "t": dev["t"], "temp": dev["apparent_temperature"]})
    lvl = lvl[lvl["t"] >= 300].groupby("run").agg(offset=("res", "mean"), temp=("temp", "first")).dropna()
    k = np.polyfit(lvl["temp"], lvl["offset"], 1)[0]
    rng = np.random.default_rng(0)
    boots = [np.polyfit(lvl["temp"].iloc[i], lvl["offset"].iloc[i], 1)[0] for i in (rng.integers(0, len(lvl), len(lvl)) for _ in range(2000))]
    bands = pd.cut(lvl["temp"], [-10, 10, 15, 20, 25, 30, 50], labels=["<10", "10–15", "15–20", "20–25", "25–30", "30+"])
    out["heat"] = {"bpm_per_c": float(k), "lo": float(np.percentile(boots, 2.5)), "hi": float(np.percentile(boots, 97.5)), "runs": len(lvl),
                   "bands": [{"band": str(b), "runs": int(len(g)), "offset": float(g["offset"].mean()), "se": float(g["offset"].std() / np.sqrt(max(len(g), 1)))}
                             for b, g in lvl.groupby(bands, observed=True)]}
    print("3.", {k_: v for k_, v in out["heat"].items() if k_ != "bands"}, [(b["band"], b["runs"], round(b["offset"], 1)) for b in out["heat"]["bands"]])

    # 4. The reverse: pace from heart rate.
    hr_past = ewms(dev, "hr", [15, 30, 60, 120, 300])
    hr_fut = ewms(dev, "hr", [15, 30, 60, 120], future=True)
    d = pd.concat([dev, hr_past, hr_fut], axis=1)
    d = d[d["gap"].between(1.5, 6.5)].reset_index(drop=True)
    ctx = ["elapsed_min", "moving_min", "grade_ewm30", "climb_m", "since_pause_s", "last_pause_s", "paused_before"] + T.DAY
    variants = {"past heart rate only (during a run)": list(hr_past.columns) + ctx,
                "past and next 2 min (after the run)": list(hr_past.columns) + list(hr_fut.columns) + ctx}
    rev = []
    for name, cols in variants.items():
        pred = np.zeros(len(d))
        for a, b in GroupKFold(5).split(d, groups=d["run"]):
            m = lgb.LGBMRegressor(n_estimators=400, learning_rate=0.05, num_leaves=31, min_child_samples=200, subsample=0.8, subsample_freq=1,
                                  colsample_bytree=0.8, verbose=-1, n_jobs=8).fit(d.iloc[a][cols], d.iloc[a]["gap"])
            pred[b] = m.predict(d.iloc[b][cols])
        err_pct = np.abs(pred - d["gap"]) / d["gap"]
        err_s = np.abs(1000 / pred - 1000 / d["gap"])
        # The 30-s average pace, which is what a runner reads, is easier than each 5-s step: score that too.
        g30 = d.groupby("run")["gap"].transform(lambda s: s.rolling(6, min_periods=1, center=True).mean())
        p30 = pd.Series(pred).groupby(d["run"].to_numpy()).transform(lambda s: s.rolling(6, min_periods=1, center=True).mean())
        rev.append({"variant": name, "mae_pct": float(err_pct.mean() * 100), "median_s_km": float(np.median(err_s)), "mae_s_km": float(err_s.mean()),
                    "mae_pct_30s": float((np.abs(p30 - g30) / g30).mean() * 100)})
    fwd_pct = float((np.abs(p3 - dev["hr"].to_numpy()) / dev["hr"].to_numpy()).mean() * 100)
    out["reverse"] = {"variants": rev, "forward_mae_pct": fwd_pct, "pace_sd_pct": float((d["gap"].std() / d["gap"].mean()) * 100),
                      "hr_sd_pct": float(dev["hr"].std() / dev["hr"].mean() * 100)}
    print("4.", rev, "forward %:", round(fwd_pct, 2))

    # 5. Drift: how much HR rises per 10 minutes at the same pace and grade, within a run (run fixed effects),
    #    from minute 10 on and at least 2 min after a stop. Bootstrap over runs.
    w = dev[(dev["t"] >= 600) & (dev["since_pause_s"] >= 120)][["run", "hr", "elapsed_min", "gap_ewm60", "grade_ewm30"]].dropna()
    w = w[w.groupby("run")["hr"].transform("size") >= 60]
    dm = w[["hr", "elapsed_min", "gap_ewm60", "grade_ewm30"]] - w.groupby("run")[["hr", "elapsed_min", "gap_ewm60", "grade_ewm30"]].transform("mean")
    X, y, runs_w = dm[["elapsed_min", "gap_ewm60", "grade_ewm30"]].to_numpy(), dm["hr"].to_numpy(), w["run"].to_numpy()
    beta = lambda ix: np.linalg.lstsq(X[ix], y[ix], rcond=None)[0][0] * 10
    uniq = np.unique(runs_w)
    pos = {r: np.flatnonzero(runs_w == r) for r in uniq}
    bd = [beta(np.concatenate([pos[r] for r in rng.choice(uniq, len(uniq))])) for _ in range(500)]
    out["drift"] = {"bpm_per_10min": float(beta(np.arange(len(y)))), "lo": float(np.percentile(bd, 2.5)), "hi": float(np.percentile(bd, 97.5)), "runs": int(len(uniq))}
    print("5.", out["drift"])
    (args.data / "reports" / "insights.json").write_text(json.dumps(out, indent=1, default=float), encoding="utf-8")


if __name__ == "__main__":
    main()
