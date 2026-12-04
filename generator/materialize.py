"""
Shows the world "as of" a date: what the ERP tables contain and what the
timekeeping system has exported, on that day and no later.

Rule of thumb: a fact is visible only if the date it became true is <= as_of.
Every row's updated_at is the date of its most recent visible change, so the
warehouse can copy incrementally ("give me rows changed since my last run").

All randomness here is derived from row ids (crc32), not from a shared random
generator, so the same as_of always produces byte-identical output.
"""
from __future__ import annotations

import zlib
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from . import config as C
from .world import World

GO_LIVE = C.HISTORY_START   # rows that existed before go-live were migrated in on this date


def u(salt: str, key) -> float:
    """Deterministic pseudo-random number in [0, 1) for (salt, key)."""
    return zlib.crc32(f"{salt}:{key}".encode()) / 2**32


def ts(d: date, key, salt: str = "ts") -> datetime:
    x = u(salt, key)
    return datetime.combine(d, time(7 + int(x * 11), int(x * 997) % 60))


def _vis(d: date | None, as_of: date) -> date | None:
    return d if d is not None and d <= as_of else None


# ---------------------------------------------------------------------------
# ERP snapshot
# ---------------------------------------------------------------------------
TABLE_ORDER = ["vendors", "customers", "employees", "items", "quotes", "jobs", "job_milestones",
               "bom_lines", "purchase_orders", "po_lines", "invoices", "job_forecasts"]

PRIMARY_KEYS = {"job_milestones": ["job_id", "milestone"], "job_forecasts": ["job_id", "period_end"]}


def erp_snapshot(w: World, as_of: date) -> dict[str, tuple[list[str], list[tuple]]]:
    out: dict[str, tuple[list[str], list[tuple]]] = {}

    out["vendors"] = (["vendor_id", "name", "category", "payment_terms_days", "updated_at"],
                      [(v["vendor_id"], v["name"], v["category"], v["payment_terms_days"], ts(GO_LIVE, v["vendor_id"]))
                       for v in w.vendors])

    out["customers"] = (["customer_id", "name", "industry", "state", "payment_terms_days", "created_at", "updated_at"],
                        [(c["customer_id"], c["name"], c["industry"], c["state"], c["payment_terms_days"],
                          ts(c["created_date"], c["customer_id"]), ts(max(c["created_date"], GO_LIVE), c["customer_id"]))
                         for c in w.customers if c["created_date"] <= as_of])

    rows = []
    for e in w.employees:
        if e["hire_date"] > as_of:
            continue
        term = _vis(e["termination_date"], as_of)
        changed = max(d for d in (e["hire_date"], term, GO_LIVE) if d)
        rows.append((e["employee_id"], e["full_name"], e["team"], e["department"], e["hourly_cost"],
                     e["hire_date"], term, term is None, ts(changed, e["employee_id"])))
    out["employees"] = (["employee_id", "full_name", "team", "department", "hourly_cost", "hire_date",
                         "termination_date", "is_active", "updated_at"], rows)

    out["items"] = (["item_id", "part_number", "description", "category", "unit_cost", "preferred_vendor_id", "updated_at"],
                    [(i["item_id"], i["part_number"], i["description"], i["category"],
                      None if i.get("_missing_cost") else i["unit_cost"], i["preferred_vendor_id"], ts(GO_LIVE, i["item_id"]))
                     for i in w.items])

    rows = []
    for q in w.quotes:
        if q["quote_date"] > as_of:
            continue
        decided = _vis(q["decision_date"], as_of)
        status = "open" if decided is None else ("won" if q["won"] else "lost")
        est = q["est"]
        rows.append((q["quote_id"], q["quote_number"], q["customer_id"], q["machine_type"], q["quoted_price"],
                     est["eng_hours"], est["build_hours"], est["pm_hours"], est["material_cost"], status,
                     q["quote_date"], decided, q["sales_rep_id"],
                     ts(decided or max(q["quote_date"], GO_LIVE), q["quote_id"])))
    out["quotes"] = (["quote_id", "quote_number", "customer_id", "machine_type", "quoted_price", "est_eng_hours",
                      "est_build_hours", "est_pm_hours", "est_material_cost", "status", "quote_date",
                      "decision_date", "sales_rep_id", "updated_at"], rows)

    jobs, ms_rows, inv_rows, fc_rows = [], [], [], []
    inv_id = 0
    for j in w.jobs:
        if j.po_date > as_of:
            inv_id += len(j.invoices)
            continue
        shipped = _vis(j.actual_ms["ship"], as_of)
        paid_all = all(i["paid_date"] <= as_of for i in j.invoices)
        closed_on = max(i["paid_date"] for i in j.invoices) if paid_all and j.actual_ms["sat"] <= as_of else None
        status = "closed" if closed_on else ("shipped" if shipped else "active")
        changed = max(d for d in (j.po_date, shipped, closed_on) if d)
        jobs.append((j.job_id, j.job_number, j.quote_id, j.customer_id, j.machine_type, j.description,
                     j.contract_value, j.pm_employee_id, status, j.po_date, j.promised_ship, shipped,
                     j.created_at, ts(changed, j.job_id)))
        for seq, (ms, _share) in enumerate(C.MILESTONES, start=1):
            actual = _vis(j.actual_ms[ms], as_of)
            ms_rows.append((j.job_id, ms, seq, j.planned[ms], actual, ts(actual or j.po_date, f"{j.job_id}{ms}")))
        for inv in j.invoices:
            inv_id += 1
            if inv["invoice_date"] > as_of:
                continue
            paid = _vis(inv["paid_date"], as_of)
            inv_rows.append((inv_id, f"INV-{inv['invoice_date']:%y}-{inv_id:05d}", j.job_id, inv["trigger"],
                             inv["invoice_date"], inv["amount"], paid, ts(paid or inv["invoice_date"], f"inv{inv_id}")))
        for f in j.forecasts:
            if f["entered_date"] > as_of:
                continue
            fc_rows.append((j.job_id, f["period_end"], f["etc_eng_hours"], f["etc_build_hours"],
                            f["etc_material_cost"], j.pm_employee_id, ts(f["entered_date"], f"fc{j.job_id}{f['period_end']}"),
                            ts(f["entered_date"], f"fc{j.job_id}{f['period_end']}")))
    out["jobs"] = (["job_id", "job_number", "quote_id", "customer_id", "machine_type", "description",
                    "contract_value", "pm_employee_id", "status", "po_received_date", "promised_ship_date",
                    "actual_ship_date", "created_at", "updated_at"], jobs)
    out["job_milestones"] = (["job_id", "milestone", "seq", "planned_date", "actual_date", "updated_at"], ms_rows)

    out["bom_lines"] = (["bom_line_id", "job_id", "item_id", "qty", "created_at", "updated_at"],
                        [(b["bom_line_id"], b["job_id"], b["item_id"], b["qty"],
                          ts(b["created_date"], b["bom_line_id"]), ts(b["created_date"], b["bom_line_id"]))
                         for b in w.bom_lines if b["created_date"] <= as_of])

    lines_by_po = defaultdict(list)
    for l in w.po_lines:
        lines_by_po[l["po_id"]].append(l)
    po_rows, line_rows = [], []
    for p in w.purchase_orders:
        if p["order_date"] > as_of:
            continue
        received = []
        for l in lines_by_po[p["po_id"]]:
            got = _vis(l["received_date"], as_of)
            shown = l.get("_bad_received", got) if got else None     # injected: receipt before order
            received.append(got)
            line_rows.append((l["po_line_id"], p["po_id"], l["item_id"], l["qty"], l["unit_cost"],
                              None if l.get("_missing_promised") else l["promised_date"], shown,
                              l["qty"] if got else 0, ts(got or p["order_date"], f"pl{l['po_line_id']}")))
        n_got = sum(1 for r in received if r)
        status = "received" if n_got == len(received) else ("partial" if n_got else "open")
        latest = max([r for r in received if r] + [p["order_date"]])
        po_rows.append((p["po_id"], p["po_number"], p["vendor_id"], p["job_id"], p["buyer_employee_id"],
                        p["order_date"], status, ts(latest, f"po{p['po_id']}")))
    out["purchase_orders"] = (["po_id", "po_number", "vendor_id", "job_id", "buyer_employee_id", "order_date",
                               "status", "updated_at"], po_rows)
    out["po_lines"] = (["po_line_id", "po_id", "item_id", "qty", "unit_cost", "promised_date", "received_date",
                        "qty_received", "updated_at"], line_rows)
    out["invoices"] = (["invoice_id", "invoice_number", "job_id", "billing_trigger", "invoice_date", "amount",
                        "paid_date", "updated_at"], inv_rows)
    out["job_forecasts"] = (["job_id", "period_end", "etc_eng_hours", "etc_build_hours", "etc_material_cost",
                             "entered_by", "entered_at", "updated_at"], fc_rows)
    return out


# ---------------------------------------------------------------------------
# Timekeeping export (daily CSV files) with injected problems
# ---------------------------------------------------------------------------
TIME_COLUMNS = ["entry_id", "employee_id", "work_date", "job_number", "labor_code", "hours", "submitted_at"]


def timekeeping_export(w: World) -> tuple[dict[date, list[dict]], list[dict]]:
    """All export rows for the whole timeline, grouped by file date, plus the issue log."""
    I = C.ISSUES
    job_no = {j.job_id: j.job_number for j in w.jobs}
    real = set(job_no.values())
    files: dict[date, list[dict]] = defaultdict(list)
    issues: list[dict] = []

    def emit(row: dict) -> None:
        files[row["submitted_at"].date()].append(row)

    for e in w.time_entries:
        eid = e["entry_id"]
        row = {"entry_id": eid, "employee_id": e["employee_id"], "work_date": e["work_date"],
               "job_number": job_no.get(e["job_id"], ""), "labor_code": e["labor_code"],
               "hours": e["hours"], "submitted_at": e["submitted_at"]}
        if row["job_number"]:
            if u("fmt", eid) < I["time_job_format_noise"]:
                row["job_number"] = f" {row['job_number'].lower()} " if u("fmt2", eid) < 0.5 else row["job_number"].lower()
                issues.append(_iss("time_job_format_noise", eid, row["submitted_at"], repr(row["job_number"])))
            elif u("unk", eid) < I["time_unknown_job"]:
                bad = row["job_number"][:-2] + row["job_number"][-1] + row["job_number"][-2]
                row["job_number"] = bad if bad not in real else row["job_number"] + "9"
                issues.append(_iss("time_unknown_job", eid, row["submitted_at"], row["job_number"]))
        if u("oor", eid) < I["time_hours_out_of_range"]:
            row["hours"] = -row["hours"] if u("oor2", eid) < 0.5 else 18.0 + round(u("oor3", eid) * 6)
            issues.append(_iss("time_hours_out_of_range", eid, row["submitted_at"], str(row["hours"])))
        emit(row)
        if u("dup", eid) < I["time_duplicate_row"]:
            emit(dict(row))
            issues.append(_iss("time_duplicate_row", eid, row["submitted_at"], "row repeated in same file"))
        if u("cor", eid) < I["time_late_correction"]:
            delta = (1 + int(u("cor2", eid) * 4)) * (1 if u("cor3", eid) < 0.5 else -1)
            fixed = dict(row, hours=max(0.25, row["hours"] + delta),
                         submitted_at=row["submitted_at"] + timedelta(days=2 + int(u("cor4", eid) * 9), hours=1))
            emit(fixed)
            issues.append(_iss("time_late_correction", eid, fixed["submitted_at"],
                               f"hours {row['hours']} -> {fixed['hours']}"))

    # Entries charged by people who had already left (a payroll-system glitch).
    leavers = sorted((e for e in w.employees if e["termination_date"] and e["termination_date"] > C.HISTORY_START),
                     key=lambda e: u("leaver", e["employee_id"]))[: I["time_after_termination"]]
    for k, e in enumerate(leavers):
        wd = w.calendar.next_workday(e["termination_date"] + timedelta(days=1 + k % 4))
        row = {"entry_id": 9_000_000 + k, "employee_id": e["employee_id"], "work_date": wd, "job_number": "",
               "labor_code": "OVERHEAD", "hours": 8.0, "submitted_at": ts(wd, k, "late")}
        emit(row)
        issues.append(_iss("time_after_termination", row["entry_id"], row["submitted_at"],
                           f"terminated {e['termination_date']}"))
    return files, issues


def _iss(kind: str, key, when: datetime, detail: str) -> dict:
    return {"issue": kind, "table": "timekeeping_files", "key": key, "visible_on": when.date(), "detail": detail}


def erp_issues_visible(w: World, as_of: date) -> list[dict]:
    """ERP-side injected issues that exist in the source as of the date."""
    po_order = {p["po_id"]: p["order_date"] for p in w.purchase_orders}
    line_po = {l["po_line_id"]: l["po_id"] for l in w.po_lines}
    cust_created = {c["customer_id"]: c["created_date"] for c in w.customers}
    out = []
    for i in w.issue_log:
        if i["table"] == "po_lines":
            when = po_order[line_po[i["key"]]]
            if i["issue"] == "po_received_before_order":
                when = next(l["received_date"] for l in w.po_lines if l["po_line_id"] == i["key"])
        elif i["table"] == "customers":
            when = cust_created[i["key"]]
        else:
            when = GO_LIVE
        if when <= as_of:
            out.append(dict(i, visible_on=when))
    return out
