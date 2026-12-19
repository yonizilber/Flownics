"""Three tries at a better expected heart rate, on the development runs only (the hold-out stays shut).

1. A cleaner target. A wrist sensor can lock onto the cadence. Minutes where heart rate sits on the
   cadence (mean difference within 1.5 bpm, spread within 1.5 bpm) are marked. Test: the heart-rate
   model trained without them, scored on the same unmarked steps as the model trained on all.
2. The run's level as a state that moves (a Kalman filter). It is set against the current in-run
   calibration (the mean error so far, shrunk). The state is a slow level (random walk) plus a fast
   deviation that fades (AR(1)), seen through noise. Both methods forecast h ahead: 5 s, 1 min and
   5 min (using only steps up to h before). Their settings are tuned on the earlier half of the
   development runs and scored on the later half. The filter's 80% interval is checked: does it
   hold 80% of the steps?
3. Heart-rate kinetics. Faster on-response than off-response: pace averaged with one time constant
   when speeding up and another when slowing down. Also heat × time (drift: minutes moving ×
   feels-like temperature above 10 °C). Test: the heart-rate model (M3) with them against without,
   5-fold by run.

Differences carry a 95% bootstrap interval over runs. Writes <data>/reports/improve.json.
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

import train as T

ASYM = [(30, 90), (20, 180)]  # (on, off) time constants, s


def glued(df: pd.DataFrame) -> pd.Series:
    """Steps in a minute where heart rate sits on the cadence (possible lock of the wrist sensor)."""
    d = df["hr"] - df["cadence"]
    key = [df["run"], df["t"] // 60]
    g = d.groupby(key)
    m, s, n = g.transform("mean"), g.transform("std"), g.transform("size")
    return ((m.abs() <= 1.5) & (s <= 1.5) & (n >= 10)).fillna(False)


def lock_test(df: pd.DataFrame, n_perm=20, seed=0) -> dict:
    """Does heart rate pile up on the run's own cadence more than on another run's? Steady part (from minute 5):
    share of steps with |HR - cadence| <= 1 against the share 5-7 bpm away (per side), with the run's own
    cadence and with each run's cadence swapped for another run's (cadence shape kept, level swapped)."""
    b = df[(df["t"] >= 300) & df["hr"].notna() & df["cadence"].notna()]
    med = b.groupby("run")["cadence"].median()

    def ratio(d):
        d = d.round().abs()
        return (d <= 1).mean() / (((d >= 5) & (d <= 7)).mean() / 2)

    own = ratio(b["hr"] - b["cadence"])
    rng = np.random.default_rng(seed)
    perm = []
    for _ in range(n_perm):
        sw = pd.Series(rng.permutation(med.to_numpy()), index=med.index)
        perm.append(ratio(b["hr"] - (b["cadence"] - b["run"].map(med) + b["run"].map(sw))))
    return {"ratio_own": float(own), "ratio_perm_lo": float(min(perm)), "ratio_perm_hi": float(max(perm)), "cadence_median": float(b["cadence"].median())}


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["run", "t"]).copy()
    for up, down in ASYM:
        out = np.zeros(len(df))
        pos = 0
        for _, b in df.groupby("run", sort=False):
            g = b["gap"].fillna(0).to_numpy()
            dt = b["t"].diff().fillna(5).clip(lower=5).to_numpy()
            acc = g[0]
            for i, (x, d) in enumerate(zip(g, dt)):
                if d > 5:  # a pause: effort decays toward 0 with the off constant
                    acc *= np.exp(-(d - 5) / down)
                tau = up if x > acc else down
                acc += (1 - np.exp(-5 / tau)) * (x - acc)
                out[pos + i] = acc
            pos += len(b)
        df[f"gap_up{up}_down{down}"] = out
    df["heat_time"] = df["moving_min"] * (df["apparent_temperature"] - 10).clip(lower=0)
    df["glued"] = glued(df)
    return df


def oof(dev, cols, train_mask=None):
    pred = np.zeros(len(dev))
    for a, b in GroupKFold(5).split(dev, groups=dev["run"]):
        tr = dev.iloc[a]
        if train_mask is not None:
            tr = tr[train_mask[a]]
        pred[b] = T.lgbm(cols).fit(tr[cols], tr["hr"]).predict(dev.iloc[b][cols])
    return pred


def per_run_mae(df, pred, mask=None):
    e = pd.Series(np.abs(pred - df["hr"].to_numpy()))
    if mask is not None:
        e = e[mask]
    return e.groupby(df["run"].to_numpy()[e.index]).mean()


def vs(a: pd.Series, b: pd.Series):
    d = (a - b).dropna().to_numpy()
    m, lo, hi = T.ci(d)
    return {"mae_new": float(a.mean()), "mae_base": float(b.mean()), "diff": m, "lo": lo, "hi": hi}


# --- 2. The run's level as a moving state ---
def padded(df, res):
    runs = df["run"].unique()
    L = df.groupby("run").size().max()
    E = np.full((len(runs), L), np.nan)
    T_ = np.full((len(runs), L), np.nan)
    for i, (r, b) in enumerate(df.groupby("run", sort=False)):
        E[i, :len(b)] = res[b.index]
        T_[i, :len(b)] = b["t"].to_numpy()
    return E, T_


def kalman(E, ks, q_l, q_a, phi, r, p0):
    """Level + fading deviation. Returns, per horizon k (steps), the forecast of each step's error made from
    steps up to k before, and its variance (with the observation noise)."""
    R, L = E.shape
    m = np.zeros((R, 2))
    P = np.zeros((R, 2, 2))
    P[:, 0, 0] = p0
    P[:, 1, 1] = q_a / max(1 - phi ** 2, 1e-6)
    F = np.array([[1, 0], [0, phi]])
    Q = np.diag([q_l, q_a])
    fm = np.zeros((R, L, 2))
    fP = np.zeros((R, L, 2, 2))
    m0, P0 = m.copy(), P.copy()
    for i in range(L):
        if i > 0:
            m = m @ F.T
            P = F @ P @ F.T + Q
        e = E[:, i]
        ok = ~np.isnan(e)
        S = P[:, 0, 0] + P[:, 1, 1] + 2 * P[:, 0, 1] + r
        K = (P[:, :, 0] + P[:, :, 1]) / S[:, None]
        inn = np.where(ok, e - m[:, 0] - m[:, 1], 0)
        m = m + K * inn[:, None]
        P = np.where(ok[:, None, None], P - np.einsum("ri,rj->rij", K, K) * S[:, None, None], P)
        fm[:, i], fP[:, i] = m, P
    out = {}
    for k in ks:
        mean = np.zeros((R, L))
        var = np.zeros((R, L))
        # Steps before k: only the prior.
        mean[:, :k] = 0
        var[:, :k] = P0[:, 0, 0][:, None] + P0[:, 1, 1][:, None] + r
        src_m, src_P = fm[:, :-k], fP[:, :-k]
        mean[:, k:] = src_m[..., 0] + phi ** k * src_m[..., 1]
        var[:, k:] = src_P[..., 0, 0] + k * q_l + phi ** (2 * k) * src_P[..., 1, 1] + q_a * (1 - phi ** (2 * k)) / max(1 - phi ** 2, 1e-6) \
            + 2 * phi ** k * src_P[..., 0, 1] + r
        out[k] = (mean, var)
    return out


def cummean(E, ks, n0):
    ok = ~np.isnan(E)
    s = np.cumsum(np.where(ok, E, 0), axis=1)
    n = np.cumsum(ok, axis=1)
    out = {}
    for k in ks:
        mean = np.zeros_like(E)
        sk, nk = s[:, :-k], n[:, :-k]
        mean[:, k:] = np.where(nk > 0, sk / np.maximum(nk, 1), 0) * nk / (nk + n0)
        out[k] = mean
    return out


def score(E, Tm, fc, from_s):
    m = ~np.isnan(E) & (Tm >= from_s)
    err = np.abs(E - fc)
    per_run = np.array([err[i][m[i]].mean() if m[i].any() else np.nan for i in range(len(E))])
    return per_run


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    df, order, short, dev_runs, hold_runs = T.load(args.data, add=add_features)
    dev = df[df["run"].isin(dev_runs)].reset_index(drop=True)
    m3 = T.RUN_INPUTS + T.DAY
    results = {"dev_runs": len(dev_runs)}

    # --- 1. Lock minutes ---
    gl = dev["glued"].to_numpy(bool)
    base = oof(dev, m3)
    clean = oof(dev, m3, train_mask=~gl)
    r1 = vs(per_run_mae(dev, clean, ~gl), per_run_mae(dev, base, ~gl))
    r1.update({"glued_share": float(gl.mean()), "runs_with_glued": int(dev.loc[gl, "run"].nunique())}, **lock_test(dev))
    print("== 1. lock minutes:", {k: round(v, 3) for k, v in r1.items()})
    results["lock"] = r1

    # --- 3. Kinetics and heat ---
    rows = []
    asym_cols = [f"gap_up{u}_down{d}" for u, d in ASYM]
    b_run = per_run_mae(dev, base)
    for name, cols in [("on/off kinetics", m3 + asym_cols), ("heat × time", m3 + ["heat_time"]), ("both", m3 + asym_cols + ["heat_time"])]:
        p = oof(dev, cols)
        rows.append({"variant": name, **vs(per_run_mae(dev, p), b_run)})
        print("== 3.", rows[-1])
    results["kinetics"] = rows

    # --- 2. Kalman against the shrunk mean, on the out-of-fold residuals of M3 ---
    res = dev["hr"].to_numpy() - base
    half = dev_runs[: len(dev_runs) // 2]
    tune, test = dev[dev["run"].isin(half)], dev[~dev["run"].isin(half)]
    Et, Tt = padded(tune, res)
    Ee, Te = padded(test, res)
    p0 = float(pd.Series(res[tune.index]).groupby(tune["run"].to_numpy()).mean().var())
    ks = {"5 s": 1, "1 min": 12, "5 min": 60}
    grid = list(itertools.product([0.0, 0.9, 0.97, 0.99, 0.995], [0.0, 0.02, 0.1, 0.3, 1.0], [0.5, 2.0, 6.0], [2.0, 4.0, 16.0, 36.0, 80.0]))
    best = {k: (np.inf, None) for k in ks}
    for phi, q_l, q_a, r in grid:
        out = kalman(Et, list(ks.values()), q_l, q_a, phi, r, p0)
        for name, k in ks.items():
            v = np.nanmean(score(Et, Tt, out[k][0], 120))
            if v < best[name][0]:
                best[name] = (v, (phi, q_l, q_a, r))
    n0s = [5, 10, 20, 40, 80, 160]
    best_n0 = {}
    for name, k in ks.items():
        sc = {n0: np.nanmean(score(Et, Tt, cummean(Et, [k], n0)[k], 120)) for n0 in n0s}
        best_n0[name] = min(sc, key=sc.get)
    rows = []
    for name, k in ks.items():
        phi, q_l, q_a, r = best[name][1]
        mean, var = kalman(Ee, [k], q_l, q_a, phi, r, p0)[k]
        cm = cummean(Ee, [k], best_n0[name])[k]
        for from_min in [2, 10]:
            a = score(Ee, Te, mean, from_min * 60)
            b = score(Ee, Te, cm, from_min * 60)
            none = score(Ee, Te, np.zeros_like(Ee), from_min * 60)
            d = a - b
            ok = ~np.isnan(d)
            mm, lo, hi = T.ci(d[ok])
            rows.append({"horizon": name, "from minute": from_min, "no calibration": float(np.nanmean(none)), "shrunk mean": float(np.nanmean(b)),
                         "Kalman": float(np.nanmean(a)), "diff": mm, "lo": lo, "hi": hi, "n0": best_n0[name], "phi": phi, "q_level": q_l, "q_dev": q_a, "r": r})
        z = 1.2816
        m = ~np.isnan(Ee) & (Te >= 120)
        inside = np.abs(Ee - mean) <= z * np.sqrt(var)
        rows[-1]["cover80"] = float(inside[m].mean())
        rows[-2]["cover80"] = rows[-1]["cover80"]
        rows[-1]["half_width80"] = float((z * np.sqrt(var))[m].mean())
        rows[-2]["half_width80"] = rows[-1]["half_width80"]
    kal = pd.DataFrame(rows)
    pd.set_option("display.width", 220)
    print("== 2. Kalman vs shrunk mean (tuned on the first half of development, scored on the second)")
    print(kal.round(3).to_string(index=False))
    results["kalman"] = rows
    results["kalman_runs"] = {"tune": len(half), "test": len(dev_runs) - len(half)}
    (args.data / "reports" / "improve.json").write_text(json.dumps(results, default=float, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
