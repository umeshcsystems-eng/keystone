"""
Build the marts: refresh every materialized view, in dependency order, in ONE
transaction. Either all marts move to the new data together or none do, so a
report never mixes a fresh fact table with a stale dimension.

Add each new mart to MARTS (in the order it must be built) when its migration
is added.
"""
from __future__ import annotations

import time

import psycopg

from . import runlog

MARTS = [
    "dim_customer", "dim_employee", "dim_job", "dim_vendor", "dim_item",   # 007 dimensions
    "fct_labor_hours", "fct_po_lines", "fct_invoices",                     # 008 facts
    "fct_job_milestones", "fct_job_financials_monthly",                    # 009 snapshots
]


def build(wh: psycopg.Connection) -> list[dict]:
    run_id = runlog.start(wh, "build", "marts")
    results = []
    try:
        with wh.transaction():
            for mart in MARTS:
                t0 = time.time()
                wh.execute(f"REFRESH MATERIALIZED VIEW marts.{mart}")
                rows = wh.execute(f"SELECT count(*) FROM marts.{mart}").fetchone()[0]
                results.append({"mart": mart, "rows": rows, "seconds": time.time() - t0})
            runlog.succeed(wh, run_id, sum(r["rows"] for r in results), commit=False)
    except Exception as exc:
        wh.rollback()
        runlog.fail(wh, run_id, exc)
        raise
    return results


def build_all() -> list[dict]:
    from . import db
    with db.warehouse() as wh:
        return build(wh)


def print_results(results: list[dict]) -> None:
    print(f"\n  {'mart':<28}{'rows':>10}{'secs':>8}")
    for r in results:
        print(f"  {r['mart']:<28}{r['rows']:>10,}{r['seconds']:>8.2f}")
    print()
