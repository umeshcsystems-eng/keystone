"""
Builds the complete, deterministic history of the fictional company.

The world is generated ONCE, from a fixed seed, for the whole timeline
(including the future). Every fact carries the date it becomes true.
`materialize.py` then shows the source systems "as of" any date, which is
how we simulate a live ERP that changes every day.

Cause and effect is built in on purpose, so later analysis finds real signal:
  engineering overrun  -> late design release -> later purchase orders
  unreliable vendors   -> late critical parts -> late build -> late shipment
  late shipment        -> late FAT/SAT invoices -> cash arrives later
  optimistic PMs       -> early estimate-to-complete figures are too low
"""
from __future__ import annotations

import bisect
import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from faker import Faker

from . import config as C


# ---------------------------------------------------------------------------
# Calendar helpers
# ---------------------------------------------------------------------------
def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year, month + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def holidays(year: int) -> set[date]:
    return {
        date(year, 1, 1), date(year, 7, 4), date(year, 12, 24), date(year, 12, 25),
        _last_weekday(year, 5, 0),          # Memorial Day
        _nth_weekday(year, 9, 0, 1),        # Labor Day
        _nth_weekday(year, 11, 3, 4),       # Thanksgiving
    }


class Calendar:
    """Workdays between two dates, with fast counting via bisect."""

    def __init__(self, start: date, end: date):
        hol = set().union(*(holidays(y) for y in range(start.year, end.year + 1)))
        self.days: list[date] = []
        d = start
        while d <= end:
            if d.weekday() < 5 and d not in hol:
                self.days.append(d)
            d += timedelta(days=1)

    def between(self, a: date, b: date) -> list[date]:
        """Workdays in [a, b]."""
        return self.days[bisect.bisect_left(self.days, a): bisect.bisect_right(self.days, b)]

    def count(self, a: date, b: date) -> int:
        return max(0, bisect.bisect_right(self.days, b) - bisect.bisect_left(self.days, a))

    def next_workday(self, d: date) -> date:
        i = bisect.bisect_left(self.days, d)
        return self.days[min(i, len(self.days) - 1)]


def at(d: date, rng: random.Random, lo: int = 7, hi: int = 18) -> datetime:
    """A plausible business-hours timestamp on date d."""
    return datetime.combine(d, time(rng.randint(lo, hi), rng.randint(0, 59)))


# ---------------------------------------------------------------------------
# Entities
# ---------------------------------------------------------------------------
@dataclass
class Window:
    """Hours of one labor code spread evenly over the workdays in [start, end]."""
    code: str
    start: date
    end: date
    hours: float


@dataclass
class Job:
    job_id: int
    job_number: str
    quote_id: int
    customer_id: int
    machine_type: str
    description: str
    contract_value: float
    pm_employee_id: str
    po_date: date
    est: dict            # estimated hours / material at quote time
    actual: dict         # true final hours / material (hidden until incurred)
    planned: dict        # milestone -> planned date
    actual_ms: dict      # milestone -> actual date
    windows: list[Window] = field(default_factory=list)
    invoices: list[dict] = field(default_factory=list)
    forecasts: list[dict] = field(default_factory=list)
    created_at: datetime | None = None
    promised_ship: date | None = None   # date promised to the customer (planned ship + buffer)


@dataclass
class World:
    calendar: Calendar
    employees: list[dict]
    customers: list[dict]
    vendors: list[dict]
    items: list[dict]
    quotes: list[dict]
    jobs: list[Job]
    bom_lines: list[dict]
    purchase_orders: list[dict]
    po_lines: list[dict]
    time_entries: list[dict]      # clean truth, one row per employee/job/day/code
    issue_log: list[dict]         # every injected data-quality problem (the "answer key")


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------
class WorldBuilder:
    def __init__(self, seed: int = C.SEED):
        self.rng = random.Random(seed)
        Faker.seed(seed)
        self.fake = Faker("en_US")
        self.horizon_end = C.LAST_PO_DATE + timedelta(days=420)
        self.cal = Calendar(C.HISTORY_START, self.horizon_end)
        self.issue_log: list[dict] = []

    # -- people ---------------------------------------------------------------
    def build_employees(self) -> list[dict]:
        rng, emps, n = self.rng, [], 1001

        def hire(team: str, hire_date: date) -> dict:
            nonlocal n
            dept, _, code, lo, hi = C.TEAMS[team]
            e = {
                "employee_id": f"E{n}", "full_name": self.fake.name(), "team": team,
                "department": dept, "home_labor_code": code,
                "hourly_cost": round(rng.uniform(lo, hi), 2),
                "hire_date": hire_date, "termination_date": None,
            }
            n += 1
            emps.append(e)
            return e

        for team, (_, headcount, *_rest) in C.TEAMS.items():
            for _ in range(headcount):
                hire(team, C.HISTORY_START - timedelta(days=rng.randint(60, 6500)))

        # Turnover: people leave during the year and are replaced 1-2 months later.
        year = C.HISTORY_START.year
        while date(year, 1, 1) <= self.horizon_end:
            for e in list(emps):
                if e["termination_date"] or e["hire_date"] > date(year, 12, 31):
                    continue
                if rng.random() < C.ANNUAL_TURNOVER:
                    leave = date(year, 1, 1) + timedelta(days=rng.randint(0, 364))
                    if leave <= e["hire_date"] or leave > self.horizon_end:
                        continue
                    e["termination_date"] = leave
                    hire(e["team"], leave + timedelta(days=rng.randint(30, 75)))
            year += 1
        return emps

    def active(self, team: str, d: date) -> list[dict]:
        return [e for e in self.by_team[team]
                if e["hire_date"] <= d and (e["termination_date"] is None or e["termination_date"] > d)]

    # -- customers, vendors, items -------------------------------------------
    def build_customers(self) -> list[dict]:
        rng, out = self.rng, []
        inds, weights = zip(*C.INDUSTRIES.items())
        suffixes = ["Inc.", "LLC", "Corp.", "Industries", "Manufacturing", "Technologies", "Group"]
        for i in range(C.CUSTOMER_COUNT):
            name = f"{self.fake.last_name()} {rng.choice(suffixes)}"
            out.append({
                "customer_id": 100 + i, "name": name,
                "industry": rng.choices(inds, weights)[0],
                "state": rng.choice(["OH", "MI", "PA", "IN", "IL", "NY", "TX", "CA", "MA", "NC", "WI", "MN"]),
                "payment_terms_days": rng.choice([30, 30, 45, 60]),
                "created_date": C.HISTORY_START - timedelta(days=rng.randint(0, 3000)),
            })
        # Injected issue: the same customer entered twice with a slightly different name.
        for orig in rng.sample(out[:30], C.ISSUES["customer_duplicate_names"]):
            dup = dict(orig, customer_id=100 + len(out),
                       name=orig["name"].replace(".", "").replace("Inc", "Incorporated"),
                       created_date=date(2025, rng.randint(1, 12), rng.randint(1, 28)))
            if dup["name"] == orig["name"]:
                dup["name"] = orig["name"] + " "      # trailing space variant
            out.append(dup)
            self.issue_log.append({"issue": "customer_duplicate_names", "table": "customers",
                                   "key": dup["customer_id"], "detail": f"duplicate of {orig['customer_id']}"})
        # Repeat business is concentrated: a few big customers place most orders.
        ranks = list(range(1, C.CUSTOMER_COUNT + 1))
        rng.shuffle(ranks)
        for c, r in zip(out, ranks):
            c["_weight"] = 1 / r ** 0.8
        for c in out[C.CUSTOMER_COUNT:]:
            c["_weight"] = 0.0                       # duplicates never get new orders
        return out

    def build_vendors_items(self) -> tuple[list[dict], list[dict]]:
        rng, vendors, items = self.rng, [], []
        vid, iid = 500, 10000
        for cat, (lead_lo, lead_hi, cost_lo, cost_hi, critical, _share) in C.PART_CATEGORIES.items():
            cat_vendors = []
            for k in range(C.VENDORS_PER_CATEGORY):
                # One vendor per category is chronically late; one is excellent.
                profile = ["late", "good", "average", "average"][k]
                mean_delay, sd = {"late": (11, 9), "good": (-1, 2), "average": (3, 5)}[profile]
                v = {"vendor_id": vid, "name": f"{self.fake.company()}",
                     "category": cat, "payment_terms_days": rng.choice([30, 45, 60]),
                     "_mean_delay": mean_delay, "_sd_delay": sd, "_profile": profile}
                vendors.append(v)
                cat_vendors.append(v)
                vid += 1
            prefix = "".join(w[0] for w in cat.split())[:2].upper()
            for _ in range(45):
                cost = math.exp(rng.uniform(math.log(cost_lo), math.log(cost_hi)))
                item = {"item_id": iid, "part_number": f"{prefix}-{iid}",
                        "description": f"{cat} {self.fake.bothify('model ??-###').upper()}",
                        "category": cat, "unit_cost": round(cost, 2),
                        "preferred_vendor_id": rng.choice(cat_vendors)["vendor_id"],
                        "_lead": rng.randint(lead_lo, lead_hi), "_critical": critical}
                if rng.random() < C.ISSUES["item_missing_unit_cost"]:
                    item["_missing_cost"] = True
                    self.issue_log.append({"issue": "item_missing_unit_cost", "table": "items",
                                           "key": iid, "detail": "unit_cost NULL in ERP"})
                items.append(item)
                iid += 1
        return vendors, items

    # -- quotes and jobs --------------------------------------------------------
    def _pick_type(self) -> str:
        names = list(C.MACHINE_TYPES)
        return self.rng.choices(names, [C.MACHINE_TYPES[n][9] for n in names])[0]

    def _estimate(self, mtype: str, price: float) -> dict:
        p = C.MACHINE_TYPES[mtype]
        rng, k = self.rng, price / 100_000
        eng = k * p[2] * rng.gauss(1, 0.08)
        build = k * p[3] * rng.gauss(1, 0.08)
        return {"eng_hours": round(eng), "build_hours": round(build),
                "pm_hours": round((eng + build) * C.PM_SHARE),
                "material_cost": round(price * p[4] * rng.gauss(1, 0.05), -2)}

    def build_quotes_and_jobs(self) -> tuple[list[dict], list[Job]]:
        rng = self.rng
        # Job arrivals: a Poisson process with a little seasonality (busier in spring and fall).
        po_dates, d = [], C.HISTORY_START + timedelta(days=rng.randint(3, 10))
        while d <= C.LAST_PO_DATE:
            po_dates.append(d)
            season = 1 + 0.25 * math.sin((d.timetuple().tm_yday / 365) * 4 * math.pi)
            d += timedelta(days=max(1, round(rng.expovariate(C.JOBS_PER_YEAR * season / 365))))

        customers = [c for c in self.customers if c["_weight"] > 0]
        cweights = [c["_weight"] for c in customers]
        sales = self.by_team["Growth and Sales"] + self.by_team["Applications Engineering"]
        quotes, jobs = [], []

        def new_quote(qdate: date, won: bool, decision: date) -> dict:
            mtype = self._pick_type()
            lo, hi = C.MACHINE_TYPES[mtype][:2]
            price = round(math.exp(rng.uniform(math.log(lo), math.log(hi))), -3)
            reps = [e for e in sales if e["hire_date"] <= qdate and
                    (e["termination_date"] is None or e["termination_date"] > qdate)]
            q = {"quote_id": len(quotes) + 1, "customer_id": rng.choices(customers, cweights)[0]["customer_id"],
                 "machine_type": mtype, "quoted_price": price, "est": self._estimate(mtype, price),
                 "quote_date": qdate, "decision_date": decision, "won": won,
                 "sales_rep_id": rng.choice(reps)["employee_id"]}
            quotes.append(q)
            return q

        for po in po_dates:
            qdate = po - timedelta(days=rng.randint(21, 70))
            q = new_quote(max(qdate, C.HISTORY_START - timedelta(days=60)), True, po)
            jobs.append(self._make_job(q, po))
        # Lost quotes, spread over the same period.
        n_lost = round(len(po_dates) * (1 / C.QUOTE_WIN_RATE - 1))
        span = (C.LAST_PO_DATE - C.HISTORY_START).days
        for _ in range(n_lost):
            qd = C.HISTORY_START - timedelta(days=30) + timedelta(days=rng.randint(0, span))
            new_quote(qd, False, qd + timedelta(days=rng.randint(14, 90)))

        quotes.sort(key=lambda q: (q["quote_date"], q["quote_id"]))
        per_year: dict[int, int] = defaultdict(int)
        for q in quotes:
            per_year[q["quote_date"].year] += 1
            q["quote_number"] = f"Q-{q['quote_date']:%y}-{per_year[q['quote_date'].year]:04d}"
        return quotes, jobs

    def _make_job(self, q: dict, po: date) -> Job:
        rng, cal = self.rng, self.cal
        mtype, price = q["machine_type"], q["quoted_price"]
        p = C.MACHINE_TYPES[mtype]
        risk = p[8]
        year_seq = sum(1 for j in self.jobs_tmp if j.po_date.year == po.year) + 1
        job_number = f"J-{po:%y}{year_seq:03d}"

        weeks = rng.uniform(p[6], p[7]) * (price / ((p[0] + p[1]) / 2)) ** 0.15
        dur = round(weeks * 7)
        planned = {}
        for ms, share in C.MILESTONES:
            planned[ms] = cal.next_workday(po + timedelta(days=round(dur * share))) if share is not None else None
        planned["sat"] = cal.next_workday(planned["ship"] + timedelta(days=21))

        # True outcome factors (hidden). Log-normal: usually a bit over, sometimes much over.
        eng_f = rng.lognormvariate(0.06, risk)
        build_f = rng.lognormvariate(0.05, risk * 0.8)
        mat_f = rng.lognormvariate(0.03, 0.06)
        est = q["est"]
        ctrl = p[5]
        actual = {
            "ENG-MECH": est["eng_hours"] * (1 - ctrl) * eng_f,
            "ENG-CTRL": est["eng_hours"] * ctrl * eng_f,
            "BUILD-MECH": est["build_hours"] * 0.62 * build_f,
            "BUILD-ELEC": est["build_hours"] * 0.38 * build_f,
            "SERVICE": rng.uniform(*C.SERVICE_HOURS),
            "material_cost": est["material_cost"] * mat_f,
        }
        actual["PM"] = (actual["ENG-MECH"] + actual["ENG-CTRL"] + actual["BUILD-MECH"]
                        + actual["BUILD-ELEC"]) * C.PM_SHARE * rng.gauss(1, 0.1)

        a = {"kickoff": cal.next_workday(planned["kickoff"] + timedelta(days=rng.randint(0, 3)))}
        design_days = (planned["design_release"] - planned["kickoff"]).days
        slip = max(-3, (eng_f - 1) * design_days * 0.9 + rng.gauss(0, 4))
        a["design_review"] = cal.next_workday(planned["design_review"] + timedelta(days=round(slip * 0.5)))
        a["design_release"] = cal.next_workday(planned["design_release"] + timedelta(days=round(slip)))

        pm_pool = self.active("Project Management", po) or self.by_team["Project Management"]
        job = Job(job_id=len(self.jobs_tmp) + 1, job_number=job_number, quote_id=q["quote_id"],
                  customer_id=q["customer_id"], machine_type=mtype,
                  description=f"{mtype} for {self._product()}", contract_value=price,
                  pm_employee_id=rng.choice(pm_pool)["employee_id"], po_date=po,
                  est=est, actual=actual, planned=planned, actual_ms=a,
                  created_at=at(po, rng))
        job.promised_ship = cal.next_workday(planned["ship"] + timedelta(days=C.PROMISE_BUFFER_DAYS))
        self.jobs_tmp.append(job)

        # Purchasing happens here because parts arrival drives the rest of the schedule.
        last_receipt = self._purchase(job, mtype)
        a["parts_complete"] = cal.next_workday(max(planned["parts_complete"] + timedelta(days=round(slip * 0.4)),
                                                   last_receipt + timedelta(days=1)))
        a["build_start"] = cal.next_workday(max(planned["build_start"] + timedelta(days=round(slip * 0.8)),
                                                a["design_release"] + timedelta(days=10)))
        build_span = (planned["internal_runoff"] - planned["build_start"]).days
        a["internal_runoff"] = cal.next_workday(max(
            a["build_start"] + timedelta(days=round(build_span * build_f + rng.gauss(0, 3))),
            a["parts_complete"] + timedelta(days=8)))
        # Teams claw back part of any slip with overtime and parallel work before FAT.
        slip_at_runoff = (a["internal_runoff"] - planned["internal_runoff"]).days
        recovered = round(max(0, slip_at_runoff) * rng.uniform(0.3, 0.6))
        a["fat"] = cal.next_workday(a["internal_runoff"] + (planned["fat"] - planned["internal_runoff"])
                                    - timedelta(days=recovered) + timedelta(days=rng.randint(0, 4)))
        a["ship"] = cal.next_workday(a["fat"] + (planned["ship"] - planned["fat"])
                                     + timedelta(days=rng.randint(-2, 8)))
        a["sat"] = cal.next_workday(a["ship"] + timedelta(days=rng.randint(14, 35)))

        self._labor_windows(job)
        self._invoices(job)
        self._forecasts(job)
        return job

    def _product(self) -> str:
        return self.rng.choice([
            "circuit breaker assembly", "catheter tubing insertion", "battery cell testing",
            "solar module inspection", "automotive sensor assembly", "syringe packaging",
            "connector crimping", "valve leak testing", "razor cartridge assembly",
            "wire harness termination", "PCB functional test", "earring back assembly",
            "airbag inflator inspection", "micro check valve assembly", "aerospace fastener sorting"])

    def _purchase(self, job: Job, mtype: str) -> date:
        """Create BOM lines and POs for a job. Returns the date the last part arrives."""
        rng, a = self.rng, job.actual_ms
        target = job.actual["material_cost"]
        shares = {c: v[5] for c, v in C.PART_CATEGORIES.items()}
        if mtype in ("Semi-Automated Station", "Test and Inspection System", "Solar Test and Simulation"):
            shares["Robot"] *= 0.3            # fewer robots on these machine types
        if mtype == "Robotic Cell":
            shares["Robot"] *= 1.8
        total_share = sum(shares.values())
        buyers = self.active("Procurement", job.po_date) or self.by_team["Procurement"]
        by_cat_items = defaultdict(list)
        for it in self.items:
            by_cat_items[it["category"]].append(it)

        last_receipt = a["design_release"]
        for cat, share in shares.items():
            budget = target * share / total_share
            long_lead = cat in ("Robot", "Vision System", "PLC and HMI", "Servo and Motion")
            order_date = (a["kickoff"] + timedelta(days=rng.randint(3, 10)) if long_lead
                          else a["design_release"] + timedelta(days=rng.randint(2, 14)))
            lines_by_vendor = defaultdict(list)
            spent = 0.0
            while spent < budget * 0.97:
                it = rng.choice(by_cat_items[cat])
                max_qty = max(1, int((budget - spent) / it["unit_cost"]))
                qty = 1 if it["unit_cost"] > 5000 else rng.randint(1, min(max_qty, 60))
                if it["unit_cost"] * qty > (budget - spent) * 1.6 and spent > 0:
                    break
                vendor_id = it["preferred_vendor_id"] if rng.random() < 0.8 else rng.choice(
                    [v for v in self.vendors if v["category"] == cat])["vendor_id"]
                lines_by_vendor[vendor_id].append((it, qty))
                spent += it["unit_cost"] * qty
                self.bom_lines.append({"bom_line_id": len(self.bom_lines) + 1, "job_id": job.job_id,
                                       "item_id": it["item_id"], "qty": qty,
                                       "created_date": order_date - timedelta(days=rng.randint(1, 3))})
            for vendor_id, lines in lines_by_vendor.items():
                v = self.vendor_by_id[vendor_id]
                po_id = len(self.purchase_orders) + 1
                po_number = f"PO-{order_date:%y}-{po_id:05d}"
                self.purchase_orders.append({
                    "po_id": po_id, "po_number": po_number, "vendor_id": vendor_id, "job_id": job.job_id,
                    "buyer_employee_id": rng.choice(buyers)["employee_id"], "order_date": order_date})
                for it, qty in lines:
                    promised = order_date + timedelta(days=it["_lead"] + rng.randint(-3, 3))
                    received = promised + timedelta(days=round(rng.gauss(v["_mean_delay"], v["_sd_delay"])))
                    received = max(received, order_date + timedelta(days=1))
                    line = {"po_line_id": len(self.po_lines) + 1, "po_id": po_id, "item_id": it["item_id"],
                            "qty": qty, "unit_cost": round(it["unit_cost"] * rng.gauss(1, 0.04), 2),
                            "promised_date": promised, "received_date": received}
                    if rng.random() < C.ISSUES["po_missing_promised_date"]:
                        line["_missing_promised"] = True
                        self.issue_log.append({"issue": "po_missing_promised_date", "table": "po_lines",
                                               "key": line["po_line_id"], "detail": "promised_date NULL"})
                    if rng.random() < C.ISSUES["po_received_before_order"]:
                        line["_bad_received"] = order_date - timedelta(days=rng.randint(3, 40))
                        self.issue_log.append({"issue": "po_received_before_order", "table": "po_lines",
                                               "key": line["po_line_id"], "detail": "received_date < order_date"})
                    self.po_lines.append(line)
                    self.job_lines[job.job_id].append(line)
                    last_receipt = max(last_receipt, received)
        return last_receipt

    def _labor_windows(self, job: Job) -> None:
        a, h = job.actual_ms, job.actual
        build_span = (a["internal_runoff"] - a["build_start"]).days
        elec_start = a["build_start"] + timedelta(days=round(build_span * 0.25))
        job.windows = [
            Window("ENG-MECH", a["kickoff"], a["design_release"], h["ENG-MECH"] * 0.85),
            Window("ENG-MECH", a["build_start"], a["fat"], h["ENG-MECH"] * 0.15),
            Window("ENG-CTRL", a["kickoff"], a["design_release"], h["ENG-CTRL"] * 0.55),
            Window("ENG-CTRL", a["build_start"], a["fat"], h["ENG-CTRL"] * 0.45),
            Window("BUILD-MECH", a["build_start"], a["internal_runoff"], h["BUILD-MECH"] * 0.90),
            Window("BUILD-MECH", a["internal_runoff"], a["ship"], h["BUILD-MECH"] * 0.10),
            Window("BUILD-ELEC", elec_start, a["internal_runoff"], h["BUILD-ELEC"] * 0.80),
            Window("BUILD-ELEC", a["internal_runoff"], a["ship"], h["BUILD-ELEC"] * 0.20),
            Window("PM", a["kickoff"], a["sat"], h["PM"]),
            Window("SERVICE", a["ship"], a["sat"] + timedelta(days=10), h["SERVICE"]),
        ]

    def hours_done(self, job: Job, code_prefix: str, d: date) -> float:
        """True hours incurred on a job by date d for codes starting with prefix."""
        total = 0.0
        for w in job.windows:
            if not w.code.startswith(code_prefix):
                continue
            n = self.cal.count(w.start, w.end)
            if n:
                total += w.hours * self.cal.count(w.start, min(d, w.end)) / n
        return total

    def _invoices(self, job: Job) -> None:
        rng = self.rng
        terms = next(c["payment_terms_days"] for c in self.customers if c["customer_id"] == job.customer_id)
        trigger_dates = {"po_received": job.po_date, "fat": job.actual_ms["fat"], "sat": job.actual_ms["sat"]}
        for trigger, share in C.BILLING:
            inv = self.cal.next_workday(trigger_dates[trigger] + timedelta(days=rng.randint(1, 4)))
            paid = inv + timedelta(days=max(5, round(terms + rng.gauss(4, 9))))
            job.invoices.append({"trigger": trigger, "invoice_date": inv,
                                 "amount": round(job.contract_value * share, 2), "paid_date": paid})

    def _forecasts(self, job: Job) -> None:
        """Monthly estimate-to-complete entered by the PM. Early months are optimistic."""
        rng, a = self.rng, job.actual_ms
        m = date(a["kickoff"].year, a["kickoff"].month, 1)
        total_eng = job.actual["ENG-MECH"] + job.actual["ENG-CTRL"]
        total_build = job.actual["BUILD-MECH"] + job.actual["BUILD-ELEC"]
        while True:
            nxt = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
            month_end = nxt - timedelta(days=1)
            if month_end >= a["ship"]:
                break
            if month_end >= a["kickoff"]:
                progress = min(1.0, (month_end - a["kickoff"]).days / max(1, (a["ship"] - a["kickoff"]).days))
                bias = (0.78 + 0.22 * progress) * rng.gauss(1, 0.06)     # optimism fades as the job matures
                rem_eng = max(0.0, total_eng - self.hours_done(job, "ENG", month_end))
                rem_build = max(0.0, total_build - self.hours_done(job, "BUILD", month_end))
                received = sum(l["qty"] * l["unit_cost"] for l in self.job_lines[job.job_id]
                               if l["received_date"] <= month_end)
                rem_mat = max(0.0, job.actual["material_cost"] - received)
                job.forecasts.append({
                    "period_end": month_end, "entered_date": self.cal.next_workday(month_end + timedelta(days=3)),
                    "etc_eng_hours": round(rem_eng * bias, 1), "etc_build_hours": round(rem_build * bias, 1),
                    "etc_material_cost": round(rem_mat * bias, -2)})
            m = nxt

    # -- timekeeping ------------------------------------------------------------
    def build_time_entries(self) -> list[dict]:
        rng, cal = self.rng, self.cal
        need = defaultdict(lambda: defaultdict(float))       # day -> (job_id, code) -> hours
        for job in self.jobs:
            for w in job.windows:
                days = cal.between(w.start, w.end)
                for d in days:
                    need[d][(job.job_id, w.code)] += w.hours / len(days)

        core: dict[tuple[int, str], list[str]] = {}          # the same few people work a job
        emp_by_id = {e["employee_id"]: e for e in self.employees}
        last_day = max(need) if need else C.HISTORY_START
        out = []
        for d in cal.between(C.HISTORY_START, last_day):
            load: dict[str, float] = defaultdict(float)
            booked: dict[tuple[str, int, str], float] = defaultdict(float)
            active = [e for e in self.employees if e["hire_date"] <= d and
                      (e["termination_date"] is None or e["termination_date"] > d)]
            pto = {e["employee_id"] for e in active if rng.random() < C.PTO_RATE}
            for (job_id, code), hours in sorted(need.get(d, {}).items()):
                pool = [e for t in C.CODE_TEAMS[code] for e in self.active(t, d) if e["employee_id"] not in pto]
                if not pool:
                    continue
                key = (job_id, code)
                members = [m for m in core.get(key, []) if m in {p["employee_id"] for p in pool}]
                want = {"ENG-MECH": 3, "ENG-CTRL": 2, "BUILD-MECH": 4, "BUILD-ELEC": 3, "PM": 1, "SERVICE": 2}[code]
                while len(members) < min(want, len(pool)):
                    cand = rng.choice(pool)["employee_id"]
                    if cand not in members:
                        members.append(cand)
                core[key] = members
                remaining = hours
                for m in sorted(members, key=lambda x: load[x]):
                    take = min(remaining, max(0.0, 9.0 - load[m]))
                    if take > 0:
                        booked[(m, job_id, code)] += take
                        load[m] += take
                        remaining -= take
                for e in sorted(pool, key=lambda e: load[e["employee_id"]]):   # overflow, max 11 h/day
                    if remaining <= 0.01:
                        break
                    m = e["employee_id"]
                    take = min(remaining, max(0.0, 11.0 - load[m]))
                    if take > 0:
                        booked[(m, job_id, code)] += take
                        load[m] += take
                        remaining -= take
                self.unstaffed_hours += max(0.0, remaining)    # demand the team could not cover

            emp_total: dict[str, float] = defaultdict(float)
            for (emp, job_id, code), hours in booked.items():
                h = round(hours * 4) / 4
                if h >= 0.25:
                    out.append(self._entry(emp, d, job_id, code, h))
                    emp_total[emp] += h
            for e in active:
                eid = e["employee_id"]
                if eid in pto:
                    out.append(self._entry(eid, d, None, "PTO", 8.0))
                    continue
                overhead = round(max(0.0, 8.0 - emp_total[eid]) * 4) / 4
                if overhead >= 0.25:
                    out.append(self._entry(eid, d, None, "OVERHEAD", overhead))
        return out

    def _entry(self, emp: str, d: date, job_id: int | None, code: str, hours: float) -> dict:
        self._entry_seq += 1
        lag = self.rng.choices([0, 1, 2, 3], [0.70, 0.22, 0.06, 0.02])[0]
        return {"entry_id": self._entry_seq, "employee_id": emp, "work_date": d,
                "job_id": job_id, "labor_code": code, "hours": hours,
                "submitted_at": at(d + timedelta(days=lag), self.rng, 15, 23)}

    # -- orchestration ----------------------------------------------------------
    def build(self) -> World:
        self.employees = self.build_employees()
        self.by_team = defaultdict(list)
        for e in self.employees:
            self.by_team[e["team"]].append(e)
        self.customers = self.build_customers()
        self.vendors, self.items = self.build_vendors_items()
        self.vendor_by_id = {v["vendor_id"]: v for v in self.vendors}
        self.bom_lines, self.purchase_orders, self.po_lines = [], [], []
        self.job_lines: dict[int, list[dict]] = defaultdict(list)
        self.jobs_tmp: list[Job] = []
        self.quotes, self.jobs = self.build_quotes_and_jobs()
        self._entry_seq = 0
        self.unstaffed_hours = 0.0
        time_entries = self.build_time_entries()
        return World(self.cal, self.employees, self.customers, self.vendors, self.items,
                     self.quotes, self.jobs, self.bom_lines, self.purchase_orders, self.po_lines,
                     time_entries, self.issue_log)




def build_world(seed: int = C.SEED) -> World:
    return WorldBuilder(seed).build()
