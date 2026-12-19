"""Expected heart rate in a run: models compared honestly, on runs they never saw.

Reads <data>/dataset/features.parquet (features.py); writes <data>/reports/model.html, model_scores.csv
and model_offset_effects.csv.

The data is split by date, once, before anything else: the first 80% of runs ("development") is
used for every choice; the last 20% ("hold-out") is predicted once, at the end, by the model chosen
on development — it played no part in any choice. Every split is by whole runs: the 5-s steps of
one run are nearly alike, so steps of one run never sit on both sides.

Models (each 5-s step, scored from the first minute on):
  M0  the training runs' average heart rate (no information: the floor to beat)
  M1  pace, linear: HR from pace history (grade-adjusted speed averaged over 15 s…5 min), grade,
      time and climb so far (drift) — the usual first-order description of heart-rate response
  M2  pace, boosted trees (LightGBM), same inputs, HR only allowed to rise with pace
  M3  M2 + the day's inputs as more columns for the trees
  M5  two layers (a mixed-model idea): M2 for the shape within the run, plus the run's offset
      predicted from the day by a ridge regression on one row per run. The offset it learns from
      is out-of-fold (M2 trained without that run), so it isn't flattered.
  M6  M5 with "recent form" only for the offset (no sleep/HRV/load/weather): is the day worth it?

Development scoring: 5-fold by run, and walk-forward (blocks of 10 runs, each predicted only from
earlier runs). MAE per step (bpm), the run's offset |mean error|, and differences to M2 with a 95%
bootstrap interval over runs. Ablation on M5: each group of day inputs left out.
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
from sklearn.impute import SimpleImputer
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")
RUN_INPUTS = ["gap_ewm15", "gap_ewm30", "gap_ewm60", "gap_ewm120", "gap_ewm300", "grade_ewm30", "elapsed_min", "moving_min",
              "climb_m", "work_sofar", "altitude", "paused_before", "last_pause_s", "since_pause_s"]
GROUPS = {
    "recent form": ["form_hr_per_speed", "form_runs"],
    "sleep": ["sleep_h", "deep_h", "rem_h", "sleep_score", "sleep_resp", "sleep_stress"],
    "HRV": ["hrv", "hrv_weekly", "hrv_vs_base"],
    "resting HR, stress, steps": ["rhr_prev", "stress_prev", "steps_prev"],
    "training load": ["load_24h", "load_48h", "load_7d", "load_28d", "acwr", "hours_since_last"],
    "fitness-fatigue (Banister)": ["imp_1d", "imp_3d", "imp_7d", "imp_14d", "imp_28d", "imp_42d", "form_tsb", "banister_pred"],
    "previous activity": ["since_prev_end_min", "prev_trimp", "prev_was_run", "warmth"],
    "weather": ["temperature_2m", "dew_point_2m", "relative_humidity_2m", "apparent_temperature", "wind_speed_10m", "precipitation", "shortwave_radiation", "outdoor"],
    "hour & VO2max": ["hour", "vo2max_known"],
}
DAY = [c for g in GROUPS.values() for c in g]
HOLDOUT = 0.2


def lgbm(cols):
    return lgb.LGBMRegressor(n_estimators=400, learning_rate=0.05, num_leaves=31, min_child_samples=200, subsample=0.8, subsample_freq=1,
                             colsample_bytree=0.8, monotone_constraints=[1 if c.startswith("gap_ewm") else 0 for c in cols], verbose=-1, n_jobs=8)


def ridge():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), RidgeCV(alphas=np.logspace(-1, 4, 30)))


class Simple:
    """M0–M3: one model on the step rows."""

    def __init__(self, kind, cols):
        self.kind, self.cols = kind, cols

    def fit(self, tr):
        if self.kind == "mean":
            self.mean = tr["hr"].mean()
            return self
        self.m = (lgbm(self.cols) if self.kind == "trees" else ridge()).fit(tr[self.cols], tr["hr"])
        return self

    def predict(self, te):
        return np.full(len(te), self.mean) if self.kind == "mean" else self.m.predict(te[self.cols])


class TwoLayer:
    """M5/M6: pace trees for the shape + ridge on one row per run for the offset (learned out of fold)."""

    def __init__(self, day_cols, inner=4):
        self.day_cols, self.inner = day_cols, inner

    def fit(self, tr):
        runs = tr["run"].to_numpy()
        oof = np.zeros(len(tr))
        for a, b in GroupKFold(self.inner).split(tr, groups=runs):
            oof[b] = lgbm(RUN_INPUTS).fit(tr.iloc[a][RUN_INPUTS], tr.iloc[a]["hr"]).predict(tr.iloc[b][RUN_INPUTS])
        resid = pd.Series(tr["hr"].to_numpy() - oof, index=tr.index).groupby(tr["run"]).mean()
        self.day = tr.groupby("run")[self.day_cols].first().loc[resid.index]
        self.resid = resid
        self.offset = ridge().fit(self.day, resid) if self.day_cols else None
        self.pace = lgbm(RUN_INPUTS).fit(tr[RUN_INPUTS], tr["hr"])
        return self

    def refit_offset(self, cols):
        """The same pace layer and out-of-fold offsets, another set of day inputs (for the ablation)."""
        t = TwoLayer(cols)
        t.pace, t.resid, t.day = self.pace, self.resid, self.day[cols]
        t.offset = ridge().fit(t.day, t.resid) if cols else None
        return t

    def predict(self, te):
        p = self.pace.predict(te[RUN_INPUTS])
        if self.offset is None:
            return p + self.resid.mean()
        rows = te.groupby("run")[self.day_cols].first()
        off = pd.Series(self.offset.predict(rows), index=rows.index)
        return p + te["run"].map(off).to_numpy()


MODELS = {
    "M0 average": lambda: Simple("mean", []),
    "M1 pace, linear": lambda: Simple("linear", RUN_INPUTS),
    "M2 pace, trees": lambda: Simple("trees", RUN_INPUTS),
    "M3 pace + day, trees": lambda: Simple("trees", RUN_INPUTS + DAY),
    "M5 pace + day offset": lambda: TwoLayer(DAY),
    "M6 pace + recent form offset": lambda: TwoLayer(GROUPS["recent form"]),
}


def live(df, pred, n0):
    """In-run calibration: at each step, the prediction plus the run's mean error so far (only earlier
    steps), shrunk by n/(n + n0) — little trust after a few steps, more as the run goes on."""
    res = pd.Series(df["hr"].to_numpy() - pred)
    g = res.groupby(df["run"].to_numpy())
    n = g.cumcount().to_numpy()  # steps before this one
    prev_sum = (g.cumsum() - res).to_numpy()
    mean_so_far = np.where(n > 0, prev_sum / np.maximum(n, 1), 0.0)
    return pred + mean_so_far * n / (n + n0)


def scores(df, pred, model):
    e = pd.DataFrame({"run": df["run"], "err": pred - df["hr"].to_numpy()})
    g = e.groupby("run")["err"]
    return pd.DataFrame({"model": model, "run": g.mean().index, "mae": g.apply(lambda x: x.abs().mean()).to_numpy(), "offset": g.mean().abs().to_numpy(),
                         "bias": g.mean().to_numpy()})


def ci(diff, n=4000, seed=0):
    rng = np.random.default_rng(seed)
    boots = [rng.choice(diff, len(diff)).mean() for _ in range(n)]
    return diff.mean(), np.percentile(boots, 2.5), np.percentile(boots, 97.5)


def compare(pr, ref="M2 pace, trees"):
    base = pr[pr["model"] == ref].set_index("run")["mae"]
    out = []
    for m, g in pr.groupby("model", sort=False):
        d = (g.set_index("run")["mae"] - base).dropna().to_numpy()
        mean, lo, hi = ci(d)
        out.append({"model": m, "runs": g["run"].nunique(), "MAE": g["mae"].mean(), "offset": g["offset"].mean(),
                    f"MAE vs {ref.split()[0]} (95% CI)": f"{mean:+.2f} [{lo:+.2f}, {hi:+.2f}]"})
    return pd.DataFrame(out)


def png(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def table(df, fmt="{:.2f}"):
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    body = "".join("<tr>" + "".join(f"<td>{fmt.format(v) if isinstance(v, float) else html.escape(str(v))}</td>" for v in r) + "</tr>" for r in df.itertuples(index=False))
    return f"<table><tr>{head}</tr>{body}</table>"


def load(data: Path, add=None):
    """The step table and the split by date. add(df), if given, adds columns while every step of each run
    is still there (before the first minute and the steps without heart rate are dropped)."""
    df = pd.read_parquet(data / "dataset" / "features.parquet")
    df["outdoor"] = df["temperature_2m"].notna().astype(int)
    # Banister's prediction of the run's level, made walk-forward from earlier runs only (banister.py).
    bp = data / "dataset" / "banister_pace_resid.parquet"
    if bp.exists():
        df["banister_pred"] = df["run"].map(pd.read_parquet(bp).set_index("run")["banister"])
    if add is not None:
        df = add(df)
    df = df[df["hr"].notna() & df["gap"].notna() & (df["t"] >= 60)].reset_index(drop=True)
    order = df.sort_values("start").drop_duplicates("run")["run"].tolist()
    # Runs too short to tell anything (under 5 minutes of steps) are left out, and said so.
    size = df.groupby("run").size()
    short = [r for r in order if size[r] < 60]
    order = [r for r in order if r not in short]
    df = df[df["run"].isin(order)].reset_index(drop=True)
    cut = int(len(order) * (1 - HOLDOUT))
    return df, order, short, order[:cut], order[cut:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    df, order, short, dev_runs, hold_runs = load(args.data)
    dev = df[df["run"].isin(dev_runs)].reset_index(drop=True)
    hold = df[df["run"].isin(hold_runs)].reset_index(drop=True)
    out = args.data / "reports"
    out.mkdir(exist_ok=True)

    # --- Development: 5-fold by run ---
    cv_rows, cv_pred = [], {m: np.zeros(len(dev)) for m in MODELS}
    folds = list(GroupKFold(5).split(dev, groups=dev["run"]))
    ablation_rows = []
    for a, b in folds:
        tr, te = dev.iloc[a], dev.iloc[b]
        for name, make in MODELS.items():
            m = make().fit(tr)
            cv_pred[name][b] = m.predict(te)
            if name == "M5 pace + day offset":
                for g, cols in GROUPS.items():
                    ablation_rows.append(scores(te, m.refit_offset([c for c in DAY if c not in cols]).predict(te), f"M5 without {g}"))
                    ablation_rows.append(scores(te, m.refit_offset(cols).predict(te), f"pace + only {g}"))
                ablation_rows.append(scores(te, m.refit_offset([]).predict(te), "pace + no day (mean offset)"))
    cv = pd.concat([scores(dev, cv_pred[m], m) for m in MODELS])
    cv_table = compare(cv)

    abl = pd.concat([cv[cv["model"] == "M5 pace + day offset"]] + ablation_rows)
    abl_table = compare(abl, ref="M5 pace + day offset")

    # --- Development: walk-forward in blocks of 10 runs ---
    wf_rows = []
    start_at = max(40, len(dev_runs) // 4)
    for k in range(start_at, len(dev_runs), 10):
        tr = dev[dev["run"].isin(dev_runs[:k])]
        te = dev[dev["run"].isin(dev_runs[k:k + 10])]
        for name, make in MODELS.items():
            wf_rows.append(scores(te, make().fit(tr).predict(te), name))
    wf_table = compare(pd.concat(wf_rows))

    # --- In-run calibration: the shrinkage chosen on development (out-of-fold predictions of M3) ---
    base_pred = cv_pred["M3 pace + day, trees"]
    grid = [10, 20, 40, 60, 90, 120, 180, 240, 360]
    after = (dev["t"] >= 600).to_numpy()
    cal_dev = {n0: float(np.abs(live(dev, base_pred, n0) - dev["hr"].to_numpy())[after].mean()) for n0 in grid}
    n0_best = min(cal_dev, key=cal_dev.get)
    cal_rows = [{"set": "development (5-fold)", "from minute": 10, "before": float(np.abs(base_pred - dev["hr"].to_numpy())[after].mean()), "live": cal_dev[n0_best]}]

    # --- The choice, made on development only; then the hold-out, once ---
    chosen = cv_table.sort_values("MAE").iloc[0]["model"]
    hold_rows = []
    fitted = {}
    for name, make in MODELS.items():
        fitted[name] = make().fit(dev)
        hold_rows.append(scores(hold, fitted[name].predict(hold), name))
    hold_table = compare(pd.concat(hold_rows))
    hp3 = fitted["M3 pace + day, trees"].predict(hold)
    hlive = live(hold, hp3, n0_best)
    for minute in [2, 5, 10, 20]:
        m = (hold["t"] >= minute * 60).to_numpy()
        cal_rows.append({"set": "hold-out", "from minute": minute, "before": float(np.abs(hp3 - hold["hr"].to_numpy())[m].mean()),
                         "live": float(np.abs(hlive - hold["hr"].to_numpy())[m].mean())})
    calibration = pd.DataFrame(cal_rows)
    print("== LIVE CALIBRATION (n0 = %d steps, chosen on development)" % n0_best)
    print(calibration.round(2).to_string(index=False))

    # What the day does to the offset: standardised ridge coefficients of M5 fitted on development,
    # with a bootstrap over runs (bpm per one standard deviation of the input).
    m5 = fitted["M5 pace + day offset"]
    X, y = m5.day, m5.resid
    rng = np.random.default_rng(1)
    coefs = []
    for _ in range(300):
        idx = rng.choice(len(X), len(X))
        r = ridge().fit(X.iloc[idx], y.iloc[idx])
        coefs.append(r[-1].coef_)
    coefs = np.array(coefs)
    full = ridge().fit(X, y)[-1].coef_
    effects = pd.DataFrame({"input": X.columns, "bpm per 1 SD": full, "2.5%": np.percentile(coefs, 2.5, axis=0), "97.5%": np.percentile(coefs, 97.5, axis=0),
                            "SD of input": X.std().to_numpy()})
    effects["clear"] = np.where((effects["2.5%"] > 0) | (effects["97.5%"] < 0), "yes", "")
    effects = effects.reindex(effects["bpm per 1 SD"].abs().sort_values(ascending=False).index)
    effects.to_csv(out / "model_offset_effects.csv", index=False)
    cv_table.to_csv(out / "model_scores.csv", index=False)

    # --- Figures ---
    figs = []
    hp = pd.concat(hold_rows)
    names = list(MODELS)
    fig, ax = plt.subplots(figsize=(9, 3.8))
    for i, n in enumerate(names):
        v = hp[hp["model"] == n]["mae"]
        ax.scatter(np.full(len(v), i) + np.random.default_rng(i).uniform(-0.15, 0.15, len(v)), v, s=10, color="#1f5fbf", alpha=0.5)
        ax.plot([i - 0.3, i + 0.3], [v.mean()] * 2, color="#222", lw=2)
    ax.set_xticks(range(len(names)), [n.replace(" ", "\n", 1) for n in names], fontsize=8)
    ax.set_ylabel("MAE per step (bpm)")
    ax.set_title("Hold-out: the last 20% of runs, predicted once by models trained on the first 80%")
    figs.append((png(fig), f"Each dot is one hold-out run (n = {len(hold_runs)}, {pd.Timestamp(hold['date'].min()).date()} – {pd.Timestamp(hold['date'].max()).date()}); y = mean absolute error over its 5-s steps from the first minute on. Black bar = mean over runs. Lower is better. The models were trained on the earlier {len(dev_runs)} runs only."))

    fig, ax = plt.subplots(figsize=(8, 0.32 * len(effects) + 1))
    e = effects.iloc[::-1]
    ax.errorbar(e["bpm per 1 SD"], range(len(e)), xerr=[e["bpm per 1 SD"] - e["2.5%"], e["97.5%"] - e["bpm per 1 SD"]], fmt="o", color="#1f5fbf", ms=4, capsize=2)
    ax.axvline(0, color="#999", lw=0.8)
    ax.set_yticks(range(len(e)), e["input"], fontsize=8)
    ax.set_xlabel("change in the run's heart-rate offset (bpm) per one standard deviation of the input")
    figs.append((png(fig), "What the day does to the run's level, all inputs together (M5's offset layer, ridge, fitted on the development runs). Dot: the estimate; bar: 95% bootstrap interval over runs. Right of 0: that input up by one typical step (its standard deviation, in the table) goes with a higher heart rate at the same pace. A bar crossing 0: not shown by this data. Correlated inputs share credit, so read groups, not single bars."))

    g = hold[hold["run"] == hold_runs[len(hold_runs) // 2]]
    fig, ax = plt.subplots(figsize=(9, 3.2))
    ax.plot(g["t"] / 60, g["hr"], color="#888", lw=0.8, label="measured")
    for n, c in [("M2 pace, trees", "#1f5fbf"), (chosen, "#c25a00")]:
        ax.plot(g["t"] / 60, fitted[n].predict(g), color=c, lw=1.3, label=n)
    ax.set_xlabel("minutes from start")
    ax.set_ylabel("bpm")
    ax.legend(fontsize=8)
    ax.set_title(f"A hold-out run ({pd.Timestamp(g['date'].iloc[0]).date()})", fontsize=9)
    figs.append((png(fig), "One run from the hold-out (the middle one by date), never seen in training. Grey: measured heart rate in 5-s steps; blue: from pace history alone; orange: the model chosen on development."))

    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Expected heart rate: models</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1000px;margin:2em auto;padding:0 1em;color:#222}}table{{border-collapse:collapse;margin:1em 0;font-size:14px}}td,th{{border:1px solid #ccc;padding:4px 8px;text-align:right}}th{{background:#f3f3f3}}figcaption{{font-size:13px;color:#555;margin-bottom:2em}}img{{max-width:100%}}</style></head><body>
<h1>Expected heart rate: models</h1>
<p>{len(order)} runs ({pd.Timestamp(df['date'].min()).date()} – {pd.Timestamp(df['date'].max()).date()}), {len(df)} five-second steps from the first minute on; {len(short)} runs under 5 minutes left out. Development: the first {len(dev_runs)} runs; hold-out: the last {len(hold_runs)}, from {pd.Timestamp(hold['date'].min()).date()}.</p>
<h2>Development, 5-fold by run</h2>{table(cv_table)}
<h2>Development, walk-forward (blocks of 10 runs, only earlier runs)</h2>{table(wf_table)}
<p>Chosen on development (lowest 5-fold MAE): <b>{html.escape(chosen)}</b>.</p>
<h2>Hold-out, once</h2>{table(hold_table)}
<p>MAE: mean absolute error per step, averaged over runs. Offset: |mean error| of a run — the level missed for the whole run. Intervals: bootstrap over runs; one crossing 0 means the difference isn't shown by this data.</p>
<h2>Which day inputs matter (development, 5-fold; M5's offset layer)</h2>{table(abl_table)}
<p>"M5 without X": positive = leaving X out made it worse (X helped). "pace + only X": compared with M5; the "no day" row is the pace layer with a constant offset.</p>
<h2>Figures</h2>{''.join(f'<figure><img src="data:image/png;base64,{b}"><figcaption>{html.escape(c)}</figcaption></figure>' for b, c in figs)}
<h2>The offset layer's inputs</h2>{table(effects)}
</body></html>"""
    (out / "model.html").write_text(page, encoding="utf-8")

    # Everything the readable report (report.py) shows, as data.
    hp_all = pd.concat(hold_rows)
    m3h = hp_all[hp_all["model"] == "M3 pace + day, trees"].sort_values("mae")
    examples = []
    for run in [m3h.iloc[len(m3h) // 2]["run"], m3h.iloc[len(m3h) // 5]["run"]]:
        g = hold[hold["run"] == run]
        examples.append({"date": str(pd.Timestamp(g["date"].iloc[0]).date()), "t": (g["t"] / 60).round(2).tolist(), "hr": g["hr"].round(0).tolist(),
                         "pace_only": np.round(fitted["M2 pace, trees"].predict(g), 1).tolist(), "chosen": np.round(fitted["M3 pace + day, trees"].predict(g), 1).tolist(),
                         "live": np.round(live(g, fitted["M3 pace + day, trees"].predict(g), n0_best), 1).tolist(),
                         "gap": g["gap"].round(2).tolist(), "mae_chosen": float(m3h.set_index("run").loc[run, "mae"])})
    import json as _json
    (out / "model_results.json").write_text(_json.dumps({
        "runs": len(order), "steps": len(df), "dev_runs": len(dev_runs), "hold_runs": len(hold_runs),
        "dev_from": str(pd.Timestamp(dev["date"].min()).date()), "dev_to": str(pd.Timestamp(dev["date"].max()).date()),
        "hold_from": str(pd.Timestamp(hold["date"].min()).date()), "hold_to": str(pd.Timestamp(hold["date"].max()).date()),
        "chosen": chosen, "cv": cv_table.to_dict("records"), "walk_forward": wf_table.to_dict("records"), "hold": hold_table.to_dict("records"),
        "hold_per_run": hp_all.assign(run=hp_all["run"].astype(str)).to_dict("records"),
        "ablation": abl_table.to_dict("records"), "effects": effects.to_dict("records"), "examples": examples,
        "calibration": calibration.to_dict("records"), "calibration_n0": n0_best,
    }, default=float), encoding="utf-8")
    pd.set_option("display.width", 200)
    for t, x in [("CV", cv_table), ("WALK-FORWARD", wf_table), ("HOLD-OUT", hold_table), ("ABLATION", abl_table), ("EFFECTS", effects)]:
        print("==", t)
        print(x.to_string(index=False))
    print("chosen:", chosen, "| dev runs", len(dev_runs), "hold-out runs", len(hold_runs), "short", len(short))


if __name__ == "__main__":
    main()
