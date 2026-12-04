"""
ERP loader: copies changed rows from every ERP table into the raw layer.

For each table:
  1. Discover the source columns and primary key (so new source columns are
     picked up automatically: "schema drift").
  2. Read the table's watermark: the newest updated_at already copied.
  3. Extract rows with updated_at in (watermark - lookback, upper], where
     upper is the newest updated_at at the start of the run.
  4. Insert them into raw.erp_<table> as text. A unique key on
     (primary key, updated_at) means a row version is stored once, so the
     lookback overlap and reruns never create duplicates (idempotent).
  5. In ONE transaction: insert the rows, move the watermark to upper, and
     mark the run succeeded. Either all three happen or none do.

raw keeps every version of every row (append-only history). Staging (Step 3)
picks the latest version per key.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import psycopg

from . import runlog

TABLES = ["vendors", "customers", "employees", "items", "quotes", "jobs", "job_milestones",
          "bom_lines", "purchase_orders", "po_lines", "invoices", "job_forecasts"]

# Re-read the last hour on every run. A source transaction that commits late
# with a slightly older updated_at is still picked up; duplicates are ignored.
LOOKBACK = timedelta(hours=1)


def source_columns(erp: psycopg.Connection, table: str) -> tuple[list[str], list[str]]:
    cols = [r[0] for r in erp.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'erp' AND table_name = %s ORDER BY ordinal_position", (table,))]
    pk = [r[0] for r in erp.execute("""
        SELECT a.attname
        FROM pg_index i
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
        WHERE i.indrelid = %s::regclass AND i.indisprimary
        ORDER BY array_position(i.indkey, a.attnum)""", (f"erp.{table}",))]
    return cols, pk


def ensure_raw_table(wh: psycopg.Connection, table: str, cols: list[str], pk: list[str]) -> list[str]:
    """Create raw.erp_<table> if needed; add any new source columns. Returns columns added."""
    raw = f"erp_{table}"
    wh.execute(f"""
        CREATE TABLE IF NOT EXISTS raw.{raw} (
            {", ".join(f"{c} text" for c in cols)},
            _run_id        bigint      NOT NULL,
            _extracted_at  timestamptz NOT NULL DEFAULT now()
        )""")
    wh.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {raw}_version_uq "
               f"ON raw.{raw} ({', '.join(pk)}, updated_at)")
    existing = {r[0] for r in wh.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'raw' AND table_name = %s", (raw,))}
    added = [c for c in cols if c not in existing]
    for c in added:
        wh.execute(f"ALTER TABLE raw.{raw} ADD COLUMN {c} text")
    return added


def load_table(erp: psycopg.Connection, wh: psycopg.Connection, table: str) -> dict:
    cols, pk = source_columns(erp, table)
    added = ensure_raw_table(wh, table, cols, pk)
    wh.commit()

    watermark = runlog.get_watermark(wh, "erp", table)
    upper = erp.execute(f"SELECT max(updated_at) FROM erp.{table}").fetchone()[0]
    run_id = runlog.start(wh, "erp", table, watermark)

    try:
        if upper is None or (watermark is not None and upper <= watermark):
            runlog.succeed(wh, run_id, 0, watermark)
            return {"table": table, "rows": 0, "watermark": watermark, "added_columns": added}

        lower = watermark - LOOKBACK if watermark else datetime.min
        rows = erp.execute(
            f"SELECT {', '.join(f'{c}::text' for c in cols)} FROM erp.{table} "
            f"WHERE updated_at > %s AND updated_at <= %s ORDER BY updated_at",
            (lower, upper)).fetchall()
        erp.rollback()   # end the read-only transaction on the source promptly

        col_list = ", ".join(cols)
        with wh.transaction():
            wh.execute(f"CREATE TEMP TABLE stage ON COMMIT DROP AS "
                       f"SELECT {col_list} FROM raw.erp_{table} WITH NO DATA")
            with wh.cursor().copy(f"COPY stage ({col_list}) FROM STDIN") as cp:
                for r in rows:
                    cp.write_row(r)
            inserted = wh.execute(
                f"INSERT INTO raw.erp_{table} ({col_list}, _run_id) "
                f"SELECT {col_list}, %s FROM stage ON CONFLICT DO NOTHING", (run_id,)).rowcount
            runlog.set_watermark(wh, "erp", table, upper)
            runlog.succeed(wh, run_id, inserted, upper, commit=False)
        return {"table": table, "rows": inserted, "watermark": upper, "added_columns": added}
    except Exception as exc:
        wh.rollback()
        runlog.fail(wh, run_id, exc)
        raise


def load_all() -> list[dict]:
    from . import db
    results, failures = [], []
    with db.erp() as erp, db.warehouse() as wh:
        for table in TABLES:
            try:
                results.append(load_table(erp, wh, table))
            except Exception as exc:                  # one bad table must not stop the others
                failures.append(table)
                results.append({"table": table, "rows": None, "error": str(exc).splitlines()[0]})
    if failures:
        print_results(results)
        raise SystemExit(f"ERP load finished with failures: {', '.join(failures)}")
    return results


def print_results(results: list[dict]) -> None:
    print(f"\n  {'ERP table':<18}{'rows loaded':>12}   watermark")
    for r in results:
        if r.get("error"):
            print(f"  {r['table']:<18}{'FAILED':>12}   {r['error']}")
            continue
        wm = r["watermark"].strftime("%Y-%m-%d %H:%M") if r["watermark"] else "-"
        note = f"   (+ new columns: {', '.join(r['added_columns'])})" if r["added_columns"] else ""
        print(f"  {r['table']:<18}{r['rows']:>12,}   {wm}{note}")
    print()