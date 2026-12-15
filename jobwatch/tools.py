"""
Step 8.2 · Job Watch's tools: the only things the agent can do.

Lesson: an agent is only as good as its tools. The model can't see the
warehouse; it sees what these functions return. Five design rules:

  1. One question per tool, named after the question a PM would ask.
  2. Return facts already worked out (days of float, how late a part will be),
     not raw tables the model has to do arithmetic on.
  3. Keep results small: a page of JSON, not thousands of rows.
  4. Read-only and guarded: every query runs as keystone_reader in a READ ONLY
     transaction, as the 'jobwatch' user, and every call is audited.
  5. Testable without a model: a tool is a plain function with a known answer.

"Today" (as_of) is passed in by the code that runs the agent, never chosen by
the model, so the agent can't look at the future or pretend it's another day.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from loaders import db
from semantic import access

USER = "jobwatch"
CHANNEL = "agent"
LATE_DAYS = 5          # same definition of "late" as the answer key
RUNOFF_AFTER_LAST_PART = 8   # shop rule of thumb: the build needs ~8 days after the last part to reach runoff
MILESTONES = [("kickoff", "kickoff"), ("design_release", "design_release"), ("build_start", "build_start"),
              ("parts_complete", "parts_complete"), ("internal_runoff", "runoff"), ("fat", "fat"), ("ship", "ship")]


class ToolRefused(ValueError):
    """A request the tool won't run. The agent sees the message and can try again."""


# ----------------------------------------------------------------------------- the specs the model sees
SPECS = [
    {"name": "list_open_jobs",
     "description": "List every open job (PO received, not shipped) with its stage, days until the promised "
                    "ship date, percent complete and how its latest cost forecast compares with the quote. "
                    "Start here to decide which jobs need a closer look.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_schedule",
     "description": "One job's milestones (planned vs actual, or how overdue), its buffer (days between planned "
                    "ship and the date promised to the customer), and the record of similar past jobs: shipped "
                    "jobs that had about the same slip at the same milestone, and how late they really shipped. "
                    "Past jobs usually won back part of their slip before shipping.",
     "input_schema": {"type": "object", "properties": {"job_number": {"type": "string"}}, "required": ["job_number"]}},
    {"name": "get_parts",
     "description": "One job's purchased parts: which critical lines are late or still open, each vendor's track "
                    "record, when open lines will probably arrive, and whether the last part lands after the "
                    "latest date that still lets the build reach internal runoff on time. A late part only "
                    "matters if it lands after that date.",
     "input_schema": {"type": "object", "properties": {"job_number": {"type": "string"}}, "required": ["job_number"]}},
    {"name": "get_hours",
     "description": "One job's engineering, build and PM hours to date against the quote, and the pace: hours "
                    "used compared with how much of that phase's planned time has passed. Pace above 1 means "
                    "hours are running ahead of plan.",
     "input_schema": {"type": "object", "properties": {"job_number": {"type": "string"}}, "required": ["job_number"]}},
    {"name": "get_forecast",
     "description": "One job's cost outlook: monthly estimate-at-completion history against the quoted cost and "
                    "its latest trend; material already committed on purchase orders compared with what past "
                    "jobs of the same type had committed at the same point (an early sign of a material "
                    "overrun, often before the forecast moves); and how much the same PM's past forecasts grew "
                    "between their first and last month (a sign of early optimism).",
     "input_schema": {"type": "object", "properties": {"job_number": {"type": "string"}}, "required": ["job_number"]}},
    {"name": "get_history",
     "description": "How past jobs of one machine type turned out: share shipped more than 5 days late, average "
                    "days against promise, and average final cost against quote. Useful when a job is too early "
                    "to have much data of its own.",
     "input_schema": {"type": "object", "properties": {"machine_type": {"type": "string"}}, "required": ["machine_type"]}},
]
NAMES = {s["name"] for s in SPECS}
SPEC_BY_NAME = {s["name"]: s for s in SPECS}
NEEDS = frozenset({"jobs", "labor", "purchasing", "job_financials"})   # models the role must have


# ----------------------------------------------------------------------------- plumbing
def _plain(v):
    if isinstance(v, Decimal):
        return round(float(v), 4)
    if isinstance(v, date):
        return v.isoformat()
    return v


def _pct(v) -> float | None:
    return round(100 * float(v), 1) if v is not None else None


def _rows(conn, sql: str, params: dict) -> list[dict]:
    cur = conn.execute(sql, params)
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def call(name: str, args: dict | None, as_of: date, user: str = USER) -> dict:
    """Run one tool for the agent: check the arguments and the role, query read-only, audit."""
    if name not in NAMES:
        raise ToolRefused(f"Refused: unknown tool '{name}'. Tools: {', '.join(sorted(NAMES))}")
    args = dict(args or {})
    schema = SPEC_BY_NAME[name]["input_schema"]
    extra = set(args) - set(schema.get("properties", {}))
    missing = [k for k in schema.get("required", []) if not str(args.get(k) or "").strip()]
    if extra or missing:
        raise ToolRefused(f"Refused: {name} takes {sorted(schema.get('properties', {})) or 'no arguments'}"
                          + (f"; missing {missing}" if missing else "") + (f"; unexpected {sorted(extra)}" if extra else ""))
    request = {"tool": name, **args, "as_of": as_of.isoformat()}

    with db.warehouse() as conn:
        def work(p: access.Principal):
            if not NEEDS <= p.models:
                raise access.AccessDenied(f"role '{p.role}' can't read {sorted(NEEDS - p.models)}")
            with conn.transaction():                        # rolled back on any error
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute("SET LOCAL ROLE keystone_reader")   # can SELECT semantic.* and nothing else
                conn.execute("SET LOCAL statement_timeout = '5s'")
                result = IMPL[name](conn, as_of, **args)
            return result, f"jobwatch.tools.{name}", 1
        try:
            return access._guarded(conn, user, CHANNEL, "investigate", request, work)
        except (access.AccessDenied, ValueError, KeyError) as exc:
            msg = str(exc.args[0]) if exc.args else str(exc)
            raise ToolRefused(msg if msg.startswith("Refused") else f"Refused: {msg}") from exc


def _job(conn, job_number: str) -> dict:
    rows = _rows(conn, "SELECT * FROM semantic.jw_schedule WHERE job_number = %(j)s", {"j": str(job_number).strip()})
    if not rows:
        raise ToolRefused(f"Refused: no job '{job_number}'. Use job numbers from list_open_jobs.")
    return rows[0]


# ----------------------------------------------------------------------------- the tools
def list_open_jobs(conn, as_of: date) -> dict:
    rows = _rows(conn, """
        WITH latest AS (SELECT DISTINCT ON (job_number) * FROM semantic.jw_forecasts ORDER BY job_number, period_end DESC)
        SELECT s.job_number, s.machine_type, s.current_stage, s.promised_ship_date,
               s.promised_ship_date - %(d)s AS days_to_promise,
               l.percent_complete, (l.eac_cost - l.quoted_cost) / nullif(l.quoted_cost, 0) AS eac_vs_quote
        FROM semantic.jw_schedule s LEFT JOIN latest l USING (job_number)
        WHERE s.po_received_date <= %(d)s AND s.actual_ship_date IS NULL
        ORDER BY s.promised_ship_date""", {"d": as_of})
    return {"as_of": as_of.isoformat(), "open_jobs": len(rows),
            "jobs": [{k: _plain(v) for k, v in r.items()} for r in rows]}


def schedule_facts(j: dict, as_of: date) -> dict:
    """Pure function (no database): milestone status, buffer, current slip and where it was measured."""
    ms, slip, at, overdue = [], 0, "kickoff", False
    for label, col in MILESTONES:
        planned, actual = j[f"{col}_planned"], j[f"{col}_actual"]
        if actual:
            d = (actual - planned).days
            status = "done on time" if d <= 0 else f"done {d} days late"
            slip, at, overdue = d, col, False
        elif planned and planned < as_of:
            d = (as_of - planned).days
            status = f"overdue by {d} days"
            if d >= slip:
                slip, at, overdue = d, col, True
        else:
            status = "not due yet"
        ms.append({"milestone": label, "planned": _plain(planned), "actual": _plain(actual), "status": status})
    buffer_days = (j["promised_ship_date"] - j["ship_planned"]).days
    projected_ship = j["ship_planned"] + timedelta(days=max(0, slip))
    return {"current_stage": j["current_stage"], "milestones": ms,
            "planned_ship": _plain(j["ship_planned"]), "promised_ship": _plain(j["promised_ship_date"]),
            "buffer_days": buffer_days, "current_slip_days": slip, "slip_measured_at": at,
            "slip_is_still_growing": overdue,
            "projected_days_vs_promise_if_nothing_recovered": (projected_ship - j["promised_ship_date"]).days}


def get_schedule(conn, as_of: date, job_number: str) -> dict:
    j = _job(conn, job_number)
    f = schedule_facts(j, as_of)
    col, s = f["slip_measured_at"], f["current_slip_days"]
    # Shipped jobs with about the same slip at the same milestone (at least as much, if ours is still growing).
    cond = "slip >= %(s)s" if f["slip_is_still_growing"] else "abs(slip - %(s)s) <= greatest(4, abs(%(s)s) * 0.3)"
    sim = _rows(conn, f"""
        WITH past AS (SELECT ({col}_actual - {col}_planned) AS slip,
                             (actual_ship_date - promised_ship_date) AS vs_promise
                      FROM semantic.jw_schedule
                      WHERE actual_ship_date <= %(d)s AND {col}_actual IS NOT NULL AND job_number <> %(j)s)
        SELECT count(*) AS n, avg(CASE WHEN vs_promise > %(late)s THEN 1.0 ELSE 0.0 END) AS late_share,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY vs_promise) AS median,
               percentile_cont(0.8) WITHIN GROUP (ORDER BY vs_promise) AS p80
        FROM past WHERE {cond}""", {"d": as_of, "s": s, "j": j["job_number"], "late": LATE_DAYS})[0]
    similar = ({"jobs": sim["n"], "share_shipped_more_than_5_days_late_pct": round(100 * float(sim["late_share"])),
                "median_days_vs_promise": round(float(sim["median"]), 1),
                "worst_fifth_days_vs_promise": round(float(sim["p80"]), 1)}
               if sim["n"] else {"jobs": 0, "note": "no shipped job had a comparable slip at this milestone"})
    overdue = (as_of - j["promised_ship_date"]).days if not j["actual_ship_date"] else 0
    return {"job_number": j["job_number"], "machine_type": j["machine_type"], **f,
            **({"already_past_promised_date_unshipped_days": overdue} if overdue > 0 else {}),
            "similar_past_jobs": {"rule": f"shipped jobs whose {col} slipped "
                                          + (f"{s}+ days" if f["slip_is_still_growing"] else f"about {s} days"),
                                  **similar}}


def get_parts(conn, as_of: date, job_number: str) -> dict:
    j = _job(conn, job_number)
    # The runoff the build would reach without waiting for parts: build start (actual, or planned moved by
    # the design slip) plus the planned build span. Never the actual runoff: late parts push that date back,
    # so measuring parts against it would excuse every late part (the bug fixed in 8.2.1).
    if j["design_release_actual"]:
        upstream = (j["design_release_actual"] - j["design_release_planned"]).days
    elif j["design_release_planned"] < as_of:
        upstream = (as_of - j["design_release_planned"]).days
    else:
        upstream = (j["kickoff_actual"] - j["kickoff_planned"]).days if j["kickoff_actual"] else 0
    build_start = j["build_start_actual"] or (j["build_start_planned"] + timedelta(days=max(0, upstream)))
    runoff = build_start + (j["runoff_planned"] - j["build_start_planned"])
    needed_by = runoff - timedelta(days=RUNOFF_AFTER_LAST_PART)
    lines = _rows(conn, """
        WITH vendor AS (
            SELECT vendor_name, count(*) AS n, avg(greatest(days_late, 0)) AS avg_days_late,
                   avg(CASE WHEN days_late <= 0 THEN 1.0 ELSE 0.0 END) AS on_time
            FROM semantic.jw_po_lines WHERE is_received AND received_date <= %(d)s GROUP BY vendor_name)
        SELECT p.po_number, p.item_category, p.is_critical_part, p.vendor_name, p.promised_date,
               p.received_date, p.is_received, p.days_late, v.on_time, v.avg_days_late
        FROM semantic.jw_po_lines p LEFT JOIN vendor v USING (vendor_name)
        WHERE p.job_number = %(j)s
        ORDER BY coalesce(p.received_date, p.promised_date)""", {"j": j["job_number"], "d": as_of})
    out, latest, open_lines = [], None, 0
    for r in lines:
        if r["is_received"]:
            arrival, late = r["received_date"], r["days_late"] or 0
            status = "received on time" if late <= 0 else f"received {late} days late"
        elif r["promised_date"] is None:
            arrival, status = None, "open, no promised date"
        else:
            open_lines += 1
            expect = r["promised_date"] + timedelta(days=round(float(r["avg_days_late"] or 0)))
            arrival = max(expect, as_of + timedelta(days=1))
            due = (r["promised_date"] - as_of).days
            status = f"open, {-due} days overdue" if due < 0 else f"open, due in {due} days"
        if arrival:
            latest = max(latest, arrival) if latest else arrival
        after = bool(arrival and arrival > needed_by)
        if not (r["is_critical_part"] and ("late" in status or "overdue" in status)) and not after:
            continue                       # only late critical lines and lines that threaten the runoff
        out.append({"po_number": r["po_number"], "category": r["item_category"], "critical": r["is_critical_part"],
                    "vendor": r["vendor_name"], "promised": _plain(r["promised_date"]), "status": status,
                    "arrives_or_expected": _plain(arrival), "after_latest_safe_date": after,
                    "vendor_on_time_pct": round(float(r["on_time"]) * 100) if r["on_time"] is not None else None,
                    "vendor_avg_days_late": round(float(r["avg_days_late"]), 1) if r["avg_days_late"] is not None else None})
    out.sort(key=lambda x: (not x["after_latest_safe_date"], not x["critical"]))
    waited = None
    if j["runoff_actual"] and latest:
        gap = (j["runoff_actual"] - latest).days
        waited = {"runoff_actual": _plain(j["runoff_actual"]), "days_from_last_part_to_runoff": gap,
                  "build_waited_for_parts": gap <= RUNOFF_AFTER_LAST_PART + 3}
    return {"job_number": j["job_number"], "po_lines": len(lines), "open_lines": open_lines,
            "critical_lines": sum(bool(r["is_critical_part"]) for r in lines),
            "runoff_without_parts_delay": runoff.isoformat(), "latest_safe_arrival": needed_by.isoformat(),
            "last_part_arrives_or_expected": _plain(latest),
            "days_last_part_is_past_safe_date": max(0, (latest - needed_by).days) if latest else 0,
            **({"after_runoff": waited} if waited else {}),
            "lines_to_note": out[:12],
            "note": f"runoff_without_parts_delay = build start (actual, or planned moved by the design slip) + the "
                    f"planned build span. latest_safe_arrival = that minus the {RUNOFF_AFTER_LAST_PART} days the "
                    "build needs after its last part. Expected arrival of an open line = promised date + that "
                    "vendor's average lateness. Once runoff has happened, after_runoff shows whether the build "
                    "finished right after the last part arrived, i.e. it was waiting for parts."}


def _elapsed(start: date | None, end: date | None, as_of: date) -> float | None:
    if not start or not end or end <= start or as_of <= start:
        return None
    return min(1.0, (as_of - start).days / (end - start).days)


def get_hours(conn, as_of: date, job_number: str) -> dict:
    j = _job(conn, job_number)
    hrs = {r["labor_category"]: float(r["hours"]) for r in _rows(conn, """
        SELECT labor_category, sum(hours) AS hours FROM semantic.jw_hours
        WHERE job_number = %(j)s AND work_date <= %(d)s GROUP BY labor_category""", {"j": j["job_number"], "d": as_of})}
    slip = max(0, schedule_facts(j, as_of)["current_slip_days"])
    phases = []
    # (window start, window end, quoted hours, share of the phase's hours that normally fall inside the window;
    # the shares were measured on shipped jobs: engineering keeps supporting the build after design release)
    windows = {"engineering": (j["kickoff_actual"], j["design_release_planned"] + timedelta(days=slip), j["est_eng_hours"], 0.70),
               "build": (j["build_start_actual"], j["runoff_planned"] + timedelta(days=slip), j["est_build_hours"], 0.85),
               "project management": (j["kickoff_actual"], j["ship_planned"] + timedelta(days=slip), j["est_pm_hours"], 0.85)}
    for phase, (start, end, est, share) in windows.items():
        used = hrs.get(phase, 0.0)
        el = _elapsed(start, end, as_of)
        if el is None or el < 0.2 or not est:
            pace = None                                   # too early to judge
        elif el >= 1.0:
            pace = round(used / est, 2)                   # window over: compare with the whole quote
        else:
            pace = round(used / (est * share * el), 2)
        phases.append({"phase": phase, "hours_to_date": round(used), "quoted_hours": est,
                       "used_pct_of_quote": round(100 * used / est) if est else None,
                       "share_of_phase_time_passed": round(el, 2) if el is not None else None,
                       "pace_vs_plan": pace})
    return {"job_number": j["job_number"], "phases": phases,
            "note": "pace_vs_plan compares hours used with hours a normal job would have used by now. A typical "
                    "job runs about 1.05; above 1.2 is a warning, above 1.5 is serious. Not given before 20% of "
                    "the phase's time has passed."}


def get_forecast(conn, as_of: date, job_number: str) -> dict:
    j = _job(conn, job_number)
    hist = _rows(conn, """
        SELECT period_end, percent_complete, quoted_cost, eac_cost, projected_margin_pct, quoted_margin_pct,
               (eac_cost - quoted_cost) / nullif(quoted_cost, 0) AS eac_vs_quote
        FROM semantic.jw_forecasts WHERE job_number = %(j)s AND period_end <= %(d)s
        ORDER BY period_end""", {"j": j["job_number"], "d": as_of})
    pm = _rows(conn, """
        WITH f AS (SELECT job_number, eac_cost, row_number() OVER (PARTITION BY job_number ORDER BY period_end) AS a,
                          row_number() OVER (PARTITION BY job_number ORDER BY period_end DESC) AS z
                   FROM semantic.jw_forecasts WHERE pm_name = %(pm)s)
        SELECT count(*) AS jobs, avg(l.eac_cost / nullif(f.eac_cost, 0) - 1) AS growth
        FROM f JOIN f l ON l.job_number = f.job_number AND l.z = 1
        JOIN semantic.jw_schedule s ON s.job_number = f.job_number
        WHERE f.a = 1 AND s.actual_ship_date IS NOT NULL AND s.actual_ship_date <= %(d)s""",
        {"pm": j["pm_name"], "d": as_of})[0]
    # Context for both numbers: every PM's forecasts grow, and early forecasts sit below the quote.
    norms = _rows(conn, """
        WITH f AS (SELECT f.job_number, f.pm_name, f.eac_cost, f.quoted_cost, f.percent_complete,
                          row_number() OVER (PARTITION BY f.job_number ORDER BY f.period_end) AS a,
                          row_number() OVER (PARTITION BY f.job_number ORDER BY f.period_end DESC) AS z
                   FROM semantic.jw_forecasts f JOIN semantic.jw_schedule s USING (job_number)
                   WHERE s.actual_ship_date IS NOT NULL AND s.actual_ship_date <= %(d)s)
        SELECT (SELECT avg(l.eac_cost / nullif(f.eac_cost, 0) - 1) FROM f JOIN f l
                  ON l.job_number = f.job_number AND l.z = 1 WHERE f.a = 1) AS all_growth,
               (SELECT avg(eac_cost / nullif(quoted_cost, 0) - 1) FROM f
                  WHERE abs(percent_complete - %(pc)s) <= 0.05) AS typical_now,
               (SELECT avg(eac_cost / nullif(quoted_cost, 0) - 1) FROM f WHERE z = 1) AS typical_final""",
        {"d": as_of, "pc": float(hist[-1]["percent_complete"]) if hist else 0.0})[0]
    material = material_commitments(conn, as_of, j)
    if not hist:
        return {"job_number": j["job_number"], "forecasts": 0, "material_commitments": material,
                "note": "No month-end forecast entered yet."}
    last = hist[-1]
    trend = (float(last["eac_vs_quote"]) - float(hist[-2]["eac_vs_quote"])) if len(hist) > 1 else None
    return {"job_number": j["job_number"], "forecasts": len(hist),
            "quoted_margin_pct": _plain(last["quoted_margin_pct"]), "projected_margin_pct": _plain(last["projected_margin_pct"]),
            "latest_eac_vs_quote_pct": round(100 * float(last["eac_vs_quote"]), 1),
            "typical_eac_vs_quote_pct_at_this_progress": _pct(norms["typical_now"]),
            "typical_final_eac_vs_quote_pct": _pct(norms["typical_final"]),
            "change_since_previous_month_pts": round(100 * trend, 1) if trend is not None else None,
            "percent_complete": _plain(last["percent_complete"]),
            "history": [{"month_end": _plain(h["period_end"]), "pct_complete": _plain(h["percent_complete"]),
                         "eac_vs_quote_pct": round(100 * float(h["eac_vs_quote"]), 1)} for h in hist[-6:]],
            "material_commitments": material,
            "same_pm_past_jobs": int(pm["jobs"] or 0),
            "same_pm_avg_eac_growth_first_to_last_pct": _pct(pm["growth"]),
            "all_pms_avg_eac_growth_first_to_last_pct": _pct(norms["all_growth"]),
            "note": "Early forecasts usually sit below the quote and rise as work is done, for every PM. Judge "
                    "the forecast against the typical value at the same progress, not against zero."}


def material_commitments(conn, as_of: date, j: dict) -> dict:
    """Purchase orders placed so far vs the quoted material, compared with past jobs of the same type at the
    same number of days after kickoff. Commitments lead the forecast: they show up the day the PO is placed."""
    if not j["kickoff_actual"] or not j["est_material_cost"]:
        return {"note": "not kicked off yet"}
    age = (as_of - j["kickoff_actual"]).days
    r = _rows(conn, """
        WITH mine AS (SELECT coalesce(sum(line_value), 0) AS v FROM semantic.jw_po_lines
                      WHERE job_number = %(j)s AND order_date <= %(d)s),
             past AS (SELECT s.job_number, sum(l.line_value) / s.est_material_cost AS ratio
                      FROM semantic.jw_schedule s JOIN semantic.jw_po_lines l USING (job_number)
                      WHERE s.machine_type = %(t)s AND s.actual_ship_date <= %(d)s
                        AND l.order_date <= s.kickoff_actual + %(age)s
                      GROUP BY s.job_number, s.est_material_cost)
        SELECT (SELECT v FROM mine) AS committed, avg(ratio) AS typical, count(*) AS n FROM past""",
        {"j": j["job_number"], "d": as_of, "t": j["machine_type"], "age": age})[0]
    mine = float(r["committed"]) / float(j["est_material_cost"])
    out = {"days_since_kickoff": age, "committed_pct_of_quoted_material": round(100 * mine, 1)}
    if r["n"] and r["typical"]:
        out.update({"typical_pct_for_type_at_this_point": round(100 * float(r["typical"]), 1),
                    "vs_typical_pct": round(100 * (mine / float(r["typical"]) - 1), 1), "past_jobs": r["n"]})
    return out


def get_history(conn, as_of: date, machine_type: str) -> dict:
    r = _rows(conn, """
        WITH last AS (SELECT DISTINCT ON (job_number) job_number, eac_cost, quoted_cost
                      FROM semantic.jw_forecasts ORDER BY job_number, period_end DESC)
        SELECT count(*) AS shipped,
               avg(CASE WHEN s.actual_ship_date - s.promised_ship_date > %(late)s THEN 1.0 ELSE 0.0 END) AS late_share,
               avg(s.actual_ship_date - s.promised_ship_date) AS avg_days_vs_promise,
               avg(l.eac_cost / nullif(l.quoted_cost, 0) - 1) AS avg_cost_vs_quote
        FROM semantic.jw_schedule s LEFT JOIN last l USING (job_number)
        WHERE s.machine_type = %(t)s AND s.actual_ship_date IS NOT NULL AND s.actual_ship_date <= %(d)s""",
        {"t": machine_type, "d": as_of, "late": LATE_DAYS})[0]
    if not r["shipped"]:
        raise ToolRefused(f"Refused: no shipped jobs of type '{machine_type}' yet. Use machine types from list_open_jobs.")
    return {"machine_type": machine_type, "shipped_jobs": r["shipped"],
            "share_shipped_more_than_5_days_late_pct": round(100 * float(r["late_share"])),
            "avg_days_vs_promise": round(float(r["avg_days_vs_promise"]), 1),
            "avg_last_forecast_vs_quote_pct": round(100 * float(r["avg_cost_vs_quote"]), 1)
            if r["avg_cost_vs_quote"] is not None else None}


IMPL = {"list_open_jobs": list_open_jobs, "get_schedule": get_schedule, "get_parts": get_parts,
        "get_hours": get_hours, "get_forecast": get_forecast, "get_history": get_history}
