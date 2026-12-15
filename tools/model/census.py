"""Census of every field in the training data, so no feature is missed.

Walks the data folder (never the repo: the data is personal and stays out of git) and lists every
field of every source, with how often it is there and over which months:

- FIT files (originals from the Garmin export, and those pulled from the phone), read with fitdecode:
  every message, every field, known or unknown, developer fields included.
- JSON (the Garmin account export, and the raw Garmin API answers the phone keeps): every key path,
  with lists flattened as "[]".

Nothing is dropped: an unreadable file is listed as such. Output, in <data>/census/:
  census_fit.csv, census_json.csv   one row per field, with counts, types, months, an example
  feature_catalog.csv               one row per field, with a "decision" column to fill (use/derive/
                                    leaky/irrelevant) and a suggestion with its reason
  census.html                       a self-contained report with captioned charts

Usage: python census.py [--data ~/flownics-data]
"""
from __future__ import annotations

import argparse
import base64
import collections
import csv
import datetime as dt
import html
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import fitdecode

# ---------------------------------------------------------------------------------------------------
# Field statistics


@dataclass
class FieldStat:
    source: str
    kind: str  # "fit" or "json"
    group: str  # FIT message name, or JSON file family
    path: str  # FIT field name, or JSON key path
    files: set = field(default_factory=set)
    seen: int = 0
    present: int = 0  # not null / not empty
    types: collections.Counter = field(default_factory=collections.Counter)
    months: collections.Counter = field(default_factory=collections.Counter)
    units: str = ""
    example: str = ""
    developer: bool = False

    def add(self, value, file: str, month: str | None):
        self.files.add(file)
        self.seen += 1
        empty = value is None or value == "" or value == [] or value == {}
        if not empty:
            self.present += 1
            if not self.example:
                self.example = short(value)
        self.types[type(value).__name__] += 1
        if month:
            self.months[month] += 1

    def row(self):
        months = sorted(self.months)
        return {
            "source": self.source, "kind": self.kind, "group": self.group, "path": self.path,
            "files": len(self.files), "seen": self.seen, "present": self.present,
            "present_pct": round(100 * self.present / self.seen, 1) if self.seen else 0,
            "types": ";".join(f"{t}:{n}" for t, n in self.types.most_common()),
            "first_month": months[0] if months else "", "last_month": months[-1] if months else "",
            "months": len(months), "units": self.units, "developer": self.developer, "example": self.example,
        }


def short(v, n=80) -> str:
    s = json.dumps(v, ensure_ascii=False, default=str) if not isinstance(v, str) else v
    return s if len(s) <= n else s[: n - 1] + "…"


class Census:
    def __init__(self):
        self.stats: dict[tuple, FieldStat] = {}
        self.unreadable: list[tuple[str, str]] = []
        self.files = collections.Counter()

    def stat(self, source, group, path, kind="json") -> FieldStat:
        key = (source, kind, group, path)
        if key not in self.stats:
            self.stats[key] = FieldStat(source, kind, group, path)
        return self.stats[key]


# ---------------------------------------------------------------------------------------------------
# FIT


FIT_EPOCH = dt.datetime(1989, 12, 31, tzinfo=dt.timezone.utc)


def month_of(value) -> str | None:
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m")
    return None


def census_fit(census: Census, name: str, data: bytes, source: str):
    census.files[source] += 1
    month = None
    try:
        with fitdecode.FitReader(io.BytesIO(data), check_crc=fitdecode.CrcCheck.WARN, keep_raw_chunks=False) as fit:
            for frame in fit:
                if not isinstance(frame, fitdecode.FitDataMessage):
                    continue
                msg = frame.name or f"unknown_{frame.global_mesg_num}"
                # The file's month: from file_id.time_created, else the first timestamp seen.
                for f in frame.fields:
                    if month is None and f.name in ("time_created", "timestamp") and isinstance(f.value, dt.datetime):
                        month = month_of(f.value)
                for f in frame.fields:
                    fname = f.name if f.name and not f.name.startswith("unknown") else f"unknown_{f.def_num}"
                    developer = isinstance(f, fitdecode.types.FieldData) and getattr(f.field_def, "is_dev", False)
                    s = census.stat(source, msg, fname, "fit")
                    s.developer = s.developer or bool(developer)
                    if not s.units and f.units:
                        s.units = str(f.units)
                    s.add(f.value, name, month)
    except Exception as e:  # listed, never skipped silently
        census.unreadable.append((name, f"{type(e).__name__}: {e}"))


# ---------------------------------------------------------------------------------------------------
# JSON

DATE_KEYS = ("calendarDate", "startTimeLocal", "startTimeGMT", "date", "summaryDate", "timestampLocal")


def family(path: str) -> str:
    """Files of one kind share a family: the name without dates, numbers and ids."""
    name = Path(path).name
    name = re.sub(r"\d{4}-\d{2}-\d{2}", "DATE", name)
    name = re.sub(r"\d+", "N", name)
    parent = Path(path).parent.name
    return f"{parent}/{name}" if parent else name


def find_month(obj) -> str | None:
    if isinstance(obj, dict):
        for k in DATE_KEYS:
            v = obj.get(k)
            if isinstance(v, str) and re.match(r"\d{4}-\d{2}", v):
                return v[:7]
            if isinstance(v, (int, float)) and v > 1e12:  # epoch millis
                return dt.datetime.fromtimestamp(v / 1000, dt.timezone.utc).strftime("%Y-%m")
    return None


def walk(census: Census, source: str, group: str, file: str, obj, path: str, month: str | None):
    if isinstance(obj, dict):
        month = find_month(obj) or month
        for k, v in obj.items():
            walk(census, source, group, file, v, f"{path}.{k}" if path else k, month)
        if not obj:
            census.stat(source, group, path or "$").add(obj, file, month)
    elif isinstance(obj, list):
        if not obj:
            census.stat(source, group, path + "[]").add(None, file, month)
        for item in obj:
            # Records in a list carry their own dates.
            walk(census, source, group, file, item, path + "[]", find_month(item) or month)
    else:
        census.stat(source, group, path or "$").add(obj, file, month)


def census_json(census: Census, name: str, data: bytes, source: str, group: str | None = None):
    census.files[source] += 1
    try:
        obj = json.loads(data.decode("utf-8"))
    except Exception as e:
        census.unreadable.append((name, f"{type(e).__name__}: {e}"))
        return
    walk(census, source, group or family(name), name, obj, "", None)


# ---------------------------------------------------------------------------------------------------
# Walking the data folder, zips included


def visit(census: Census, name: str, data: bytes, source: str):
    low = name.lower()
    if low.endswith(".fit"):
        census_fit(census, name, data, source)
    elif low.endswith(".json"):
        census_json(census, name, data, source)
    elif low.endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist():
                    if not info.is_dir():
                        visit(census, f"{name}!{info.filename}", z.read(info), source)
        except zipfile.BadZipFile as e:
            census.unreadable.append((name, f"BadZipFile: {e}"))
    else:
        census.files[source + " (other, not read)"] += 1
        census.unreadable.append((name, "not FIT/JSON/zip: listed, not read"))


def run(root: Path) -> Census:
    census = Census()
    sources = {
        "garmin-export": root / "garmin-export",
        "phone-fit": root / "phone" / "fit",
        "phone-api": root / "phone" / "garmin_raw",
    }
    for source, folder in sources.items():
        if not folder.exists():
            continue
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                visit(census, str(p.relative_to(root)), p.read_bytes(), source)
    return census


# ---------------------------------------------------------------------------------------------------
# Catalog: a suggested decision per field, with its reason; the user decides

LEAKY = re.compile(
    r"(avg|average|max|min|total|elapsed|moving|training_effect|trainingEffect|aerobic|anaerobic|recovery|"
    r"lactate|performance_condition|calories|time_in_hr_zone|sweat|stamina|load)",
    re.I,
)


def suggest(s: FieldStat) -> tuple[str, str]:
    g, p = s.group.lower(), s.path.lower()
    if s.present == 0:
        return "irrelevant", "never has a value"
    if s.kind == "fit" and g in ("session", "lap", "split", "split_summary", "time_in_zone") and LEAKY.search(p):
        return "leaky", "a summary of the run itself: known only after it, cannot be an input"
    if g == "record":
        return "derive", "per-second series: summarised by the app's segment code (RunAnalysis)"
    if s.kind == "json" and any(k in p for k in ("sleep", "hrv", "bodybattery", "body_battery", "stress", "resting", "respiration", "spo2", "steps")):
        return "use", "state before the run (sleep, recovery, load of the day)"
    if any(k in p for k in ("serial", "product", "manufacturer", "software", "hardware", "uuid", "checksum")):
        return "irrelevant", "device or file identity"
    return "", "to review"


def write_outputs(census: Census, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    rows = [s.row() for s in census.stats.values()]
    for kind in ("fit", "json"):
        write_csv(out / f"census_{kind}.csv", [r for r in rows if r["kind"] == kind])
    catalog = []
    for s in census.stats.values():
        decision, reason = suggest(s)
        catalog.append({"source": s.source, "kind": s.kind, "group": s.group, "path": s.path, "present_pct": s.row()["present_pct"],
                        "months": len(s.months), "suggested": decision, "reason": reason, "decision": "", "note": ""})
    write_csv(out / "feature_catalog.csv", sorted(catalog, key=lambda r: (r["source"], r["group"], r["path"])))
    (out / "census.html").write_text(report(census, rows), encoding="utf-8")


def write_csv(path: Path, rows: list[dict]):
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def coverage_png(census: Census) -> str | None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    by_group = collections.defaultdict(collections.Counter)
    for s in census.stats.values():
        for m, n in s.months.items():
            by_group[f"{s.source}: {s.group}"][m] = max(by_group[f"{s.source}: {s.group}"][m], n)
    groups = sorted(by_group, key=lambda g: -sum(by_group[g].values()))[:30]
    months = sorted({m for g in groups for m in by_group[g]})
    if not groups or not months:
        return None
    grid = [[1 if by_group[g][m] else 0 for m in months] for g in groups]
    fig, ax = plt.subplots(figsize=(max(6, len(months) * 0.25), 0.3 * len(groups) + 1.5))
    ax.imshow(grid, aspect="auto", cmap="Greens", vmin=0, vmax=1)
    ax.set_yticks(range(len(groups)), groups, fontsize=7)
    ax.set_xticks(range(len(months)), months, rotation=90, fontsize=7)
    ax.set_title("Which data exists in which month (green = at least one record)", fontsize=9)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def report(census: Census, rows: list[dict]) -> str:
    png = coverage_png(census)
    by_group = collections.Counter((r["source"], r["group"]) for r in rows)
    parts = [
        "<!doctype html><meta charset='utf-8'><title>Data census</title>",
        "<style>body{font-family:sans-serif;margin:24px;max-width:1100px}table{border-collapse:collapse;font-size:12px}"
        "td,th{border:1px solid #ccc;padding:3px 6px;text-align:left}caption{text-align:left;font-size:12px;color:#444;padding:4px 0}</style>",
        "<h1>Data census</h1>",
        f"<p>Files read: {html.escape(str(dict(census.files)))}. Fields: {len(rows)}. Unreadable or skipped files: {len(census.unreadable)}.</p>",
    ]
    if png:
        parts.append(f"<figure><img src='data:image/png;base64,{png}'><figcaption>Coverage by month for the 30 largest "
                     "groups (FIT message types and JSON file families). Each row is a group, each column a month; a green "
                     "cell means at least one record of that group in that month. Gaps show months with no data of that kind.</figcaption></figure>")
    parts.append("<table><caption>Groups: how many distinct fields each FIT message type or JSON file family has.</caption>"
                 "<tr><th>source</th><th>group</th><th>fields</th></tr>")
    for (src, grp), n in sorted(by_group.items()):
        parts.append(f"<tr><td>{html.escape(src)}</td><td>{html.escape(grp)}</td><td>{n}</td></tr>")
    parts.append("</table>")
    if census.unreadable:
        parts.append("<h2>Unreadable or skipped</h2><table><tr><th>file</th><th>why</th></tr>")
        for f, why in census.unreadable[:500]:
            parts.append(f"<tr><td>{html.escape(f)}</td><td>{html.escape(why)}</td></tr>")
        parts.append("</table>")
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    census = run(args.data)
    write_outputs(census, args.data / "census")
    print(f"files: {dict(census.files)}; fields: {len(census.stats)}; unreadable: {len(census.unreadable)} -> {args.data / 'census'}")


if __name__ == "__main__":
    main()
