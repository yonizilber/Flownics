"""The watch's all-day (monitoring) files from the Garmin account export, as two tables.

Reads <data>/garmin-export/uploaded/*.fit (the export's UploadedFiles, unzipped) and
<data>/garmin-export/file_types.csv (file -> FIT file type). Writes:
  <data>/dataset/allday_hr.parquet     ts (UTC), hr — about one reading a minute
  <data>/dataset/allday_steps.parquet  ts, type (walking/running/…), steps — steps since the previous
                                       update of the same type (the watch keeps a running total per
                                       type that restarts each local day; its daily sums are checked
                                       against Garmin's daily step totals, printed at the end)
Times in the files are full timestamps or 16-bit offsets from the last full one (timestamp_16).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import fitdecode
import pandas as pd

FIT_EPOCH = 631065600


def read(path: Path):
    hr, cyc = [], []
    last = None
    with fitdecode.FitReader(str(path)) as fr:
        for m in fr:
            if not isinstance(m, fitdecode.FitDataMessage) or m.name != "monitoring":
                continue
            ts = m.get_value("timestamp", fallback=None)
            if ts is not None:
                last = int(ts.timestamp()) - FIT_EPOCH
                t = last
            elif last is not None and m.has_field("timestamp_16"):
                t16 = m.get_value("timestamp_16")
                t = last + ((t16 - (last & 0xFFFF)) & 0xFFFF)
            else:
                continue
            h = m.get_value("heart_rate", fallback=None)
            if h:
                hr.append((t + FIT_EPOCH, h))
            a = m.get_value("activity_type", fallback=None)
            # The running total comes as "steps" (when the FIT subfield resolves) or as "cycles",
            # which for walking and running are strides: half the steps.
            if a is not None and m.has_field("steps") and m.get_value("steps") is not None:
                cyc.append((t + FIT_EPOCH, str(a), float(m.get_value("steps"))))
            elif a is not None and m.get_value("cycles", fallback=None) is not None:
                cyc.append((t + FIT_EPOCH, str(a), 2 * float(m.get_value("cycles"))))
    return hr, cyc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    ex = args.data / "garmin-export"
    types = pd.read_csv(ex / "file_types.csv")
    files = types.loc[types["type"] == "monitoring_b", "file"]
    hr, cyc, bad = [], [], 0
    for f in files:
        try:
            h, c = read(ex / "uploaded" / f)
        except Exception:
            bad += 1
            continue
        hr += h
        cyc += c
    h = pd.DataFrame(hr, columns=["ts", "hr"]).drop_duplicates("ts").sort_values("ts")
    h["ts"] = pd.to_datetime(h["ts"], unit="s", utc=True)
    c = pd.DataFrame(cyc, columns=["ts", "type", "total"]).drop_duplicates().sort_values(["type", "ts"])
    c["ts"] = pd.to_datetime(c["ts"], unit="s", utc=True)
    # Steps since the previous update of that type; a drop means the daily total restarted.
    d = c.groupby("type")["total"].diff()
    c["steps"] = d.where(d >= 0, c["total"]).fillna(c["total"])
    c["since_prev_s"] = c.groupby("type")["ts"].diff().dt.total_seconds()
    out = args.data / "dataset"
    h.to_parquet(out / "allday_hr.parquet")
    c.to_parquet(out / "allday_steps.parquet")
    print(f"{len(files)} files ({bad} unreadable): {len(h):,} HR readings {h['ts'].min()} – {h['ts'].max()}; {len(c):,} step updates")
    print(c.groupby("type")["steps"].agg(["count", "sum"]).to_string())
    # Check: the day's steps from these files against Garmin's own daily total (the latest fetch of each day).
    import json
    daily = {}
    for f in sorted((args.data / "phone" / "garmin_raw" / "DAILY_SUMMARIES").glob("*.json")):
        for x in json.loads(f.read_text()).get("data", []):
            v = ((x.get("movement") or {}).get("steps") or {}).get("value")
            if v is not None:
                daily[x["calendarDate"]] = v
    mine = c.assign(day=c["ts"].dt.tz_convert("Asia/Jerusalem").dt.strftime("%Y-%m-%d")).groupby("day")["steps"].sum()
    cmp = pd.DataFrame({"files": mine, "garmin": pd.Series(daily)}).dropna()
    cmp["diff_pct"] = 100 * (cmp["files"] - cmp["garmin"]) / cmp["garmin"].clip(lower=1)
    print(f"daily steps vs Garmin's daily total, {len(cmp)} days: median |diff| {cmp['diff_pct'].abs().median():.1f}%, "
          f"within 2%: {(cmp['diff_pct'].abs() <= 2).mean():.0%}, worst: {cmp['diff_pct'].abs().max():.0f}%")
    cmp.to_csv(out / "allday_steps_check.csv")


if __name__ == "__main__":
    main()
