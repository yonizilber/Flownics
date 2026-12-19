"""Banister's fitness-fatigue model, fitted to the user's own runs.

Each activity's training load (TRIMP, all kinds) is an impulse that builds "fitness" and "fatigue";
both decay exponentially, fatigue faster. Performance on a day = a baseline, better with fitness,
worse with fatigue:

    perf(t) = p0 + k1·F(t) + k2·G(t),   F(t) = Σ w_i e^(−(t−t_i)/τ1),   G(t) = Σ w_i e^(−(t−t_i)/τ2)

(Banister 1975; Morton et al. 1990). Performance, two ways (lower = fitter in both):
  hr_per_speed  the run's heart rate per m/s of grade-adjusted speed from the 5th minute on (the
                inverse of the efficiency factor) — simple, but higher on slow runs by its nature
  pace_resid    how far the run's heart rate was above what pace alone predicts (the pace-only
                trees of train.py, out of fold by run) — pace taken out
τ1 and τ2 are chosen on a grid, p0, k1, k2 by least squares; the signs are left free, and what they
come out as is reported, not assumed.

Tested walk-forward: each run predicted only from runs before it (parameters refitted every time),
from run 40 on; compared with the past average, the last run, and the median of the last 21 days.
Writes <data>/dataset/banister.parquet: per run the walk-forward prediction (an input for the heart-rate
model, known before the run), F and G, and the parameters used.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

TAU1 = [14, 21, 28, 35, 42, 56, 70]
TAU2 = [2, 3, 5, 7, 10, 14]
START_AT = 40


def impulses(acts: pd.DataFrame, at: pd.Series, tau: float) -> np.ndarray:
    """Σ load·e^(−Δt/τ) over activities started before each time in [at] (days)."""
    # Days since the epoch, the same way for both (parquet may keep a coarser time unit than ns).
    days = lambda s: (pd.to_datetime(s, utc=True) - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds().to_numpy() / 86400
    t_act = days(acts["start"])
    w = acts["trimp"].to_numpy()
    out = np.zeros(len(at))
    for k, t in enumerate(days(at)):
        d = t - t_act
        m = d > 0
        out[k] = (w[m] * np.exp(-d[m] / tau)).sum()
    return out


def fit(y, F, G):
    """Best (τ1, τ2) on the grid, and p0, k1, k2; returns (sse, τ1, τ2, coef)."""
    best = None
    for i, t1 in enumerate(TAU1):
        for j, t2 in enumerate(TAU2):
            if t2 >= t1:
                continue
            X = np.column_stack([np.ones(len(y)), F[t1], G[t2]])
            coef, *_ = np.linalg.lstsq(X, y, rcond=None)
            sse = float(((X @ coef - y) ** 2).sum())
            if best is None or sse < best[0]:
                best = (sse, t1, t2, coef)
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    ap.add_argument("--target", choices=["hr_per_speed", "pace_resid"], default="pace_resid")
    args = ap.parse_args()
    ds = args.data / "dataset"
    acts = pd.read_csv(ds / "activities.csv")
    acts["start"] = pd.to_datetime(acts["startMillis"], unit="ms", utc=True)
    acts = acts[acts["trimp"].notna()].sort_values("start")
    runs = pd.read_parquet(ds / "run_efficiency.parquet")
    # The pace-free measure: each run's mean (measured − pace-only prediction), out of fold by run.
    from sklearn.model_selection import GroupKFold
    from train import RUN_INPUTS, lgbm
    f = pd.read_parquet(ds / "features.parquet")
    f = f[f["hr"].notna() & f["gap"].notna() & (f["t"] >= 60)].reset_index(drop=True)
    pred = np.zeros(len(f))
    for a, b in GroupKFold(5).split(f, groups=f["run"]):
        pred[b] = lgbm(RUN_INPUTS).fit(f.iloc[a][RUN_INPUTS], f.iloc[a]["hr"]).predict(f.iloc[b][RUN_INPUTS])
    runs["pace_resid"] = runs["externalId"].map(pd.Series(f["hr"].to_numpy() - pred).groupby(f["run"]).mean())
    target = args.target
    runs = runs.dropna(subset=[target]).sort_values("start").reset_index(drop=True)
    runs["hr_per_speed"] = runs[target]

    taus = sorted(set(TAU1 + TAU2))
    imp = {t: impulses(acts, runs["start"], t) for t in taus}
    y = runs["hr_per_speed"].to_numpy()

    rows = []
    for k in range(len(runs)):
        row = {"run": runs.loc[k, "externalId"], "start": runs.loc[k, "start"], "actual": y[k],
               "past_mean": y[:k].mean() if k else np.nan, "last": y[k - 1] if k else np.nan}
        recent = runs.loc[:k - 1]
        recent = recent[recent["start"] >= runs.loc[k, "start"] - pd.Timedelta(days=21)]["hr_per_speed"]
        row["median_21d"] = recent.median() if len(recent) else np.nan
        if k >= START_AT:
            sse, t1, t2, coef = fit(y[:k], {t: imp[t][:k] for t in TAU1}, {t: imp[t][:k] for t in TAU2})
            row.update({"banister": coef[0] + coef[1] * imp[t1][k] + coef[2] * imp[t2][k], "tau1": t1, "tau2": t2,
                        "p0": coef[0], "k1": coef[1], "k2": coef[2], "F": imp[t1][k], "G": imp[t2][k]})
        rows.append(row)
    res = pd.DataFrame(rows)
    res.to_parquet(ds / f"banister_{target}.parquet")

    # The fit on everything, to describe (not to test).
    sse, t1, t2, coef = fit(y, {t: imp[t] for t in TAU1}, {t: imp[t] for t in TAU2})
    full = {"tau1": t1, "tau2": t2, "p0": coef[0], "k1": coef[1], "k2": coef[2],
            "F": imp[t1].tolist(), "G": imp[t2].tolist(), "start": runs["start"].astype(str).tolist(), "actual": y.tolist(),
            "fitted": (coef[0] + coef[1] * imp[t1] + coef[2] * imp[t2]).tolist()}

    test = res.dropna(subset=["banister"])
    scores = {}
    for c in ["past_mean", "last", "median_21d", "banister"]:
        t = test.dropna(subset=[c])
        scores[c] = {"mae": float((t[c] - t["actual"]).abs().mean()), "runs": len(t)}
    # Paired difference of Banister vs the 21-day median, with a bootstrap interval over runs.
    t = test.dropna(subset=["median_21d"])
    d = (t["banister"] - t["actual"]).abs().to_numpy() - (t["median_21d"] - t["actual"]).abs().to_numpy()
    rng = np.random.default_rng(0)
    boots = [rng.choice(d, len(d)).mean() for _ in range(4000)]
    scores["banister_vs_median21"] = {"mean": float(d.mean()), "lo": float(np.percentile(boots, 2.5)), "hi": float(np.percentile(boots, 97.5))}
    (args.data / "reports" / f"banister_{target}.json").write_text(json.dumps({"scores": scores, "full": full,
        "walk": test[["start", "actual", "banister", "median_21d", "tau1", "tau2"]].astype({"start": str}).to_dict("records")}, default=float))

    print(f"target {target}: runs {len(runs)}, tested walk-forward {len(test)}")
    for c, v in scores.items():
        print(c, {k: round(x, 3) for k, x in v.items()})
    print(f"fit on all: tau1 {t1} d, tau2 {t2} d, p0 {coef[0]:.2f}, k1 {coef[1]:.4f} (fitness), k2 {coef[2]:.4f} (fatigue)")
    print("tau choices over the walk:", test.groupby(["tau1", "tau2"]).size().sort_values(ascending=False).head(5).to_dict())


if __name__ == "__main__":
    main()
