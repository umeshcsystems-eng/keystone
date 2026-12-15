"""
Step 8.1 · The answer key for Job Watch.

Lesson: before you build an agent, decide how you will grade it.

The generator builds the whole timeline up front, including every job's future,
so for any "as of" date we know how each open job really ends:

    late          ships more than LATE_AFTER_DAYS after the date promised to the customer
    over budget   final cost on the books (labor cost + purchase-order spend)
                  more than OVER_BUDGET above the quoted cost
    at risk       late or over budget (or both)

and *why*, from the hidden factors the generator used:

    schedule cause   engineering (design released late) | parts (critical parts
                     arrived late) | build (the build took longer than planned)
    cost cause       engineering hours | build hours | material

Fixed in 8.3: the first key costed material at the generator's plan, not at what
the purchase orders actually cost. Buyers overshoot the plan (about +10% on
average), the books carry the real spend, and the agent's tools read the books.
A key that disagrees with the books grades the agent on costs it can't see.

None of this is in the warehouse on the as-of date. It is the exam's answer
sheet: the detector (rule or agent) only ever sees the warehouse.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from functools import lru_cache

from generator import config as C
from generator.world import World, build_world

OVER_BUDGET = 0.10       # final cost > quoted cost by more than 10%
LATE_AFTER_DAYS = 5      # more than 5 days past the promised ship date: a business call, ask the PMs


@dataclass
class Truth:
    job_number: str
    stage: str                    # last milestone reached on the as-of date
    phase: str                    # "early" = design not released yet, else "mid_late"
    ship_days_vs_promise: int     # how it really ends (+ = late)
    cost_overrun_pct: float       # (final cost - quoted cost) / quoted cost
    late: bool
    over_budget: bool
    at_risk: bool
    schedule_cause: str | None    # engineering | parts | build   (only when late)
    cost_cause: str | None        # engineering | build | material (only when over budget)

    def causes(self) -> set[str]:
        return {c for c in (self.schedule_cause, self.cost_cause) if c}


@lru_cache(maxsize=2)
def world(seed: int = C.SEED) -> World:
    return build_world(seed)


def company_rate(w: World) -> float:
    """Average cost of one hour of job time, the same idea as the warehouse's company rate."""
    cost = {e["employee_id"]: e["hourly_cost"] for e in w.employees}
    hours = money = 0.0
    for t in w.time_entries:
        if t["job_id"] is not None:
            hours += t["hours"]
            money += t["hours"] * cost[t["employee_id"]]
    return money / hours


def _stage(job, as_of: date) -> str:
    reached = [ms for ms, _ in C.MILESTONES if job.actual_ms.get(ms) and job.actual_ms[ms] <= as_of]
    return reached[-1] if reached else "not started"


@lru_cache(maxsize=2)
def books(seed: int = C.SEED) -> dict[int, dict]:
    """Each job's final cost as the books will show it: labor at each person's cost, and PO spend."""
    w = world(seed)
    cost = {e["employee_id"]: e["hourly_cost"] for e in w.employees}
    po_job = {p["po_id"]: p["job_id"] for p in w.purchase_orders}
    out: dict[int, dict] = {}
    for t in w.time_entries:
        if t["job_id"] is not None:
            out.setdefault(t["job_id"], {"labor": 0.0, "material": 0.0})["labor"] += t["hours"] * cost[t["employee_id"]]
    for line in w.po_lines:
        jid = po_job[line["po_id"]]
        if jid is not None:
            out.setdefault(jid, {"labor": 0.0, "material": 0.0})["material"] += line["qty"] * line["unit_cost"]
    return out


def truth_for(job, as_of: date, rate: float, spent: dict | None = None) -> Truth:
    a, p, est, act = job.actual_ms, job.planned, job.est, job.actual
    # --- schedule ---------------------------------------------------------
    ship_slip = (a["ship"] - job.promised_ship).days
    late = ship_slip > LATE_AFTER_DAYS
    design_slip = max(0, (a["design_release"] - p["design_release"]).days)
    parts_slip = max(0, (a["parts_complete"] - p["parts_complete"]).days - round(design_slip * 0.4))
    build_slip = max(0, ((a["internal_runoff"] - a["build_start"]) - (p["internal_runoff"] - p["build_start"])).days)
    days = {"engineering": design_slip, "parts": parts_slip, "build": build_slip}
    schedule_cause = max(days, key=days.get) if late and max(days.values()) > 0 else None
    # --- cost, as the books will show it (the warehouse's quoted cost: hours x company rate + material) ---
    eng_act, eng_est = act["ENG-MECH"] + act["ENG-CTRL"], est["eng_hours"]
    bld_act, bld_est = act["BUILD-MECH"] + act["BUILD-ELEC"], est["build_hours"]
    quoted = (est["eng_hours"] + est["build_hours"] + est["pm_hours"]) * rate + est["material_cost"]
    spent = spent or {"labor": (eng_act + bld_act + act["PM"]) * rate, "material": act["material_cost"]}
    final = spent["labor"] + spent["material"]
    overrun = (final - quoted) / quoted
    over = overrun > OVER_BUDGET
    dollars = {"engineering": (eng_act - eng_est) * rate, "build": (bld_act - bld_est) * rate,
               "material": spent["material"] - est["material_cost"]}
    cost_cause = max(dollars, key=dollars.get) if over else None
    stage = _stage(job, as_of)
    released = a["design_release"] <= as_of
    return Truth(job.job_number, stage, "mid_late" if released else "early", ship_slip, round(overrun, 4),
                 late, over, late or over, schedule_cause, cost_cause)


def answer_key(as_of: date, seed: int = C.SEED) -> dict[str, Truth]:
    """Every job open on the as-of date (PO received, not yet shipped), with how it really ends."""
    w = world(seed)
    rate, spent = company_rate(w), books(seed)
    return {j.job_number: truth_for(j, as_of, rate, spent.get(j.job_id)) for j in w.jobs
            if j.po_date <= as_of < j.actual_ms["ship"]}


def as_rows(key: dict[str, Truth]) -> list[dict]:
    return [asdict(t) for t in key.values()]
