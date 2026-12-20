"""Heart rate while walking, from the watch's all-day files, as a daily state (exploratory).

Reads <data>/dataset/allday_hr.parquet and allday_steps.parquet (monitoring.py), activities.csv and
offsets.parquet (offset_check.py). Part 1: walking stretches between two step updates (1–10 min),
outside recorded activities and the 2 h after them, with no running steps, with their step rate and
mean heart rate -> walk_intervals.parquet. Part 2: walking HR from step rate and hour (trees, out of
fold by month); the residual tracked by a Kalman filter (random-walk level, tuned only on forecasting
the next walk); its value just before each run set against the run's offset -> walk_state.parquet.
"""
import numpy as np, pandas as pd
from pathlib import Path
data = Path.home() / "flownics-data"
h = pd.read_parquet(data / "dataset/allday_hr.parquet")
c = pd.read_parquet(data / "dataset/allday_steps.parquet")
acts = pd.read_csv(data / "dataset/activities.csv")
acts["s"] = pd.to_datetime(acts["startMillis"], unit="ms", utc=True); acts["e"] = acts["s"] + pd.to_timedelta(acts["durationS"], unit="s")
w = c[(c["type"] == "walking") & c["since_prev_s"].between(60, 600) & (c["steps"] > 0)].copy()
w["start"] = w["ts"] - pd.to_timedelta(w["since_prev_s"], unit="s")
w["rate"] = w["steps"] / (w["since_prev_s"] / 60)
w = w[w["rate"].between(10, 160)]
# Not inside a recorded activity, and not in the 2 h after one ended (heart rate still up).
ai = pd.IntervalIndex.from_arrays(acts["s"].astype("int64"), (acts["e"] + pd.Timedelta(hours=2)).astype("int64"), closed="both")
def overlaps(s, e):
    s, e = s.astype("int64").to_numpy(), e.astype("int64").to_numpy()
    o = np.zeros(len(s), bool)
    for a, b in zip(ai.left, ai.right):
        o |= (s <= b) & (e >= a)
    return o
w = w[~overlaps(w["start"], w["ts"])]
# Running steps in the same window: not pure walking.
r = c[(c["type"] == "running") & (c["steps"] > 0)]
rt = r["ts"].astype("int64").to_numpy()
idx_s = np.searchsorted(rt, w["start"].astype("int64").to_numpy()); idx_e = np.searchsorted(rt, w["ts"].astype("int64").to_numpy(), side="right")
w = w[idx_e == idx_s]
# Mean heart rate over the interval.
ht, hv = h["ts"].astype("int64").to_numpy(), h["hr"].to_numpy(float)
cs = np.concatenate([[0], np.cumsum(hv)])
a = np.searchsorted(ht, w["start"].astype("int64").to_numpy(), side="right"); b = np.searchsorted(ht, w["ts"].astype("int64").to_numpy(), side="right")
n = b - a
w["n_hr"] = n; w["hr"] = np.where(n > 0, (cs[b] - cs[a]) / np.maximum(n, 1), np.nan)
w = w[(w["n_hr"] >= np.maximum(1, w["since_prev_s"] / 120))].copy()
w["local"] = w["ts"].dt.tz_convert("Asia/Jerusalem"); w["hour"] = w["local"].dt.hour; w["day"] = w["local"].dt.strftime("%Y-%m-%d")
w.to_parquet(data / "dataset/walk_intervals.parquet")
print(len(w), "walking intervals on", w["day"].nunique(), "days; minutes:", int(w["since_prev_s"].sum() / 60))
print("rate quantiles:", w["rate"].quantile([.1, .5, .9]).round(0).tolist())
w["rbin"] = pd.cut(w["rate"], [10, 30, 50, 70, 90, 105, 115, 125, 160])
print(w.groupby("rbin", observed=True)["hr"].agg(["count", "median", lambda x: x.quantile(.25), lambda x: x.quantile(.75)]).round(1).to_string())

# --- Part 2: the daily state ---
import lightgbm as lgb
from scipy.stats import spearmanr
from scipy.stats import spearmanr
w = pd.read_parquet(data / "dataset/walk_intervals.parquet").sort_values("ts").reset_index(drop=True)
# Walking-HR shape: step rate + hour, out of fold by month (so a day's own walks don't set its baseline).
w["month"] = w["local"].dt.strftime("%Y-%m")
X = w[["rate", "hour", "since_prev_s"]]
w["pred"] = np.nan
for m in w["month"].unique():
    tr = w["month"] != m
    mdl = lgb.LGBMRegressor(n_estimators=200, learning_rate=0.05, num_leaves=15, min_child_samples=100, monotone_constraints=[1, 0, 0], verbose=-1).fit(X[tr], w.loc[tr, "hr"])
    w.loc[~tr, "pred"] = mdl.predict(X[~tr])
w["res"] = w["hr"] - w["pred"]
print("walking HR: sd", w["hr"].std().round(1), "| residual sd", w["res"].std().round(1))
t_days = (w["ts"] - w["ts"].iloc[0]).dt.total_seconds().to_numpy() / 86400
y = w["res"].to_numpy(); wt = np.clip(w["since_prev_s"].to_numpy() / 60, 1, 10)  # longer stretches = less noise

def kalman(q, r, upto=None):
    """Random-walk level per day; returns the level before each walk (one-step forecast) and after."""
    x, P, tl = 0.0, 25.0, t_days[0]
    before, after = np.zeros(len(y)), np.zeros(len(y))
    for i in range(len(y)):
        P += q * max(t_days[i] - tl, 0); tl = t_days[i]
        before[i] = x
        R = r / wt[i]; K = P / (P + R); x += K * (y[i] - x); P *= (1 - K)
        after[i] = x
    return before, after

best = None
for q in [2, 8, 32, 128, 512, 2048]:
    for r in [5, 15, 50, 150, 400]:
        b, _ = kalman(q, r)
        v = np.mean(np.abs(y - b)[len(y) // 10:])
        if best is None or v < best[0]: best = (v, q, r)
print("Kalman (tuned on forecasting the next walk): q/day %.1f, r %.0f, MAE %.2f vs %.2f with no state" % (best[1], best[2], best[0], np.mean(np.abs(y)[len(y) // 10:])))
_, after = kalman(best[1], best[2])
lvl = pd.Series(after, index=w["ts"])
# The walking state just before each run started (only walks before it).
off = pd.read_parquet(data / "dataset/offsets.parquet")
acts = pd.read_csv(data / "dataset/activities.csv"); acts["s"] = pd.to_datetime(acts["startMillis"], unit="ms", utc=True)
off = off.merge(acts[["externalId", "s"]], left_on="run", right_on="externalId")
ts = w["ts"].astype("int64").to_numpy()
i = np.searchsorted(ts, off["s"].astype("int64").to_numpy()) - 1
off["walk_state"] = np.where(i >= 0, after[np.maximum(i, 0)], np.nan)
off["hours_since_walk"] = (off["s"].astype("int64").to_numpy() - ts[np.maximum(i, 0)]) / 3.6e12
# Same-day plain mean of walking residuals before the run (no filter), for comparison.
w["day"] = w["local"].dt.strftime("%Y-%m-%d")
def sameday(r):
    m = (w["day"] == r.s.tz_convert("Asia/Jerusalem").strftime("%Y-%m-%d")) & (w["ts"] < r.s)
    return w.loc[m, "res"].mean() if m.sum() >= 3 else np.nan
off["walk_sameday"] = [sameday(r) for r in off.itertuples()]
rng = np.random.default_rng(0)
for col in ["walk_state", "walk_sameday"]:
    x = off[[col, "offset"]].dropna()
    rho = spearmanr(x[col], x["offset"]).statistic
    bs = [spearmanr(x[col].iloc[k], x["offset"].iloc[k]).statistic for k in (rng.integers(0, len(x), len(x)) for _ in range(2000))]
    print(f"{col}: {len(x)} runs, rho with the run's offset {rho:+.2f} [{np.percentile(bs, 2.5):+.2f}, {np.percentile(bs, 97.5):+.2f}]")
off[["run", "walk_state", "walk_sameday", "hours_since_walk"]].to_parquet(data / "dataset/walk_state.parquet")
