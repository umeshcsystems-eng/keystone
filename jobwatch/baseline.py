"""
Step 8.1 · The baseline: plain SQL rules, no AI.

Lesson: always build the boring version first. An agent costs money, time and
risk; it has to beat this on the same exam, or you don't need it.

Four rules, each reading only the warehouse as it stands on the as-of date:

    cost         latest forecast EAC more than 5% above quoted cost
    engineering  design release more than 7 days late (or overdue and not released)
    parts        a critical part more than 7 days overdue, or received >10 days late
    build        build running more than 15% longer than planned
"""
from __future__ import annotations

from datetime import date

from loaders import db

RULES_SQL = """
WITH open_jobs AS (
    SELECT j.job_id, j.job_number, j.est_material_cost
    FROM marts.dim_job j
    WHERE j.po_received_date <= %(as_of)s AND j.actual_ship_date IS NULL
),
latest AS (           -- each job's most recent month-end forecast
    SELECT DISTINCT ON (f.job_id) f.*
    FROM marts.fct_job_financials_monthly f
    ORDER BY f.job_id, f.period_end DESC
),
open_parts AS (       -- critical PO lines still not received well after their promised date
    SELECT job_id, count(*) AS overdue_lines, max(%(as_of)s - promised_date) AS worst_overdue_days
    FROM marts.fct_po_lines
    WHERE is_critical_part AND NOT is_received AND promised_date < %(as_of)s - 7
    GROUP BY job_id
)
SELECT o.job_number,
       l.eac_cost, l.quoted_cost,
       (l.eac_cost - l.quoted_cost) / nullif(l.quoted_cost, 0)                      AS eac_vs_quote,
       l.eac_eng_build_hours - l.quoted_eng_build_hours                              AS extra_hours,
       l.material_cost_to_date + l.etc_material_cost - o.est_material_cost           AS extra_material,
       m.current_stage,
       m.design_release_actual IS NOT NULL                                           AS released,
       coalesce(m.design_release_actual, %(as_of)s) - m.design_release_planned        AS design_late_days,
       coalesce(p.overdue_lines, 0)                                                  AS overdue_critical_lines,
       p.worst_overdue_days,
       m.worst_critical_days_late,
       CASE WHEN m.build_start_actual IS NOT NULL
            THEN (coalesce(m.runoff_actual, %(as_of)s) - m.build_start_actual)::numeric
                 / nullif(m.runoff_planned - m.build_start_planned, 0) END           AS build_span_ratio
FROM open_jobs o
JOIN marts.fct_job_milestones m ON m.job_id = o.job_id
LEFT JOIN latest l ON l.job_id = o.job_id
LEFT JOIN open_parts p ON p.job_id = o.job_id
ORDER BY o.job_number
"""


def as_of_date() -> date:
    """The date the source systems are at (what 'today' means for the warehouse)."""
    with db.erp() as conn:
        row = conn.execute("SELECT value FROM sim.state WHERE key = 'as_of'").fetchone()
    if not row:
        raise SystemExit("The source systems aren't loaded yet: python -m generator run --as-of 2026-11-30")
    return date.fromisoformat(row[0])


def detect(as_of: date | None = None) -> dict:
    """Run the four rules. Returns {"as_of", "detector", "jobs": {job_number: {...}}}."""
    as_of = as_of or as_of_date()
    with db.warehouse() as conn:
        cur = conn.execute(RULES_SQL, {"as_of": as_of})
        cols = [c.name for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    jobs = {}
    for r in rows:
        causes, evidence, over = [], [], False
        if r["eac_vs_quote"] is not None and r["eac_vs_quote"] > 0.05:
            over = True
            if (r["extra_material"] or 0) > (r["extra_hours"] or 0) * 57:   # ~company rate per hour
                causes.append("material")
            else:
                causes.append("build" if r["released"] else "engineering")
            evidence.append(f"forecast EAC {float(r['eac_vs_quote']):+.0%} vs quoted cost")
        if r["design_late_days"] is not None and r["design_late_days"] > 7:
            causes.append("engineering")
            evidence.append(f"design release {r['design_late_days']} days late"
                            + ("" if r["released"] else " and still not released"))
        if r["overdue_critical_lines"] > 0 or (r["worst_critical_days_late"] or 0) > 10:
            causes.append("parts")
            evidence.append(f"{r['overdue_critical_lines']} critical PO line(s) overdue"
                            if r["overdue_critical_lines"] else
                            f"a critical part arrived {r['worst_critical_days_late']} days late")
        if r["build_span_ratio"] is not None and r["build_span_ratio"] > 1.15:
            causes.append("build")
            evidence.append(f"build running {float(r['build_span_ratio']):.0%} of planned span")
        jobs[r["job_number"]] = {"at_risk": bool(causes), "late": len(evidence) > int(over), "over_budget": over,
                                 "causes": list(dict.fromkeys(causes)), "evidence": evidence,
                                 "stage": r["current_stage"]}
    return {"as_of": as_of.isoformat(), "detector": "baseline", "jobs": jobs}
