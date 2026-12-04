"""
Timekeeping loader: loads each daily CSV file into raw.timekeeping_entries once.

Files are different from database tables, so the pattern is different:
  ERP   -> watermark ("copy rows changed since time T")
  files -> manifest  ("load every file not yet in ops.loaded_files")

For each new file, in ONE transaction: insert all its rows (keeping file name
and line number for lineage), add it to the manifest with its SHA-256
checksum, and mark the run succeeded.

Rules:
  - A file already in the manifest with the same checksum is skipped.
  - A file already loaded whose content CHANGED is refused: landed files must
    never change. Someone has to look at it.
  - A file whose header doesn't match the expected columns is refused, so a
    format change at the source can't silently shift data into wrong columns.
"""
from __future__ import annotations

import csv
import hashlib
import os
from datetime import date
from pathlib import Path

import psycopg

from . import runlog

ROOT = Path(__file__).resolve().parents[1]
LANDING = Path(os.getenv("LANDING_DIR", ROOT / "data" / "landing" / "timekeeping"))
COLUMNS = ["entry_id", "employee_id", "work_date", "job_number", "labor_code", "hours", "submitted_at"]


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def file_date_of(path: Path) -> date:
    stamp = path.stem.rsplit("_", 1)[-1]          # time_entries_20261124 -> 20261124
    return date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8]))


def load_file(wh: psycopg.Connection, path: Path, name: str, checksum: str) -> int:
    run_id = runlog.start(wh, "timekeeping", name)
    try:
        with path.open(newline="", encoding="utf-8") as fh:
            reader = csv.reader(fh)
            header = next(reader, None)
            if header != COLUMNS:
                raise ValueError(f"unexpected header {header}")
            rows = [(*r, name, line, run_id) for line, r in enumerate(reader, start=2)]
        with wh.transaction():
            with wh.cursor().copy(
                    f"COPY raw.timekeeping_entries ({', '.join(COLUMNS)}, _file_name, _line_number, _run_id) "
                    "FROM STDIN") as cp:
                for r in rows:
                    cp.write_row(r)
            wh.execute("INSERT INTO ops.loaded_files (file_name, file_date, sha256, rows_loaded, run_id) "
                       "VALUES (%s, %s, %s, %s, %s)", (name, file_date_of(path), checksum, len(rows), run_id))
            runlog.succeed(wh, run_id, len(rows), commit=False)
        return len(rows)
    except Exception as exc:
        wh.rollback()
        runlog.fail(wh, run_id, exc)
        raise


def load_all() -> dict:
    from . import db
    files = sorted(LANDING.rglob("*.csv"))
    summary = {"found": len(files), "loaded": 0, "skipped": 0, "rows": 0, "failed": []}
    with db.warehouse() as wh:
        manifest = dict(wh.execute("SELECT file_name, sha256 FROM ops.loaded_files").fetchall())
        for path in files:
            name = path.relative_to(LANDING).as_posix()
            checksum = sha256_of(path)
            if name in manifest:
                if manifest[name] == checksum:
                    summary["skipped"] += 1
                    continue
                run_id = runlog.start(wh, "timekeeping", name)
                runlog.fail(wh, run_id, ValueError("file changed after it was loaded; refusing to reload"))
                summary["failed"].append(f"{name} (changed after load)")
                continue
            try:
                summary["rows"] += load_file(wh, path, name, checksum)
                summary["loaded"] += 1
            except Exception as exc:
                summary["failed"].append(f"{name} ({str(exc).splitlines()[0]})")
    return summary


def print_summary(s: dict) -> None:
    print(f"\n  Files in landing folder: {s['found']:,}")
    print(f"  Loaded now:              {s['loaded']:,}  ({s['rows']:,} rows)")
    print(f"  Already loaded, skipped: {s['skipped']:,}")
    print(f"  Failed:                  {len(s['failed'])}")
    for f in s["failed"][:10]:
        print(f"    - {f}")
    print()