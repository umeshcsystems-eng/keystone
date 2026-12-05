"""
Parity test: proves each SQL measure equals its definition.

For every measure, the SQL translation (run through the real query compiler)
is compared with an INDEPENDENT reference implementation: plain Python that
follows the DAX semantics declared in the catalog's `reference` block
(SUM, COUNTROWS, AVERAGE ignoring blanks, CALCULATE filters, DIVIDE returning
blank on zero). Both are evaluated for the grand total and grouped by every
dimension of the model, so a translation that is right in total but wrong per
group is still caught.

This is how a 170-measure DAX-to-SQL migration is made safe: each measure is
translated once, and parity proves it.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

import psycopg

from .catalog import Catalog
from .query import compile_query

# Classic translation mistakes, to demonstrate that parity catches them:
#   python -m semantic parity --break on_time_delivery_pct
CLASSIC_MISTAKES = {
    "on_time_delivery_pct":   "AVG(CASE WHEN is_on_time THEN 1 ELSE 0 END)",           # counts unknown as late
    "projected_margin_pct":   "AVG(projected_margin_amount / NULLIF(contract_value, 0))",  # average of ratios
    "utilization_pct":        "SUM(hours) FILTER (WHERE is_job_time) / NULLIF(SUM(hours), 0)",  # forgot to drop PTO
    "avg_days_late":          "SUM(days_late)::numeric / NULLIF(COUNT(*), 0)",          # blanks counted as zero
}


def _matches(row: dict, where: dict | None) -> bool:
    for col, cond in (where or {}).items():
        v = row[col]
        if isinstance(cond, dict):
            if "not" in cond and (v is None or v == cond["not"]):
                return False
            if cond.get("not_null") and v is None:
                return False
        elif v != cond:
            return False
    return True


def evaluate(ref: dict, rows: list[dict]):
    """DAX-style evaluation of a reference definition over a set of rows (one filter context)."""
    kind = ref["kind"]
    if kind == "ratio":
        num, den = evaluate(ref["numerator"], rows), evaluate(ref["denominator"], rows)
        return None if num is None or not den else Decimal(num) / Decimal(den)    # DIVIDE: blank on zero
    selected = [r for r in rows if _matches(r, ref.get("where"))]
    if kind == "count":
        return len(selected)
    values = [r[ref["column"]] for r in selected if r[ref["column"]] is not None]
    if kind == "sum":
        return sum(values, Decimal(0)) if values else None                        # SUM of nothing is blank
    if kind == "avg":
        return Decimal(sum(values)) / len(values) if values else None             # AVERAGE ignores blanks
    raise ValueError(f"unknown reference kind {kind}")


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    a, b = Decimal(a), Decimal(b)
    return abs(a - b) <= Decimal("1e-9") * max(Decimal(1), abs(b))


def run(conn: psycopg.Connection, cat: Catalog, broken: str | None = None) -> list[dict]:
    overrides = {broken: CLASSIC_MISTAKES[broken]} if broken else {}
    report = []
    for model in cat.models.values():
        measures = [m for m in cat.measures.values() if m.model == model.name]
        if not measures:
            continue
        cur = conn.execute(f"SELECT * FROM semantic.{model.name}")
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        conn.rollback()
        groupings = [None, *model.dimensions]
        stats = {m.name: {"measure": m.name, "model": model.name, "groupings": 0, "groups": 0,
                          "mismatches": 0, "example": ""} for m in measures}
        for dim in groupings:
            groups = defaultdict(list)
            for r in rows:
                groups[r[dim] if dim else "__total__"].append(r)
            sql, params, _ = compile_query(cat, [m.name for m in measures], by=[dim] if dim else [],
                                           limit=10**6, sql_overrides=overrides)
            sql = sql.rsplit("\nLIMIT", 1)[0]                         # parity needs every group
            got = conn.execute(sql, params).fetchall()
            conn.rollback()
            sql_by_group = {(r[0] if dim else "__total__"): r[(1 if dim else 0):] for r in got}
            for i, m in enumerate(measures):
                s = stats[m.name]
                s["groupings"] += 1
                for key, grp_rows in groups.items():
                    s["groups"] += 1
                    expected = evaluate(m.reference, grp_rows)
                    actual = sql_by_group.get(key, (None,) * len(measures))[i]
                    if not _same(actual, expected):
                        s["mismatches"] += 1
                        if not s["example"]:
                            s["example"] = f"by {dim or 'total'} = {key}: sql {actual} vs reference {expected}"
        report.extend(stats.values())
    return report


def print_report(report: list[dict]) -> None:
    print(f"\n  {'':4}  {'measure':<26}{'model':<16}{'groupings':>10}{'groups':>9}{'mismatches':>12}")
    for r in report:
        ok = "PASS" if r["mismatches"] == 0 else "FAIL"
        print(f"  {ok}  {r['measure']:<26}{r['model']:<16}{r['groupings']:>10}{r['groups']:>9,}{r['mismatches']:>12,}")
        if r["example"]:
            print(f"        first mismatch: {r['example'][:110]}")
    failed = sum(r["mismatches"] > 0 for r in report)
    total_groups = sum(r["groups"] for r in report)
    print(f"\n  {len(report) - failed} of {len(report)} measures match their reference in all "
          f"{total_groups:,} groups compared\n" if not failed else
          f"\n  {failed} measure(s) FAILED parity\n")
