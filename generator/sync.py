"""
Writes an as-of snapshot into the ERP database and drops the daily
timekeeping CSV files, exactly like the real source systems would.

ERP tables are upserted: new rows are inserted, rows whose content changed are
updated (with a new updated_at), unchanged rows are left alone. Running the
same as-of twice changes nothing; moving as-of forward changes only what
"happened" in between. That makes the warehouse's incremental loads testable.
"""
from __future__ import annotations

import csv
import os
from datetime import date, timedelta
from pathlib import Path

import psycopg

from . import config as C
from .materialize import PRIMARY_KEYS, TABLE_ORDER, TIME_COLUMNS, erp_issues_visible, erp_snapshot, timekeeping_export
from .world import World

ROOT = Path(__file__).resolve().parents[1]
ERP_DSN = os.getenv("ERP_DSN", "postgresql://keystone:keystone@localhost:5433/erp")
LANDING = Path(os.getenv("LANDING_DIR", ROOT / "data" / "landing" / "timekeeping"))
ANSWER_KEY = ROOT / "data" / "answer_key" / "injected_issues.csv"


def connect() -> psycopg.Connection:
    return psycopg.connect(ERP_DSN)


def init_schema(conn: psycopg.Connection) -> None:
    conn.execute((ROOT / "source_erp" / "schema.sql").read_text())
    conn.commit()


def get_state(conn: psycopg.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM sim.state WHERE key = %s", (key,)).fetchone()
    return row[0] if row else None


def set_state(conn: psycopg.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO sim.state (key, value) VALUES (%s, %s) "
                 "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", (key, value))


def upsert(conn: psycopg.Connection, table: str, cols: list[str], rows: list[tuple]) -> tuple[int, int]:
    """Insert new rows, update changed rows. Returns (inserted, updated)."""
    pk = PRIMARY_KEYS.get(table, [cols[0]])
    compare = [c for c in cols if c not in pk and c != "updated_at"]
    col_list = ", ".join(cols)
    with conn.cursor() as cur:
        cur.execute(f"CREATE TEMP TABLE stage_{table} (LIKE erp.{table}) ON COMMIT DROP")
        with cur.copy(f"COPY stage_{table} ({col_list}) FROM STDIN") as cp:
            for r in rows:
                cp.write_row(r)
        cur.execute(f"""
            INSERT INTO erp.{table} ({col_list})
            SELECT {col_list} FROM stage_{table}
            ON CONFLICT ({", ".join(pk)}) DO UPDATE
               SET {", ".join(f"{c} = EXCLUDED.{c}" for c in compare + ["updated_at"])}
             WHERE ({", ".join(f"erp.{table}.{c}" for c in compare)})
                   IS DISTINCT FROM ({", ".join(f"EXCLUDED.{c}" for c in compare)})
            RETURNING (xmax = 0) AS inserted""")
        flags = [r[0] for r in cur.fetchall()]
    return sum(flags), len(flags) - sum(flags)


def write_timekeeping(w: World, after: date | None, as_of: date) -> tuple[int, int]:
    """Write one CSV per day with exported entries for days in (after, as_of]. Returns (files, rows)."""
    files, _ = timekeeping_export(w)
    n_files = n_rows = 0
    for day in sorted(files):
        if day > as_of or (after is not None and day <= after):
            continue
        path = LANDING / f"{day:%Y}" / f"{day:%m}" / f"time_entries_{day:%Y%m%d}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=TIME_COLUMNS)
            wr.writeheader()
            for r in files[day]:
                wr.writerow(dict(r, work_date=r["work_date"].isoformat(),
                                 submitted_at=r["submitted_at"].isoformat(sep=" ")))
        n_files += 1
        n_rows += len(files[day])
    return n_files, n_rows


def write_answer_key(w: World, as_of: date) -> int:
    """Every injected problem visible as of the date. Step 3's checks must find all of them."""
    _, time_issues = timekeeping_export(w)
    rows = erp_issues_visible(w, as_of) + [i for i in time_issues if i["visible_on"] <= as_of]
    ANSWER_KEY.parent.mkdir(parents=True, exist_ok=True)
    with ANSWER_KEY.open("w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=["issue", "table", "key", "visible_on", "detail"])
        wr.writeheader()
        wr.writerows(rows)
    return len(rows)


def sync(w: World, as_of: date, conn: psycopg.Connection) -> dict:
    last = get_state(conn, "as_of")
    last_date = date.fromisoformat(last) if last else None
    if last_date and as_of < last_date:
        raise SystemExit(f"Time only moves forward: source is already at {last_date}, asked for {as_of}. "
                         "Use 'reset' to start over.")
    report = {"from": last_date, "to": as_of, "tables": {}}
    snapshot = erp_snapshot(w, as_of)
    for table in TABLE_ORDER:
        cols, rows = snapshot[table]
        ins, upd = upsert(conn, table, cols, rows)
        report["tables"][table] = {"rows": len(rows), "inserted": ins, "updated": upd}
    set_state(conn, "as_of", as_of.isoformat())
    conn.commit()
    report["files"], report["file_rows"] = write_timekeeping(w, last_date, as_of)
    report["issues_visible"] = write_answer_key(w, as_of)
    return report


def reset(conn: psycopg.Connection) -> None:
    conn.execute("DROP SCHEMA IF EXISTS erp CASCADE; DROP SCHEMA IF EXISTS sim CASCADE;")
    conn.commit()
    if LANDING.exists():
        for p in sorted(LANDING.rglob("*"), reverse=True):
            p.unlink() if p.is_file() else p.rmdir()
    if ANSWER_KEY.exists():
        ANSWER_KEY.unlink()


def next_day(d: date) -> date:
    return d + timedelta(days=1)
