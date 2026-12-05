"""
Data quality: automated tests on the warehouse, and proof that the pipeline
catches every problem planted in the source.

Every check is one SQL query that returns the KEYS OF FAILING ROWS (zero rows
= pass). That one convention covers every kind of test:

  unique / not_null / relationship / accepted_values   classic schema tests
  reconciliation   numbers that must agree across layers (raw, staging, marts)
  range            values that must be plausible
  monitor          known source problems the pipeline handles; reported as
                   warnings with counts, never failures

`verify()` compares what the detectors find with data/answer_key (the list of
problems the simulator planted) and reports precision and recall per problem.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import psycopg

ANSWER_KEY = Path(__file__).resolve().parents[1] / "data" / "answer_key" / "injected_issues.csv"


@dataclass
class Check:
    name: str
    category: str
    sql: str
    severity: str = "error"


def unique(table: str, cols: str) -> Check:
    return Check(f"{table}.{cols} is unique", "unique",
                 f"SELECT concat_ws('|', {cols}) FROM {table} GROUP BY {cols} HAVING count(*) > 1")


def not_null(table: str, col: str, key: str) -> Check:
    return Check(f"{table}.{col} not null", "not_null", f"SELECT {key}::text FROM {table} WHERE {col} IS NULL")


def relationship(child: str, col: str, parent: str, parent_col: str, key: str) -> Check:
    return Check(f"{child}.{col} -> {parent}", "relationship",
                 f"SELECT c.{key}::text FROM {child} c LEFT JOIN {parent} p ON p.{parent_col} = c.{col} "
                 f"WHERE c.{col} IS NOT NULL AND p.{parent_col} IS NULL")


def accepted(table: str, col: str, values: list[str], key: str) -> Check:
    vals = ", ".join(f"'{v}'" for v in values)
    return Check(f"{table}.{col} accepted values", "accepted_values",
                 f"SELECT {key}::text FROM {table} WHERE {col} NOT IN ({vals})")


def reconcile(name: str, left_sql: str, right_sql: str) -> Check:
    return Check(name, "reconciliation",
                 f"SELECT 'left=' || l.v || ' right=' || r.v FROM ({left_sql}) l(v), ({right_sql}) r(v) "
                 f"WHERE l.v IS DISTINCT FROM r.v")


CHECKS: list[Check] = [
    # keys
    unique("marts.dim_job", "job_number"),
    unique("marts.dim_customer", "customer_id"),
    unique("marts.fct_labor_hours", "entry_id"),
    unique("marts.fct_po_lines", "po_line_id"),
    unique("marts.fct_job_financials_monthly", "job_id, period_end"),
    not_null("marts.fct_labor_hours", "labor_cost", "entry_id"),
    not_null("marts.fct_labor_hours", "employee_id", "entry_id"),
    not_null("marts.dim_job", "master_customer_id", "job_id"),
    not_null("marts.fct_po_lines", "line_value", "po_line_id"),
    # relationships (every fact row points at a real dimension row)
    relationship("marts.fct_labor_hours", "job_id", "marts.dim_job", "job_id", "entry_id"),
    relationship("marts.fct_labor_hours", "employee_id", "marts.dim_employee", "employee_id", "entry_id"),
    relationship("marts.fct_po_lines", "job_id", "marts.dim_job", "job_id", "po_line_id"),
    relationship("marts.fct_po_lines", "vendor_id", "marts.dim_vendor", "vendor_id", "po_line_id"),
    relationship("marts.fct_po_lines", "item_id", "marts.dim_item", "item_id", "po_line_id"),
    relationship("marts.fct_invoices", "job_id", "marts.dim_job", "job_id", "invoice_id"),
    relationship("marts.dim_job", "customer_id", "marts.dim_customer", "customer_id", "job_id"),
    # accepted values
    accepted("marts.dim_job", "status", ["active", "shipped", "closed"], "job_id"),
    accepted("marts.fct_labor_hours", "labor_category",
             ["engineering", "build", "project management", "service", "overhead", "paid time off"], "entry_id"),
    # reconciliations across layers
    reconcile("staging jobs = raw distinct jobs",
              "SELECT count(*) FROM staging.stg_jobs", "SELECT count(DISTINCT job_id) FROM raw.erp_jobs"),
    reconcile("staging PO lines = raw distinct PO lines",
              "SELECT count(*) FROM staging.stg_po_lines", "SELECT count(DISTINCT po_line_id) FROM raw.erp_po_lines"),
    reconcile("staging time entries = raw distinct entries",
              "SELECT count(*) FROM staging.stg_time_entries",
              "SELECT count(DISTINCT entry_id) FROM raw.timekeeping_entries"),
    reconcile("fact labor hours = valid staging hours",
              "SELECT sum(hours) FROM marts.fct_labor_hours",
              "SELECT sum(hours) FROM staging.stg_time_entries WHERE is_valid"),
    reconcile("one milestone snapshot row per job",
              "SELECT count(*) FROM marts.fct_job_milestones", "SELECT count(*) FROM marts.dim_job"),
    reconcile("fact PO lines = staging PO lines",
              "SELECT count(*) FROM marts.fct_po_lines", "SELECT count(*) FROM staging.stg_po_lines"),
    # plausible ranges
    Check("labor cost is not negative", "range", "SELECT entry_id::text FROM marts.fct_labor_hours WHERE labor_cost < 0"),
    Check("percent complete within 0-1", "range",
          "SELECT job_number || '@' || period_end FROM marts.fct_job_financials_monthly "
          "WHERE percent_complete NOT BETWEEN 0 AND 1"),
    Check("lead time not negative", "range",
          "SELECT po_line_id::text FROM marts.fct_po_lines WHERE lead_time_days < 0"),
    # monitors: known source problems, handled by the pipeline, counted every run
    Check("time entries quarantined", "monitor",
          "SELECT entry_id::text FROM staging.quarantine_time_entries", "warn"),
    Check("PO lines received before ordered", "monitor",
          "SELECT po_line_id::text FROM marts.fct_po_lines WHERE flag_received_before_order", "warn"),
    Check("PO lines missing promised date", "monitor",
          "SELECT po_line_id::text FROM marts.fct_po_lines WHERE flag_missing_promised_date", "warn"),
    Check("items missing unit cost", "monitor",
          "SELECT item_id::text FROM marts.dim_item WHERE unit_cost_missing", "warn"),
    Check("duplicate customer records", "monitor",
          "SELECT customer_id::text FROM marts.dim_customer WHERE is_duplicate_record", "warn"),
]


def run(wh: psycopg.Connection) -> list[dict]:
    results = []
    for c in CHECKS:
        keys = [r[0] for r in wh.execute(c.sql).fetchall()]
        status = "pass" if not keys else ("fail" if c.severity == "error" else "warn")
        results.append({"check": c.name, "category": c.category, "severity": c.severity,
                        "status": status, "rows": len(keys), "sample": ", ".join(map(str, keys[:5]))})
    with wh.cursor() as cur:
        cur.executemany("INSERT INTO ops.dq_results (check_name, category, severity, status, failing_rows, sample) "
                        "VALUES (%s, %s, %s, %s, %s, %s)",
                        [(r["check"], r["category"], r["severity"], r["status"], r["rows"], r["sample"])
                         for r in results])
    wh.commit()
    return results


# One detector per planted problem type. Each returns the keys it flags, in the
# same form as the answer key's "key" column.
DETECTORS = {
    "time_duplicate_row":       "SELECT DISTINCT entry_id FROM raw.timekeeping_entries "
                                "GROUP BY entry_id, submitted_at, hours HAVING count(*) > 1",
    "time_late_correction":     "SELECT entry_id FROM raw.timekeeping_entries "
                                "GROUP BY entry_id HAVING count(DISTINCT submitted_at) > 1",
    "time_job_format_noise":    "SELECT DISTINCT entry_id FROM raw.timekeeping_entries "
                                "WHERE job_number <> '' AND job_number <> upper(trim(job_number))",
    "time_unknown_job":         "SELECT entry_id::text FROM staging.stg_time_entries WHERE flag_unknown_job",
    "time_hours_out_of_range":  "SELECT DISTINCT entry_id FROM raw.timekeeping_entries "
                                "WHERE hours::numeric <= 0 OR hours::numeric > 16",
    "time_after_termination":   "SELECT entry_id::text FROM staging.stg_time_entries WHERE flag_after_termination",
    "po_received_before_order": "SELECT po_line_id::text FROM marts.fct_po_lines WHERE flag_received_before_order",
    "po_missing_promised_date": "SELECT po_line_id::text FROM marts.fct_po_lines WHERE flag_missing_promised_date",
    "item_missing_unit_cost":   "SELECT item_id::text FROM marts.dim_item WHERE unit_cost_missing",
    "customer_duplicate_names": "SELECT customer_id::text FROM marts.dim_customer WHERE is_duplicate_record",
}


def verify(wh: psycopg.Connection, answer_key: Path = ANSWER_KEY) -> list[dict]:
    """Precision and recall of each detector against the simulator's answer key."""
    planted: dict[str, set[str]] = defaultdict(set)
    with answer_key.open(newline="") as fh:
        for row in csv.DictReader(fh):
            planted[row["issue"]].add(str(row["key"]))
    out = []
    for issue, sql in DETECTORS.items():
        found = {str(r[0]) for r in wh.execute(sql).fetchall()}
        truth = planted.get(issue, set())
        tp = len(found & truth)
        out.append({"issue": issue, "planted": len(truth), "found": len(found), "caught": tp,
                    "missed": len(truth - found), "false_alarms": len(found - truth),
                    "recall": tp / len(truth) if truth else 1.0,
                    "precision": tp / len(found) if found else 1.0})
    return out


def print_results(results: list[dict]) -> None:
    icon = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}
    print(f"\n  {'':4}  {'category':<16}{'check':<58}{'rows':>6}  sample")
    for r in results:
        print(f"  {icon[r['status']]}  {r['category']:<16}{r['check']:<58}{r['rows']:>6}  {r['sample'][:40]}")
    c = {s: sum(r["status"] == s for r in results) for s in ("pass", "warn", "fail")}
    print(f"\n  {c['pass']} pass, {c['warn']} warn (monitors), {c['fail']} fail\n")


def print_verify(rows: list[dict]) -> None:
    print(f"\n  {'planted problem':<28}{'planted':>8}{'found':>7}{'caught':>8}{'missed':>8}{'false':>7}"
          f"{'recall':>8}{'precision':>11}")
    for r in rows:
        print(f"  {r['issue']:<28}{r['planted']:>8}{r['found']:>7}{r['caught']:>8}{r['missed']:>8}"
              f"{r['false_alarms']:>7}{r['recall']:>8.0%}{r['precision']:>11.0%}")
    planted = sum(r["planted"] for r in rows)
    caught = sum(r["caught"] for r in rows)
    false = sum(r["false_alarms"] for r in rows)
    print(f"\n  Overall: caught {caught:,} of {planted:,} planted problems, {false} false alarms\n")
