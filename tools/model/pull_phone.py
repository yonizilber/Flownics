"""Copies the training data from the phone, read-only, into the data folder (never the repo).

Reads with `adb exec-out run-as` (the app's own files; nothing on the phone is written):
  - every FIT original the app keeps (files/fit/*.fit)      -> <data>/phone/fit/
  - the app database (with its -wal/-shm)                     -> <data>/phone/db/
  - every raw Garmin API answer, ungzipped, from that copy    -> <data>/phone/garmin_raw/<ENDPOINT>/<start>_<end>.json

Usage: python pull_phone.py [--data ~/flownics-data] [--adb adb] [--serial SERIAL]
"""
from __future__ import annotations

import argparse
import gzip
import sqlite3
import subprocess
from pathlib import Path

PKG = "com.yonizilber.flownics"


def adb(args: argparse.Namespace, *cmd: str) -> bytes:
    base = [args.adb] + (["-s", args.serial] if args.serial else [])
    return subprocess.run(base + list(cmd), check=True, capture_output=True).stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    ap.add_argument("--adb", default="adb")
    ap.add_argument("--serial", default=None)
    args = ap.parse_args()
    phone = args.data / "phone"

    fit_dir = phone / "fit"
    fit_dir.mkdir(parents=True, exist_ok=True)
    names = adb(args, "shell", "run-as", PKG, "ls", "files/fit").decode().split()
    for n in names:
        if n.endswith(".fit"):
            (fit_dir / n).write_bytes(adb(args, "exec-out", "run-as", PKG, "cat", f"files/fit/{n}"))

    db_dir = phone / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    for f in ("flownics.db", "flownics.db-wal", "flownics.db-shm"):
        (db_dir / f).write_bytes(adb(args, "exec-out", "run-as", PKG, "cat", f"databases/{f}"))

    raw_dir = phone / "garmin_raw"
    con = sqlite3.connect(db_dir / "flownics.db")
    count = 0
    index = ["endpoint,startDate,endDate,fetchedAtMillis"]
    for endpoint, start, end, fetched, blob in con.execute("SELECT endpoint, startDate, endDate, fetchedAtMillis, gzip FROM garmin_raw"):
        target = raw_dir / endpoint / f"{start}_{end}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(gzip.decompress(blob))
        index.append(f"{endpoint},{start},{end},{fetched}")
        count += 1
    # When each answer came: the app lets a later answer to the same request win, and so does the export.
    (raw_dir / "index.csv").write_text("\n".join(index) + "\n")
    print(f"FIT files: {sum(n.endswith('.fit') for n in names)}; raw Garmin answers: {count} -> {phone}")


if __name__ == "__main__":
    main()
