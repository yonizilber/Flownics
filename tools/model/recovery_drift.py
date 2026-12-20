"""Heart-rate recovery in stops and heart-rate drift within runs.

1. Stops. The watch writes no records while its timer is stopped, but it keeps reading heart rate, so
   the first record after the restart shows how far heart rate fell. Each stop: HR at the stop, the
   stop's length, HR on restart. Model (one for all stops, fitted on dev runs, scored out of fold by
   run): after a lag (wrist sensor + physiology), heart rate falls exponentially toward a floor:
       drop = (HR_stop - floor) * (1 - exp(-max(length - lag, 0) / tau))
   Against the naive guess "no drop". Bootstrap over runs. Stops are short (median ~11 s), so floor and
   tau trade off and are not reported on their own; the lag and the drop after 30/60 s from HR 150 are.
2. Drift. Within each run, from minute 10 on and at least 2 min after a stop, heart rate after taking
   out pace and grade (their coefficients from the pooled within-run fit on dev runs), against time:
   slope = beats per 10 min. Robustness: the same with the pace coefficient of the reference curve
   (fitness.json; the pooled one is lowered by GPS noise). Relations on dev runs: feels-like
   temperature, run length, and fitness (pace at HR 150 in s/km, the 4-week trend before the run; rho > 0 = slower runner, more drift).

Reads <data>/activities + FIT files, features.parquet, fitness.parquet/json; writes
<data>/dataset/stops.parquet, drift_runs.parquet and <data>/reports/recovery_drift.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import fitdecode
import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
from sklearn.model_selection import GroupKFold

import train as T

BANDS = [-10, 15, 20, 25, 30, 50]
BAND_NAMES = ["<15", "15–20", "20–25", "25–30", "30+"]


def stops(data: Path) -> pd.DataFrame:
    acts = pd.read_csv(data / "dataset" / "activities.csv")
    rows = []
    for _, r in acts[acts["type"] == "RUN"].iterrows():
        ev, rec = [], []
        with fitdecode.FitReader(str(data / r["file"])) as fr:
            for m in fr:
                if not isinstance(m, fitdecode.FitDataMessage):
                    continue
                if m.name == "event" and m.get_value("event", fallback=None) == "timer":
                    ev.append((m.get_value("timestamp"), str(m.get_value("event_type"))))
                elif m.name == "record" and m.get_value("heart_rate", fallback=None):
                    rec.append((m.get_value("timestamp"), m.get_value("heart_rate")))
        if len(rec) < 100:
            continue
        R = pd.DataFrame(rec, columns=["ts", "hr"]).set_index("ts")
        t0 = R.index[0]
        for (ts, e), (ts2, e2) in zip(ev, ev[1:]):
            if not e.startswith("stop") or e2 != "start":
                continue
            pre = R[(R.index > ts - pd.Timedelta(seconds=30)) & (R.index <= ts)]
            post = R[(R.index >= ts2) & (R.index < ts2 + pd.Timedelta(seconds=4))]
            if len(pre) < 3 or len(post) == 0:
                continue
            rows.append({"run": r["externalId"], "min_in": (ts - t0).total_seconds() / 60, "stop_s": (ts2 - ts).total_seconds(),
                         "hr_stop": float(pre["hr"].iloc[-1]), "hr_restart": float(post["hr"].iloc[0])})
    s = pd.DataFrame(rows)
    s["drop"] = s["hr_stop"] - s["hr_restart"]
    return s


def recovery(x, floor, tau, lag):
    hr, length = x
    return (hr - floor) * (1 - np.exp(-np.clip(length - lag, 0, None) / tau))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    df, order, short, dev_runs, hold_runs = T.load(args.data)
    dev_set = set(dev_runs)
    out = {}
    rng = np.random.default_rng(0)

    # 1. Stops.
    s = stops(args.data)
    s.to_parquet(args.data / "dataset" / "stops.parquet")
    s = s[(s["stop_s"] <= 300) & (s["min_in"] >= 5) & s["run"].isin(dev_set)].reset_index(drop=True)
    x, y = (s["hr_stop"].to_numpy(), s["stop_s"].to_numpy()), s["drop"].to_numpy()
    kw = dict(p0=[90, 60, 8], bounds=([40, 5, 0], [140, 600, 30]))
    p, _ = curve_fit(recovery, x, y, **kw)
    pred = np.zeros(len(s))
    for a, b in GroupKFold(5).split(s, groups=s["run"]):
        q, _ = curve_fit(recovery, (x[0][a], x[1][a]), y[a], **kw)
        pred[b] = recovery((x[0][b], x[1][b]), *q)
    runs_s = s["run"].unique()
    boot = []
    for _ in range(300):
        ix = np.concatenate([np.flatnonzero(s["run"].to_numpy() == r) for r in rng.choice(runs_s, len(runs_s))])
        try:
            boot.append(curve_fit(recovery, (x[0][ix], x[1][ix]), y[ix], **kw)[0])
        except RuntimeError:
            pass
    boot = np.array(boot)
    # With stops this short only the early fall is pinned down (floor and tau trade off), so report that.
    d60 = [recovery((150, 60), *q) for q in boot]
    d30 = [recovery((150, 30), *q) for q in boot]
    by_len = []
    for lo, hi in [(0, 15), (15, 30), (30, 60), (60, 300)]:
        m = (s["stop_s"] > lo) & (s["stop_s"] <= hi)
        by_len.append({"band": f"{lo}–{hi}", "stops": int(m.sum()), "median_drop": float(np.median(y[m])),
                       "q25": float(np.percentile(y[m], 25)), "q75": float(np.percentile(y[m], 75)),
                       "mae_model": float(np.abs(y[m] - pred[m]).mean()), "mae_no_drop": float(np.abs(y[m]).mean())})
    curve_l = np.arange(0, 181, 5)
    out["stops"] = {"stops": int(len(s)), "runs": int(len(runs_s)), "median_len_s": float(s["stop_s"].median()),
                    "long_stops_30s": int((s["stop_s"] >= 30).sum()),
                    "floor": float(p[0]), "tau_s": float(p[1]), "lag_s": float(p[2]),
                    "ci": {k: [float(np.percentile(boot[:, i], 2.5)), float(np.percentile(boot[:, i], 97.5))] for i, k in enumerate(["floor", "tau_s", "lag_s"])},
                    "drop_60s_from_150": float(recovery((150, 60), *p)), "drop_60s_ci": [float(np.percentile(d60, 2.5)), float(np.percentile(d60, 97.5))],
                    "drop_30s_from_150": float(recovery((150, 30), *p)), "drop_30s_ci": [float(np.percentile(d30, 2.5)), float(np.percentile(d30, 97.5))], "by_len": by_len,
                    "points": s[["stop_s", "drop", "hr_stop"]].round(1).to_dict("records"),
                    "curve": [{"s": float(l), "from150": float(recovery((150, l), *p)), "from170": float(recovery((170, l), *p))} for l in curve_l]}
    print("1.", {k: v for k, v in out["stops"].items() if k not in ("points", "curve")})

    # 2. Drift.
    cols = ["hr", "elapsed_min", "gap_ewm60", "grade_ewm30"]
    w = df[(df["t"] >= 600) & (df["since_pause_s"] >= 120)][["run", "date"] + cols[1:] + ["hr", "apparent_temperature"]].dropna()
    dv = w[w["run"].isin(dev_set)]
    dm = dv[cols] - dv.groupby("run")[cols].transform("mean")
    b_t, b_gap, b_grade = np.linalg.lstsq(dm[cols[1:]].to_numpy(), dm["hr"].to_numpy(), rcond=None)[0]
    fit_js = json.loads((args.data / "reports" / "fitness.json").read_text())

    def per_run(b_pace):
        rows = []
        for r, g in w.assign(adj=w["hr"] - b_pace * w["gap_ewm60"] - b_grade * w["grade_ewm30"]).groupby("run"):
            span = g["elapsed_min"].max() - g["elapsed_min"].min()
            if span < 20 or len(g) < 200:
                continue
            rows.append({"run": r, "date": str(g["date"].iloc[0]), "drift": float(np.polyfit(g["elapsed_min"], g["adj"], 1)[0] * 10),
                         "minutes": float(g["elapsed_min"].max()), "temp": float(g["apparent_temperature"].mean()), "dev": r in dev_set})
        return pd.DataFrame(rows)

    P = per_run(b_gap)
    P_alt = per_run(fit_js["slope_bpm_per_ms"])
    fit = pd.read_parquet(args.data / "dataset" / "fitness.parquet")[["run", "trend_adj"]]
    P = P.merge(fit, on="run", how="left")
    P.to_parquet(args.data / "dataset" / "drift_runs.parquet")
    d = P[P["dev"]].dropna(subset=["temp"])
    k_temp = np.polyfit(d["temp"], d["drift"], 1)
    bt = [np.polyfit(d["temp"].iloc[i], d["drift"].iloc[i], 1)[0] for i in (rng.integers(0, len(d), len(d)) for _ in range(2000))]
    bands = pd.cut(d["temp"], BANDS, labels=BAND_NAMES)
    alt = P_alt[P_alt["dev"]]
    alt_b = alt.groupby(pd.cut(alt["temp"], BANDS, labels=BAND_NAMES), observed=True)["drift"].median()
    # Fitness: the drift left after heat, against pace at HR 150 (s/km, lower = fitter).
    f = d.dropna(subset=["trend_adj"]).copy()
    f["resid"] = f["drift"] - np.polyval(k_temp, f["temp"])
    f["pace150"] = f["trend_adj"]  # s/km, already
    rho = f[["resid", "pace150"]].corr(method="spearman").iloc[0, 1]
    br = []
    for _ in range(2000):
        i = rng.integers(0, len(f), len(f))
        br.append(f.iloc[i][["resid", "pace150"]].corr(method="spearman").iloc[0, 1])
    lengths = d.groupby(pd.cut(d["minutes"], [0, 40, 60, 300], labels=["עד 40 דק'", "40–60 דק'", "מעל 60 דק'"]), observed=True)["drift"].agg(["size", "median"])
    out["drift"] = {"pooled_bpm_per_10min": float(b_t * 10), "runs": int(len(P)), "dev_runs": int(len(d)),
                    "median": float(d["drift"].median()), "q25": float(d["drift"].quantile(.25)), "q75": float(d["drift"].quantile(.75)),
                    "per_c": float(k_temp[0]), "per_c_ci": [float(np.percentile(bt, 2.5)), float(np.percentile(bt, 97.5))],
                    "bands": [{"band": str(b), "runs": int(len(g)), "median": float(g["drift"].median()), "mean": float(g["drift"].mean()),
                               "se": float(g["drift"].std() / np.sqrt(len(g))), "median_alt": float(alt_b.get(b, np.nan))}
                              for b, g in d.groupby(bands, observed=True)],
                    "by_length": [{"band": str(i), "runs": int(r["size"]), "median": float(r["median"])} for i, r in lengths.iterrows()],
                    "fitness_rho": float(rho), "fitness_rho_ci": [float(np.percentile(br, 2.5)), float(np.percentile(br, 97.5))], "fitness_runs": int(len(f)),
                    "per_run": P[["date", "drift", "temp", "minutes"]].round(2).to_dict("records")}
    print("2.", {k: v for k, v in out["drift"].items() if k != "per_run"})
    (args.data / "reports" / "recovery_drift.json").write_text(json.dumps(out, indent=1, ensure_ascii=False, default=float), encoding="utf-8")


if __name__ == "__main__":
    main()
