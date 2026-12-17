"""Expected heart rate in a run: models compared honestly, on runs they never saw.

Reads <data>/dataset/features.parquet (features.py) and writes <data>/reports/model.html + model_scores.csv.

Models (each step of 5 s, scored from the first minute on):
  M0  the training runs' average heart rate (no information at all: the floor to beat)
  M1  physiology, linear: HR from pace history (grade-adjusted, averaged over 15 s…5 min), grade,
      time and climb so far (drift)
  M2  boosted trees, the same in-run inputs (HR rises with pace: a monotone constraint)
  M3  M2 + the day: sleep, HRV, resting HR, stress, Body Battery, training load, weather, hour
  M4  M1 + the day, linear (with few runs a straight line can beat trees)

Two tests, both by whole runs (steps of one run never on both sides — they aren't independent):
  leave-one-run-out: each run predicted by a model trained on all the others
  walk-forward:      each run predicted only from runs before it (as the app would), from run 8 on
Scores: MAE per step (bpm); and the run's offset, |mean(predicted − measured)| — what the day's
state (sleep, HRV, load, heat) should explain, if anything does. Ablation: M3 without each group.
With few runs every difference carries a 95% interval (bootstrap over runs).
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import warnings
from pathlib import Path

import lightgbm as lgb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
RUN_INPUTS = ["gap_ewm15", "gap_ewm30", "gap_ewm60", "gap_ewm120", "gap_ewm300", "grade_ewm30", "elapsed_min", "moving_min", "climb_m", "work_sofar", "altitude", "paused_before"]
GROUPS = {
    "sleep": ["sleep_h", "deep_h", "rem_h", "sleep_score", "sleep_resp", "sleep_stress"],
    "hrv": ["hrv", "hrv_weekly", "hrv_vs_base"],
    "resting & stress": ["rhr_prev", "stress_prev", "steps_prev", "bb_wake"],
    "training load": ["load_24h", "load_48h", "load_7d", "load_28d", "acwr", "hours_since_last"],
    "weather": ["temperature_2m", "dew_point_2m", "relative_humidity_2m", "apparent_temperature", "wind_speed_10m", "precipitation", "shortwave_radiation"],
    "hour & fitness": ["hour", "vo2max_known"],
}
DAY = [c for g in GROUPS.values() for c in g]


def lgbm(cols):
    mono = [1 if c.startswith("gap_ewm") else 0 for c in cols]
    return lgb.LGBMRegressor(n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=300, subsample=0.8, subsample_freq=1,
                             colsample_bytree=0.8, monotone_constraints=mono, verbose=-1)


def linear():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), RidgeCV(alphas=np.logspace(-2, 4, 20)))


MODELS = {
    "M0 average": None,
    "M1 pace, linear": (linear, RUN_INPUTS),
    "M2 pace, trees": (lgbm, RUN_INPUTS),
    "M3 pace + day, trees": (lgbm, RUN_INPUTS + DAY),
    "M4 pace + day, linear": (linear, RUN_INPUTS + DAY),
}


def fit_predict(spec, train, test):
    if spec is None:
        return np.full(len(test), train["hr"].mean())
    make, cols = spec
    cols = [c for c in cols if c in train.columns and train[c].notna().any()]
    m = make(cols) if make is lgbm else make()
    m.fit(train[cols], train["hr"])
    return m.predict(test[cols])


def evaluate(df, runs, scheme, models):
    preds = {name: pd.Series(np.nan, index=df.index) for name in models}
    for k, run in enumerate(runs):
        if scheme == "walk-forward" and k < 7:
            continue
        test = df["run"] == run
        train = df[(df["run"].isin(runs[:k])) if scheme == "walk-forward" else ~test]
        for name, spec in models.items():
            preds[name][test] = fit_predict(spec, train, df[test])
    return preds


def per_run(df, preds):
    rows = []
    for name, p in preds.items():
        ok = p.notna()
        g = pd.DataFrame({"run": df.loc[ok, "run"], "err": p[ok] - df.loc[ok, "hr"]})
        for run, e in g.groupby("run")["err"]:
            rows.append({"model": name, "run": run, "mae": e.abs().mean(), "offset": abs(e.mean())})
    return pd.DataFrame(rows)


def ci(diff: np.ndarray, n=4000, seed=0):
    rng = np.random.default_rng(seed)
    boots = [rng.choice(diff, len(diff)).mean() for _ in range(n)]
    return diff.mean(), np.percentile(boots, 2.5), np.percentile(boots, 97.5)


def png(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def table(df, fmt="{:.1f}"):
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    body = "".join("<tr>" + "".join(f"<td>{fmt.format(v) if isinstance(v, float) else html.escape(str(v))}</td>" for v in r) + "</tr>" for r in df.itertuples(index=False))
    return f"<table><tr>{head}</tr>{body}</table>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    df = pd.read_parquet(args.data / "dataset" / "features.parquet")
    df = df[df["hr"].notna() & df["gap"].notna() & (df["t"] >= 60)].reset_index(drop=True)
    runs = list(df.sort_values("start").drop_duplicates("run")["run"])
    out = args.data / "reports"
    out.mkdir(exist_ok=True)

    results, figs = {}, []
    for scheme in ["leave-one-run-out", "walk-forward"]:
        preds = evaluate(df, runs, scheme, MODELS)
        pr = per_run(df, preds)
        results[scheme] = (preds, pr)

    def summary(scheme):
        pr = results[scheme][1]
        s = pr.groupby("model").agg(runs=("run", "nunique"), MAE=("mae", "mean"), offset=("offset", "mean")).reset_index()
        base = pr[pr["model"] == "M1 pace, linear"].set_index("run")["mae"]
        rows = []
        for m in s["model"]:
            d = (pr[pr["model"] == m].set_index("run")["mae"] - base).dropna().to_numpy()
            mean, lo, hi = ci(d)
            rows.append(f"{mean:+.1f} [{lo:+.1f}, {hi:+.1f}]")
        s["MAE vs M1 (95% CI)"] = rows
        return s

    # Ablation (leave-one-run-out): M3 without each group of the day.
    abl = {"M3 all": (lgbm, RUN_INPUTS + DAY)}
    for g, cols in GROUPS.items():
        abl[f"M3 without {g}"] = (lgbm, RUN_INPUTS + [c for c in DAY if c not in cols])
    for g, cols in GROUPS.items():
        abl[f"M2 + only {g}"] = (lgbm, RUN_INPUTS + cols)
    ap_preds = evaluate(df, runs, "leave-one-run-out", abl)
    apr = per_run(df, ap_preds)
    base = apr[apr["model"] == "M3 all"].set_index("run")["mae"]
    m2 = results["leave-one-run-out"][1]
    m2 = m2[m2["model"] == "M2 pace, trees"].set_index("run")["mae"]
    arows = []
    for m in abl:
        mine = apr[apr["model"] == m].set_index("run")["mae"]
        ref = m2 if m.startswith("M2") else base
        mean, lo, hi = ci((mine - ref).dropna().to_numpy())
        arows.append({"model": m, "MAE": mine.mean(), "change": f"{mean:+.2f} [{lo:+.2f}, {hi:+.2f}]",
                      "compared with": "M2 (pace only)" if m.startswith("M2") else "M3 all"})
    ablation = pd.DataFrame(arows)

    # Figures.
    pr = results["leave-one-run-out"][1]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    names = list(MODELS)
    for i, n in enumerate(names):
        v = pr[pr["model"] == n]["mae"]
        ax.scatter(np.full(len(v), i) + np.random.default_rng(i).uniform(-0.12, 0.12, len(v)), v, s=14, color="#1f5fbf", alpha=0.6)
        ax.plot([i - 0.25, i + 0.25], [v.mean()] * 2, color="#222", lw=2)
    ax.set_xticks(range(len(names)), [n.replace(" ", "\n", 1) for n in names], fontsize=8)
    ax.set_ylabel("MAE per step (bpm)")
    ax.set_title("Heart rate predicted for runs the model didn't see (leave-one-run-out)")
    figs.append((png(fig), f"Each dot is one run (n = {len(runs)}), predicted by a model trained on all the other runs; y = mean absolute error over the run's 5-s steps from the first minute on. Black bar = mean over runs. Lower is better."))

    preds = results["leave-one-run-out"][0]
    best = pr[pr["model"] == "M1 pace, linear"].sort_values("mae")
    pick = [best.iloc[len(best) // 2]["run"], best.iloc[-1]["run"]]
    fig, axes = plt.subplots(2, 1, figsize=(9, 6))
    for ax, run in zip(axes, pick):
        g = df[df["run"] == run]
        ax.plot(g["t"] / 60, g["hr"], color="#888", lw=0.8, label="measured")
        ax.plot(g["t"] / 60, preds["M1 pace, linear"][g.index], color="#1f5fbf", lw=1.4, label="M1 pace, linear")
        ax.plot(g["t"] / 60, preds["M3 pace + day, trees"][g.index], color="#c25a00", lw=1.2, label="M3 pace + day, trees")
        ax.set_title(f"{g['date'].iloc[0].date()}", fontsize=9)
        ax.set_ylabel("bpm")
    axes[-1].set_xlabel("minutes from start")
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    figs.append((png(fig), "Two runs, each predicted without having seen it: the median run and the worst for M1. Grey: measured heart rate (5-s steps); blue: from pace history alone; orange: pace and the day's state. The gap between grey and a line that keeps its shape is the run's offset — the part the day should explain."))

    s1, s2 = summary("leave-one-run-out"), summary("walk-forward")
    s1.to_csv(out / "model_scores.csv", index=False)
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Expected heart rate: first models</title>
<style>body{{font-family:system-ui,sans-serif;max-width:980px;margin:2em auto;padding:0 1em;color:#222}}table{{border-collapse:collapse;margin:1em 0;font-size:14px}}td,th{{border:1px solid #ccc;padding:4px 8px;text-align:right}}th{{background:#f3f3f3}}figcaption{{font-size:13px;color:#555;margin-bottom:2em}}img{{max-width:100%}}</style></head><body>
<h1>Expected heart rate: first models</h1>
<p>{len(runs)} runs ({df['date'].min().date()} – {df['date'].max().date()}), {len(df)} five-second steps from the first minute on. Inputs made by the app's own code; weather from Open-Meteo at the start rounded to 0.1°.</p>
<h2>Leave-one-run-out</h2>{table(s1)}
<h2>Walk-forward (only earlier runs; from run 8)</h2>{table(s2)}
<p>MAE: mean absolute error per step, averaged over runs. Offset: |mean error| of a run — the level the model misses for the whole run. The interval is a bootstrap over runs: when it crosses 0, the difference isn't shown by this data.</p>
<h2>Which part of the day helps (leave-one-run-out)</h2>{table(ablation, "{:.2f}")}
<p>"without X": the change in MAE when the group is left out of M3 (positive = the group helped). "only X": the change when only that group is added to pace (negative = it helped).</p>
<h2>Figures</h2>{''.join(f'<figure><img src="data:image/png;base64,{b}"><figcaption>{html.escape(c)}</figcaption></figure>' for b, c in figs)}
</body></html>"""
    (out / "model.html").write_text(page, encoding="utf-8")
    print(s1.to_string(index=False))
    print(s2.to_string(index=False))
    print(ablation.to_string(index=False))


if __name__ == "__main__":
    main()
