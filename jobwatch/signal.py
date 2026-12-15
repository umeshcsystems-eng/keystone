"""
Step 8.2 · Signal check: do the tools tell real risks apart from false alarms?

Lesson: before you hand tools to a model, check that the answer is in there.
A model can't reason its way to a fact no tool returns. So we replay the 10
backtest dates, call every tool on every open job (a "case file"), and ask a
blunt question of each fact: when it fires, how often is the job really at risk?

    python -m jobwatch signal            # builds case files (cached), prints and writes the report
"""
from __future__ import annotations

import json
import os
import time
from datetime import date
from pathlib import Path

from .backtest import DATES, RUNS, _dsn, _sh, build_snapshot
from .grade import Score
from .key import answer_key

CASES = RUNS / "cases"
REPORT = Path(__file__).resolve().parent / "results" / "signal.md"


def case_files(as_of: date) -> dict:
    """Every tool's answer for every open job on as_of. Runs against the current WAREHOUSE_DSN."""
    from . import tools
    jobs = tools.call("list_open_jobs", {}, as_of)["jobs"]
    out = {}
    for j in jobs:
        n = j["job_number"]
        out[n] = {"summary": j, **{t: tools.call(t, {"job_number": n}, as_of)
                                   for t in ("get_schedule", "get_parts", "get_hours", "get_forecast")}}
        try:
            out[n]["get_history"] = tools.call("get_history", {"machine_type": j["machine_type"]}, as_of)
        except tools.ToolRefused:
            out[n]["get_history"] = None
    return {"as_of": as_of.isoformat(), "jobs": out}


def build(dates: list[str], fresh: bool = False) -> None:
    import tempfile
    from loaders import db
    CASES.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="keystone_sig_"))
    env = {**os.environ, "ERP_DSN": _dsn(db.ERP_DSN, "keystone_bt_erp"),
           "WAREHOUSE_DSN": _dsn(db.WAREHOUSE_DSN, "keystone_bt_warehouse"), "LANDING_DIR": str(tmp / "landing")}
    for d in dates:
        path = CASES / f"{d}.json"
        if path.exists() and not fresh:
            continue
        t0 = time.time()
        build_snapshot(d, env)
        _sh(["-m", "jobwatch", "casefile", "--as-of", d, "--out", str(path)], env)
        print(f"  {d}  case files written  [{time.time() - t0:4.0f}s]")


# ----------------------------------------------------------------------------- the facts we test
def _pace(c, phase):
    for p in c["get_hours"]["phases"]:
        if p["phase"] == phase:
            return p["pace_vs_plan"] or 0
    return 0


def _sim(c):
    return c["get_schedule"]["similar_past_jobs"].get("share_shipped_more_than_5_days_late_pct", 0)


# (fact, what it should predict: "late", "over" budget, or "risk" = either)
FACTS = {
    "schedule: no-recovery projection > 5 days past promise": ("late", lambda c: c["get_schedule"]["projected_days_vs_promise_if_nothing_recovered"] > 5),
    "schedule: current slip larger than the buffer":           ("late", lambda c: c["get_schedule"]["current_slip_days"] > c["get_schedule"]["buffer_days"]),
    "schedule: >=40% of similar past jobs shipped late":       ("late", lambda c: _sim(c) >= 40),
    "parts: any critical line late or overdue":                ("late", lambda c: any(x["critical"] and "late" in x["status"] or "overdue" in x["status"] for x in c["get_parts"]["lines_to_note"])),
    "parts: last part lands after the latest safe date":       ("late", lambda c: c["get_parts"]["days_last_part_is_past_safe_date"] > 0),
    "hours: engineering pace > 1.2":                           ("over", lambda c: _pace(c, "engineering") > 1.2),
    "hours: build pace > 1.2":                                 ("over", lambda c: _pace(c, "build") > 1.2),
    "forecast: latest EAC > 5% over quote":                    ("over", lambda c: (c["get_forecast"].get("latest_eac_vs_quote_pct") or 0) > 5),
    "forecast: EAC rose since last month":                     ("over", lambda c: (c["get_forecast"].get("change_since_previous_month_pts") or 0) > 0),
    "forecast: material committed >8% above typical":          ("over", lambda c: (c["get_forecast"].get("material_commitments", {}).get("vs_typical_pct") or 0) > 8),
}


def analyse(dates: list[str]) -> list[dict]:
    rows = []
    for d in dates:
        cases = json.loads((CASES / f"{d}.json").read_text())["jobs"]
        key = answer_key(date.fromisoformat(d))
        for n, t in key.items():
            c = cases.get(n)
            if c is None:
                continue
            rows.append({"date": d, "job": n, "phase": t.phase, "truth": t.at_risk, "late": t.late,
                         "over": t.over_budget, "facts": {f: bool(fn(c)) for f, (_, fn) in FACTS.items()}})
    return rows


def report(rows: list[dict]) -> str:
    n = len(rows)
    base = {t: sum(r[t] for r in rows) for t in ("late", "over", "truth")}
    lines = ["# Job Watch: signal check of the agent's tools", "",
             f"{n} open-job snapshots on {len({r['date'] for r in rows})} dates. Really late: {base['late']} "
             f"({base['late'] / n:.0%}); really over budget: {base['over']} ({base['over'] / n:.0%}); either: "
             f"{base['truth']} ({base['truth'] / n:.0%}).", "",
             "Each fact is tested against what it should predict. Precision: when it fires, how often is that "
             "really so? Recall: how many of those jobs does it catch? Lift: precision divided by the base rate "
             "(1.0 means the fact is no better than a guess).", "",
             "| Fact (from the tools) | Predicts | Fires on | Precision | Recall | Lift | Mid/late precision | Mid/late recall |",
             "|---|---|---|---|---|---|---|---|"]
    target = {"late": "late", "over": "over"}
    for f, (what, _) in FACTS.items():
        t = target[what]
        s, m = Score(), Score()
        for r in rows:
            s = s.add(_one(r[t], r["facts"][f]))
            if r["phase"] == "mid_late":
                m = m.add(_one(r[t], r["facts"][f]))
        lift = s.precision / (base[t] / n) if base[t] else 0
        lines.append(f"| {f} | {what} | {s.tp + s.fp} | {s.precision:.0%} | {s.recall:.0%} | {lift:.1f} | "
                     f"{m.precision:.0%} | {m.recall:.0%} |")
    late_part = [r for r in rows if r["facts"]["parts: any critical line late or overdue"] and r["phase"] == "mid_late"]
    cleared = [r for r in late_part if not r["facts"]["parts: last part lands after the latest safe date"]]
    lines += ["", "## The 8.1 false alarms: a late critical part", "",
              f"Mid/late jobs with a late or overdue critical part: {len(late_part)}, really late "
              f"{sum(r['late'] for r in late_part)}.",
              f"Of those, the last part still landed before the latest safe date on {len(cleared)}; really late: "
              f"{sum(r['late'] for r in cleared)}. Those are the alarms a PM would wave off.", ""]
    return "\n".join(lines)


def _one(truth: bool, fired: bool) -> Score:
    s = Score()
    s.tp, s.fp, s.fn, s.tn = int(truth and fired), int(fired and not truth), int(truth and not fired), int(not truth and not fired)
    return s
