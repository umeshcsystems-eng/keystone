"""
Step 7.2: dashboards on the certified measures, with a reporting period.

Each tile is a certified query, run for the person viewing the page through semantic.access,
so roles apply (a tile outside the role comes back locked, with the reason) and every query is
audited with channel 'web'. KPI tiles that share a model are fetched in one query.

Data health is different: it reads the pipeline's own run log, health checks and data tests in
the ops schema. It holds no business figures, so everyone may see it.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from loaders import db
from semantic import access, tools

CAT = tools.CAT


def kpi(measure: str, label: str, note: str | None = None) -> dict:
    return {"kind": "kpi", "measure": measure, "measures": [measure], "title": label, "note": note}


# Reporting periods. They filter models that have a date (labor, purchasing, billing). Jobs and the
# latest job forecasts are current snapshots, so their tiles say the period doesn't apply.
PERIODS = {"all": "All time", "12m": "Last 12 months", "ytd": "Year to date", "2025": "2025", "2024": "2024"}
DATE_BASIS = {"work_date": "by work date", "order_date": "by PO order date", "invoice_date": "by invoice date"}
SNAPSHOT_BASIS = {"jobs": "all jobs to date · period doesn't apply",
                  "job_financials": "latest forecast · period doesn't apply"}


def period_range(period: str, today: date | None = None) -> tuple[date | None, date | None]:
    today = today or date.today()
    if period == "12m":        # this month and the 11 before it, so monthly charts show 12 whole bars
        y, m = (today.year, today.month - 11) if today.month > 11 else (today.year - 1, today.month + 1)
        return date(y, m, 1), today
    if period == "ytd":
        return date(today.year, 1, 1), today
    if period.isdigit():
        return date(int(period), 1, 1), date(int(period), 12, 31)
    return None, None


def _context(tile: dict, period: str, span: tuple) -> dict:
    """What a tile's number is based on, in plain words, plus each measure's definition for hover."""
    model = CAT.models[CAT.measures[tile["measures"][0]].model]
    where = " · ".join(f"{k.replace('_', ' ')} = {v}" for k, v in (tile.get("where") or {}).items())
    if model.time_column:
        basis = f"{PERIODS[period]} · {DATE_BASIS.get(model.time_column, 'by date')}"
        dates = span if period != "all" else (None, None)
    else:
        basis, dates = SNAPSHOT_BASIS.get(model.name, "period doesn't apply"), (None, None)
    defs = {m: f"{CAT.measures[m].label}: {CAT.measures[m].description}" for m in tile["measures"]}
    ask = tile.get("ask")
    if ask and dates[0]:
        ask = f"{ask} Use {PERIODS[period].lower()} only ({dates[0]} to {dates[1]})."
    return {"basis": basis + (f" · {where}" if where else ""), "definitions": defs, "dates": dates, "ask": ask}


def chart(kind: str, title: str, measures: list[str], by: list[str], ask: str, *, where: dict | None = None,
          sort: str | None = None, limit: int | None = None, span: int = 1, min_count: tuple | None = None) -> dict:
    return {"kind": kind, "title": title, "measures": measures, "by": by, "where": where or {}, "ask": ask,
            "sort": sort, "limit": limit, "span": span, "min_count": min_count}


DASHBOARDS = {
    "operations": {
        "title": "Operations",
        "blurb": "Are machines shipping when we promised, and where do the hours go?",
        "tiles": [
            kpi("job_count", "Jobs"),
            kpi("on_time_ship_pct", "Shipped on time"),
            kpi("avg_ship_days_vs_promise", "Days vs promise (avg)"),
            kpi("on_time_delivery_pct", "Vendor lines on time"),
            chart("bar", "On-time shipment by machine type", ["on_time_ship_pct"], ["machine_type"],
                  "Which machine types ship late most often, and by how much?", sort="asc"),
            chart("bar", "Labor hours by team", ["labor_hours"], ["team"],
                  "Which teams log the most hours, and how much of it is on jobs?", sort="desc"),
            chart("bar", "Vendor on-time delivery by part category", ["on_time_delivery_pct"], ["item_category"],
                  "Which part categories arrive late most often?", sort="asc"),
            chart("bar", "Average lead time by part category (days)", ["avg_lead_time_days"], ["item_category"],
                  "Which parts take longest to arrive after we order them?", sort="desc"),
        ],
    },
    "finance": {
        "title": "Finance",
        "blurb": "What we've billed, what's been paid, and where margin is going.",
        "tiles": [
            kpi("billed_amount", "Billed"),
            kpi("collected_amount", "Collected"),
            kpi("avg_days_to_pay", "Days to pay (avg)"),
            kpi("invoices_paid_late_pct", "Invoices paid late"),
            kpi("projected_margin_pct", "Projected margin",
                note="Calculated from each job's latest cost forecast. Not booked profit."),
            kpi("unbilled_amount", "Unbilled contract value"),
            chart("column", "Billed by month", ["billed_amount"], ["month"],
                  "How has monthly billing trended, and which months stand out?", span=2),
            chart("bar", "Projected margin by machine type", ["projected_margin_pct"], ["machine_type"],
                  "Which machine types have the thinnest projected margin?", sort="asc"),
            chart("bar", "Billed by customer (top 8)", ["billed_amount"], ["customer_name"],
                  "Who are our biggest customers by billing, and do they pay on time?", sort="desc", limit=8),
            chart("table", "Active jobs with the lowest projected margin", ["projected_margin_pct", "eac_cost",
                  "unbilled_amount"], ["job_number", "customer_name"],
                  "Which active jobs have the lowest projected margin, and why?", where={"status": "active"},
                  sort="asc", limit=8, span=2),
        ],
    },
    "purchasing": {
        "title": "Purchasing",
        "blurb": "What we spend with vendors, and which ones keep the schedule.",
        "tiles": [
            kpi("po_spend", "PO spend"),
            kpi("po_line_count", "PO lines"),
            kpi("on_time_delivery_pct", "Lines on time"),
            kpi("avg_days_late", "Days late (avg)"),
            kpi("avg_lead_time_days", "Lead time (avg days)"),
            chart("column", "PO spend by month", ["po_spend"], ["month"],
                  "How has PO spend trended month to month?", span=2),
            chart("bar", "Least reliable vendors (30+ lines)", ["on_time_delivery_pct", "po_line_count"], ["vendor_name"],
                  "Which vendors are least reliable, and what do we buy from them?", sort="asc", limit=8,
                  min_count=("po_line_count", 30)),
            chart("bar", "PO spend by part category", ["po_spend"], ["item_category"],
                  "Where does our purchasing money go by part category?", sort="desc"),
        ],
    },
}


def _plain(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def _units(measures: list[str]) -> dict:
    return {m: CAT.measures[m].unit for m in measures}


def _locked(tile: dict, exc: Exception, p: access.Principal | None = None) -> dict:
    """A tile the person can't see, with the reason in plain words."""
    reason = str(exc.args[0] if exc.args else exc)
    if p is not None:
        missing = [CAT.measures[m].model for m in tile.get("measures", []) if CAT.measures[m].model not in p.models]
        role = p.role.replace("_", " ")
        reason = (f"{role} role doesn't include {missing[0].replace('_', ' ')}" if missing
                  else f"{role} role doesn't include people-level detail")
    return {**tile, "locked": True, "reason": reason}


def build(name: str, user: str, period: str = "all") -> dict:
    """Run every tile of one dashboard for one person, for one reporting period."""
    if period not in PERIODS:
        raise ValueError(f"unknown period '{period}'. Choose one of: {', '.join(PERIODS)}")
    spec = DASHBOARDS[name]
    span = period_range(period)
    tiles = [{**t, **_context(t, period, span)} for t in spec["tiles"]]
    out = []
    with db.warehouse() as conn:
        conn.autocommit = True
        p = access.load_principal(conn, user)

        # KPIs: one query per model, for the measures this person may see.
        kpis = [t for t in tiles if t["kind"] == "kpi"]
        values: dict[str, float | None] = {}
        for model in dict.fromkeys(CAT.measures[t["measure"]].model for t in kpis):
            names = [t["measure"] for t in kpis if CAT.measures[t["measure"]].model == model]
            if model not in p.models:
                continue
            d_from, d_to = next(t["dates"] for t in kpis if CAT.measures[t["measure"]].model == model)
            r = access.ask(conn, CAT, user, names, date_from=d_from, date_to=d_to, channel="web")
            values.update({c: _plain(v) for c, v in zip(r.columns, r.rows[0])} if r.rows else {})
        for t in kpis:
            m = t["measure"]
            if CAT.measures[m].model not in p.models:
                out.append(_locked(t, access.AccessDenied(
                    f"{p.role.replace('_', ' ')} role doesn't include {CAT.measures[m].model.replace('_', ' ')}")))
            else:
                out.append({**t, "value": values.get(m), "unit": CAT.measures[m].unit,
                            "label": CAT.measures[m].label})

        for t in tiles:
            if t["kind"] == "kpi":
                continue
            try:
                access.check_query(p, CAT, t["measures"], t["by"], t["where"])
            except access.AccessDenied as exc:
                out.append(_locked(t, exc, p))
                continue
            r = access.ask(conn, CAT, user, t["measures"], by=t["by"], where=t["where"] or None,
                           date_from=t["dates"][0], date_to=t["dates"][1], channel="web")
            rows = [[_plain(v) for v in row] for row in r.rows]
            if t["min_count"]:
                col, floor = t["min_count"]
                i = r.columns.index(col)
                rows = [row for row in rows if (row[i] or 0) >= floor]
            if t["sort"]:
                i = r.columns.index(t["measures"][0])
                rows.sort(key=lambda row: (row[i] is None, row[i] if row[i] is not None else 0),
                          reverse=t["sort"] == "desc")
            if t["limit"]:
                rows = rows[:t["limit"]]
            out.append({**t, "columns": r.columns, "rows": rows, "units": _units(t["measures"]), "sql": r.sql})
    out = [{k: v for k, v in t.items() if k != "dates"} for t in out]
    return {"name": name, "title": spec["title"], "blurb": spec["blurb"], "role": p.role, "tiles": out,
            "period": period, "periods": PERIODS,
            "range": [d.isoformat() if d else None for d in span]}


def health() -> dict:
    """The pipeline's own vital signs: no business figures, so not role-restricted."""
    with db.warehouse() as conn, conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        checks = conn.execute("""
            SELECT check_name, subject, status, detail FROM ops.v_latest_health
            ORDER BY CASE status WHEN 'fail' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END, check_name, subject""").fetchall()
        dq = conn.execute("""
            SELECT check_name, category, severity, status, failing_rows FROM ops.v_latest_dq
            ORDER BY CASE status WHEN 'fail' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END, failing_rows DESC""").fetchall()
        last = conn.execute("""
            SELECT max(finished_at), count(*) FILTER (WHERE status = 'failed' AND started_at > now() - interval '1 day')
            FROM ops.load_runs WHERE status IN ('succeeded', 'failed')""").fetchone()
        per_source = conn.execute("""
            SELECT pipeline || ' · ' || source_object, sum(rows_loaded), count(*)
            FROM ops.load_runs WHERE pipeline IN ('erp', 'timekeeping') AND status = 'succeeded'
            GROUP BY 1 ORDER BY 2 DESC NULLS LAST""").fetchall()
        quarantined = conn.execute("SELECT count(*) FROM staging.quarantine_time_entries").fetchone()[0]
    tests = [d for d in dq if d[1] != "monitor"]
    return {
        "name": "health", "title": "Data health",
        "blurb": "Is the pipeline fresh, complete and correct? The warehouse checks itself after every load.",
        "last_load": _plain(last[0]), "failed_runs_24h": last[1],
        "checks": {"ok": sum(c[2] == "ok" for c in checks), "warn": sum(c[2] == "warn" for c in checks),
                   "fail": sum(c[2] == "fail" for c in checks),
                   "rows": [[c[0], c[1], c[2], c[3]] for c in checks]},
        "tests": {"pass": sum(d[3] == "pass" for d in tests), "total": len(tests),
                  "rows": [[d[0], d[1], d[3], d[4]] for d in dq]},
        "quarantined": quarantined,
        "loads": [[src, int(n or 0), runs] for src, n, runs in per_source],
    }
