"""
Static configuration for the fictional company "Ridgeway Automation Co."

Everything here is invented. The *shape* of the business (engineer-to-order
custom machines, teams, platforms, cost structure) is modeled on what
custom-automation builders describe publicly; no real company data is used.
"""
from datetime import date

COMPANY_NAME = "Ridgeway Automation Co. (fictional)"
SEED = 1998                      # change for a different but equally realistic world
HISTORY_START = date(2024, 1, 1) # first day the source systems have data
LAST_PO_DATE = date(2027, 3, 31) # jobs keep arriving until here (future = invisible until as-of)
DEFAULT_AS_OF = date(2026, 11, 30)

# ---------------------------------------------------------------------------
# Teams: 14 teams in 6 departments. headcount, labor code charged to jobs,
# loaded hourly cost range (USD, wages + benefits + payroll tax).
# ---------------------------------------------------------------------------
TEAMS = {
    # team                      (department,        headcount, labor_code,   cost_low, cost_high)
    "Mechanical Engineering":   ("Engineering",          15, "ENG-MECH",    58, 82),
    "Controls Engineering":     ("Engineering",          14, "ENG-CTRL",    60, 85),
    "Service Engineering":      ("Engineering",           5, "SERVICE",     50, 70),
    "AI and Software":          ("Engineering",           4, "OVERHEAD",    65, 95),
    "Applications Engineering": ("Growth and Sales",      4, "OVERHEAD",    60, 80),
    "Mechanical Build":         ("Shop",                 16, "BUILD-MECH",  32, 46),
    "Electrical Build":         ("Shop",                 12, "BUILD-ELEC",  34, 48),
    "Manufacturing Operations": ("Shop",                  5, "BUILD-MECH",  36, 52),
    "Quality":                  ("Shop",                  3, "OVERHEAD",    38, 52),
    "Project Management":       ("Project Management",    6, "PM",          55, 78),
    "Growth and Sales":         ("Growth and Sales",      5, "OVERHEAD",    55, 90),
    "Finance":                  ("Finance",               3, "OVERHEAD",    45, 80),
    "Procurement":              ("Operations",            4, "OVERHEAD",    38, 55),
    "Human Resources":          ("Operations",            2, "OVERHEAD",    40, 60),
}
ANNUAL_TURNOVER = 0.08

# ---------------------------------------------------------------------------
# Machine types (pre-engineered platforms + custom). Hours are per $100k of
# quoted price. ctrl_share = share of engineering hours done by controls.
# risk = std-dev of the log overrun factor (bigger = more unpredictable).
# ---------------------------------------------------------------------------
MACHINE_TYPES = {
    #  name                          price_lo, price_hi, eng/100k, build/100k, material_pct, ctrl_share, weeks_lo, weeks_hi, risk, weight
    "Semi-Automated Station":       (150_000,   350_000,  170, 210, 0.42, 0.35, 14, 20, 0.10, 0.22),
    "Indexing Ring Assembly":       (350_000,   900_000,  185, 230, 0.44, 0.45, 22, 32, 0.14, 0.20),
    "Robotic Cell":                 (350_000, 1_000_000,  175, 200, 0.48, 0.55, 20, 30, 0.18, 0.18),
    "Test and Inspection System":   (250_000,   800_000,  210, 170, 0.38, 0.60, 18, 28, 0.16, 0.14),
    "Cartoner and Packaging":       (400_000, 1_200_000,  165, 235, 0.46, 0.40, 24, 34, 0.13, 0.10),
    "Wire Harness Assembly":        (300_000,   700_000,  190, 220, 0.43, 0.50, 20, 28, 0.15, 0.08),
    "Solar Test and Simulation":    (500_000, 1_500_000,  220, 160, 0.40, 0.70, 26, 36, 0.20, 0.08),
}
JOBS_PER_YEAR = 42
PROMISE_BUFFER_DAYS = 10     # sales promises ship dates with some float
QUOTE_WIN_RATE = 0.36
MARKUP_RANGE = (1.28, 1.48)      # quoted price / estimated cost
PM_SHARE = 0.08                  # PM hours as share of eng + build hours
SERVICE_HOURS = (40, 140)        # install and startup support after shipping

INDUSTRIES = {
    "Automotive": 0.22, "Medical Devices": 0.20, "Energy and Solar": 0.14,
    "Consumer Products": 0.18, "Electronics": 0.16, "Aerospace": 0.10,
}
CUSTOMER_COUNT = 70

# ---------------------------------------------------------------------------
# Purchased part categories: lead time range (calendar days), unit cost range,
# whether a late delivery blocks the build (critical), share of material spend.
# ---------------------------------------------------------------------------
PART_CATEGORIES = {
    #  category            lead_lo, lead_hi, cost_lo, cost_hi, critical, spend_share
    "Robot":               (56,  98, 18_000, 65_000, True,  0.16),
    "Vision System":       (28,  56,  4_000, 22_000, True,  0.08),
    "PLC and HMI":         (21,  56,  2_500, 15_000, True,  0.08),
    "Servo and Motion":    (28,  70,  1_200,  9_000, True,  0.14),
    "Pneumatics":          ( 7,  21,    80,  1_500, False, 0.07),
    "Sensors":             ( 7,  21,    60,  1_200, False, 0.06),
    "Electrical Hardware": ( 5,  18,    20,    900, False, 0.08),
    "Fasteners":           ( 3,   8,      1,     40, False, 0.02),
    "Raw Stock":           ( 5,  14,     50,  2_500, False, 0.09),
    "Machined Parts":      (14,  35,    150,  6_000, True,  0.17),
    "Conveyors":           (21,  42,  2_000, 14_000, False, 0.05),
}
VENDORS_PER_CATEGORY = 4

# Milestones in order, with planned position as a share of job duration.
MILESTONES = [
    ("kickoff",          0.03),
    ("design_review",    0.20),
    ("design_release",   0.35),
    ("build_start",      0.50),
    ("parts_complete",   0.62),
    ("internal_runoff",  0.84),
    ("fat",              0.92),   # factory acceptance test, with the customer
    ("ship",             1.00),
    ("sat",              None),   # site acceptance test, 2-5 weeks after ship
]

# Billing: share of contract invoiced at each trigger.
BILLING = [("po_received", 0.30), ("fat", 0.40), ("sat", 0.30)]

# Timekeeping labor codes (what the payroll/time system calls them).
LABOR_CODES = ["ENG-MECH", "ENG-CTRL", "BUILD-MECH", "BUILD-ELEC", "PM", "SERVICE", "OVERHEAD", "PTO"]

# Which teams supply each job labor code.
CODE_TEAMS = {
    "ENG-MECH":   ["Mechanical Engineering"],
    "ENG-CTRL":   ["Controls Engineering"],
    "BUILD-MECH": ["Mechanical Build", "Manufacturing Operations"],
    "BUILD-ELEC": ["Electrical Build"],
    "PM":         ["Project Management"],
    "SERVICE":    ["Service Engineering"],
}
PTO_RATE = 0.045                 # share of workdays an employee is on paid time off

# ---------------------------------------------------------------------------
# Deliberate data-quality problems. Real source data is messy; the warehouse's
# checks (Step 3) must catch every one of these. Rates are per eligible row.
# ---------------------------------------------------------------------------
ISSUES = {
    "time_duplicate_row":        0.002,   # same entry sent twice in one file
    "time_late_correction":      0.004,   # entry re-sent days later with new hours
    "time_job_format_noise":     0.010,   # ' j-24017 ' instead of 'J-24017'
    "time_unknown_job":          0.0008,  # typo'd job number that doesn't exist
    "time_hours_out_of_range":   0.0003,  # negative or > 16 hours
    "time_after_termination":    6,       # absolute count of entries after an employee left
    "po_received_before_order":  0.002,
    "po_missing_promised_date":  0.010,
    "item_missing_unit_cost":    0.010,
    "customer_duplicate_names":  2,       # absolute count of near-duplicate customers
}
