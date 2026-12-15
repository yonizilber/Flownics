"""How much do the run summaries lose? Rebuild each run from its stored segments and compare with the raw FIT.

The app condenses a run (one reading a second) into segments (RunStructure: start/end, mean and
start/end speed, mean/start/end heart rate, and for steady segments a fitted heart-rate curve:
settled level, time constant tau, drift). If that condensing is good, the readings can be rebuilt
from the segments with an error close to the readings' own noise. This script measures exactly that,
per run and overall, against simple baselines:

  heart rate   R0 the run's mean (no structure at all)      speed   S0 the run's mean
               R1 each segment's mean (step)                         S1 each segment's mean
               R2 straight line, start -> end of segment             S2 straight line start -> end
               R3 the fitted curve where the app has one, else R2

Compared over the 5-s bins the app itself uses (mean of the readings in each bin, moving bins only).
Score: MAE (bpm, m/s), and the share of the run's own variation explained, R2 = 1 - SSE/SS(around
the run mean). Inputs: <data>/phone/db/flownics.db (run_structures) and <data>/phone/fit/<id>.fit.
Output: <data>/reports/reconstruction.html (self-contained, captioned charts) + reconstruction.csv.
Nothing here is personal: it reads the data folder, which is outside the repo.
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
import math
import sqlite3
from pathlib import Path

import fitdecode
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BIN = 5


def read_fit(path: Path) -> pd.DataFrame:
    """Per-reading time (s from the first record), HR, speed — the same fields and time base as RunAnalysis.fromFit."""
    rows = []
    t0 = None
    with fitdecode.FitReader(str(path)) as fr:
        for m in fr:
            if not isinstance(m, fitdecode.FitDataMessage) or m.name != "record":
                continue
            ts = m.get_value("timestamp", fallback=None)
            if ts is None:
                continue
            t = ts.timestamp()
            t0 = t if t0 is None else t0
            speed = m.get_value("enhanced_speed", fallback=None)
            if speed is None:
                speed = m.get_value("speed", fallback=None)
            rows.append((t - t0, m.get_value("heart_rate", fallback=None), speed))
    return pd.DataFrame(rows, columns=["t", "hr", "speed"])


def bins_of(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["bin"] = (df["t"] // BIN).astype(int)
    return df.groupby("bin")[["hr", "speed"]].mean()


def curve(seg: dict, t: np.ndarray) -> np.ndarray | None:
    """The app's fitted curve A + (H0 - A)e^(-t/tau) + D t/60, rebuilt from what is stored (H0 = hrStart)."""
    if seg.get("hrSettled") is None:
        return None
    tau, d, h0 = seg["hrTauS"], seg["hrDriftPerMin"], seg["hrStart"]
    dur = seg["endS"] - seg["startS"]
    ts = min(3.0 * tau, dur)
    e = math.exp(-ts / tau)
    a = (seg["hrSettled"] - h0 * e - d * ts / 60) / (1 - e)
    return a + (h0 - a) * np.exp(-t / tau) + d * t / 60


def rebuild(structure: dict, b: pd.DataFrame) -> pd.DataFrame:
    out = []
    for k, s in enumerate(structure["segments"]):
        idx = [i for i in range(s["startS"] // BIN, s["endS"] // BIN) if i in b.index]
        if not idx:
            continue
        t = np.array([(i - s["startS"] // BIN) * BIN + BIN / 2 for i in idx], dtype=float)
        frac = t / max(1.0, s["endS"] - s["startS"])
        lin_hr = s["hrStart"] + (s["hrEnd"] - s["hrStart"]) * frac
        fit = curve(s, t)
        out.append(pd.DataFrame({
            "bin": idx, "seg": k, "variable": s.get("variable", False), "fitted": fit is not None,
            "hr": b.loc[idx, "hr"].to_numpy(), "speed": b.loc[idx, "speed"].to_numpy(),
            "R1": s["hrMean"], "R2": lin_hr, "R3": fit if fit is not None else lin_hr,
            "S1": s["speedMean"], "S2": s["speedStart"] + (s["speedEnd"] - s["speedStart"]) * frac,
        }))
    if not out:
        return pd.DataFrame()
    df = pd.concat(out, ignore_index=True)
    df["R0"] = df["hr"].mean()
    df["S0"] = df["speed"].mean()
    return df


def score(y: np.ndarray, yhat: np.ndarray) -> tuple[float, float, float]:
    ok = ~np.isnan(y)
    y, yhat = y[ok], np.asarray(yhat, dtype=float)[ok]
    if len(y) < 2:
        return math.nan, math.nan, math.nan
    sse = float(((y - yhat) ** 2).sum())
    ss = float(((y - y.mean()) ** 2).sum())
    return float(np.abs(y - yhat).mean()), (1 - sse / ss) if ss > 0 else math.nan, float(np.percentile(np.abs(y - yhat), 90))


def png(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    phone = args.data / "phone"
    con = sqlite3.connect(phone / "db" / "flownics.db")
    runs = con.execute(
        "select r.activityId, r.json, a.startedAtMillis from run_structures r join activities a on a.id = r.activityId order by a.startedAtMillis"
    ).fetchall()

    per_run, all_rows, skipped = [], [], []
    for aid, js, started in runs:
        fit = phone / "fit" / f"{aid}.fit"
        if not fit.exists():
            skipped.append(f"{aid}: no FIT file")
            continue
        structure = json.loads(js)
        df = rebuild(structure, bins_of(read_fit(fit)))
        if df.empty or df["hr"].notna().sum() < 10:
            skipped.append(f"{aid}: no heart rate in the readings")
            continue
        df["run"] = aid
        all_rows.append(df)
        row = {"run": aid, "date": pd.to_datetime(started, unit="ms").date(), "segments": len(structure["segments"]),
               "bins": len(df), "numbers_stored": 0}
        # Compression: readings (HR + speed a bin) vs numbers the segments keep for the same two signals.
        row["numbers_stored"] = sum(6 + (4 if s.get("hrSettled") is not None else 0) for s in structure["segments"])
        row["ratio"] = round(2 * len(df) / row["numbers_stored"], 1)
        for m in ["R0", "R1", "R2", "R3"]:
            row[f"hr_{m}_mae"], row[f"hr_{m}_r2"], row[f"hr_{m}_p90"] = score(df["hr"].to_numpy(), df[m].to_numpy())
        for m in ["S0", "S1", "S2"]:
            row[f"sp_{m}_mae"], row[f"sp_{m}_r2"], row[f"sp_{m}_p90"] = score(df["speed"].to_numpy(), df[m].to_numpy())
        per_run.append(row)

    if not per_run:
        raise SystemExit("No run could be compared: " + "; ".join(skipped))
    res = pd.DataFrame(per_run)
    allr = pd.concat(all_rows, ignore_index=True)
    out = args.data / "reports"
    out.mkdir(parents=True, exist_ok=True)
    res.to_csv(out / "reconstruction.csv", index=False)

    # Overall: R2 against each run's own mean (pooled within-run), so between-run differences don't flatter it.
    def pooled(col_y, col_hat):
        sse = ss = 0.0
        maes = []
        for _, g in allr.groupby("run"):
            y, h = g[col_y].to_numpy(), g[col_hat].to_numpy(dtype=float)
            ok = ~np.isnan(y)
            sse += ((y[ok] - h[ok]) ** 2).sum()
            ss += ((y[ok] - y[ok].mean()) ** 2).sum()
            maes.append(np.abs(y[ok] - h[ok]))
        e = np.concatenate(maes)
        return e.mean(), 1 - sse / ss, np.percentile(e, 90)

    summary = []
    for m, name in [("R0", "run mean only"), ("R1", "segment mean (step)"), ("R2", "segment line start→end"), ("R3", "fitted curve where present, else line")]:
        summary.append(("heart rate (bpm)", name, *pooled("hr", m)))
    for m, name in [("S0", "run mean only"), ("S1", "segment mean (step)"), ("S2", "segment line start→end")]:
        summary.append(("speed (m/s)", name, *pooled("speed", m)))
    summ = pd.DataFrame(summary, columns=["signal", "rebuilt from", "MAE", "R² (within run)", "90th pct |error|"])

    # Where the error lives: steady vs uneven segments, with and without a fitted curve.
    allr["err3"] = (allr["hr"] - allr["R3"]).abs()
    allr["kind"] = np.where(allr["variable"], "uneven (told by pace percentiles)", np.where(allr["fitted"], "steady, curve fitted", "steady, no curve (short / still rising)"))
    where = allr.groupby("kind").agg(bins=("err3", "size"), mae=("err3", "mean"), p90=("err3", lambda x: np.percentile(x.dropna(), 90))).reset_index()

    # Figures.
    figs = []
    fig, ax = plt.subplots(figsize=(8, 3.6))
    order = ["R0", "R1", "R2", "R3"]
    data = [res[f"hr_{m}_r2"].dropna() for m in order]
    ax.boxplot(data, tick_labels=["run mean", "segment mean", "segment line", "fitted curve"], showfliers=True)
    ax.axhline(1, color="#999", lw=0.8, ls=":")
    ax.set_ylabel("R² within run")
    ax.set_title("Heart rate rebuilt from the stored segments")
    figs.append((png(fig), "Each box: the runs (one point each, n = %d). Y: share of the run's own heart-rate variation (around its mean, 5-s bins, moving only) that the rebuilt curve reproduces; 1 = perfect, 0 = no better than the run's mean. Box = middle half of the runs, line = median, whiskers = the rest except outliers (circles)." % len(res)))

    ex = res.sort_values("hr_R3_r2").iloc[[0, len(res) // 2, -1]]
    fig, axes = plt.subplots(3, 1, figsize=(9, 8), sharex=False)
    for ax, (_, r) in zip(axes, ex.iterrows()):
        g = allr[allr["run"] == r["run"]].sort_values("bin")
        tmin = g["bin"] * BIN / 60
        ax.plot(tmin, g["hr"], color="#888", lw=0.8, label="recorded (5-s bins)")
        ax.plot(tmin, g["R3"], color="#1f5fbf", lw=1.6, label="rebuilt from segments")
        ax.set_title(f"{r['date']}: R² {r['hr_R3_r2']:.2f}, MAE {r['hr_R3_mae']:.1f} bpm, {r['segments']} segments", fontsize=9)
        ax.set_ylabel("bpm")
    axes[-1].set_xlabel("minutes from start")
    axes[0].legend(fontsize=8, loc="lower right")
    fig.tight_layout()
    figs.append((png(fig), "Three runs: the worst, the median and the best rebuild (by R²). Grey: recorded heart rate averaged over 5 s. Blue: the curve rebuilt only from the numbers stored per segment (fitted curve where the app has one, else a straight line from the segment's start to its end). Gaps are pauses."))

    def table(df: pd.DataFrame, fmt="{:.2f}") -> str:
        head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
        body = "".join("<tr>" + "".join(f"<td>{fmt.format(v) if isinstance(v, float) else html.escape(str(v))}</td>" for v in row) + "</tr>" for row in df.itertuples(index=False))
        return f"<table><tr>{head}</tr>{body}</table>"

    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Run summaries: what they lose</title>
<style>body{{font-family:system-ui,sans-serif;max-width:980px;margin:2em auto;padding:0 1em;color:#222}}table{{border-collapse:collapse;margin:1em 0;font-size:14px}}td,th{{border:1px solid #ccc;padding:4px 8px;text-align:right}}th{{background:#f3f3f3}}figcaption{{font-size:13px;color:#555;margin-bottom:2em}}img{{max-width:100%}}</style></head><body>
<h1>Run summaries: what they lose</h1>
<p>{len(res)} runs from the phone ({res['date'].min()} – {res['date'].max()}), {len(allr)} five-second bins. Each run's heart rate and speed rebuilt only from its stored segments and compared with the recording. Median compression: {res['ratio'].median():.0f} readings per stored number.</p>
<h2>Overall</h2>{table(summ)}
<p>R² here is within each run (error against each run's own mean, pooled), so differences between runs don't inflate it.</p>
<h2>Where the heart-rate error lives (fitted curve, else line)</h2>{table(where)}
<h2>Figures</h2>
{''.join(f'<figure><img src="data:image/png;base64,{b}"><figcaption>{html.escape(c)}</figcaption></figure>' for b, c in figs)}
<h2>Per run</h2>{table(res[['date','segments','bins','ratio','hr_R0_mae','hr_R2_mae','hr_R3_mae','hr_R3_r2','sp_S2_mae','sp_S2_r2']])}
<p>Skipped: {html.escape('; '.join(skipped) or 'none')}</p>
</body></html>"""
    (out / "reconstruction.html").write_text(page, encoding="utf-8")
    print(summ.to_string(index=False))
    print(where.to_string(index=False))
    print(f"runs {len(res)}, skipped {len(skipped)} -> {out / 'reconstruction.html'}")


if __name__ == "__main__":
    main()
