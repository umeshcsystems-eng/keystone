"""Step 8.1: the answer key and the grader (no database needed)."""
from datetime import date

from jobwatch.grade import grade
from jobwatch.key import Truth, answer_key, world

AS_OF = date(2026, 6, 30)


def test_key_is_deterministic():
    assert answer_key(AS_OF) == answer_key(AS_OF)


def test_key_holds_only_open_jobs():
    key = answer_key(AS_OF)
    jobs = {j.job_number: j for j in world().jobs}
    assert key, "expected open jobs on the as-of date"
    for job_number in key:
        j = jobs[job_number]
        assert j.po_date <= AS_OF < j.actual_ms["ship"]


def test_causes_only_when_at_risk():
    for t in answer_key(AS_OF).values():
        assert t.at_risk == (t.late or t.over_budget)
        assert (t.schedule_cause is not None) <= t.late
        assert (t.cost_cause is not None) == t.over_budget


def _truth(job, at_risk, cause=None):
    return Truth(job, "build_start", "mid_late", 9 if at_risk else -3, 0.0, at_risk, False, at_risk, cause, None)


def test_grader_counts_and_causes():
    key = {"J-1": _truth("J-1", True, "parts"), "J-2": _truth("J-2", True, "build"),
           "J-3": _truth("J-3", False), "J-4": _truth("J-4", False)}
    det = {"as_of": "2026-06-30", "jobs": {
        "J-1": {"at_risk": True, "causes": ["parts"]},      # right job, right cause
        "J-2": {"at_risk": True, "causes": ["engineering"]},  # right job, wrong cause
        "J-3": {"at_risk": True, "causes": ["parts"]},      # false alarm
        # J-4 skipped: counts as not flagged (true negative)
    }}
    s = grade(det, key)
    assert (s.tp, s.fp, s.fn, s.tn, s.cause_hits) == (2, 1, 0, 1, 1)
    assert round(s.precision, 3) == 0.667 and s.recall == 1.0 and s.cause_accuracy == 0.5


# ----------------------------------------------------------------------------- Step 8.2: tools
from datetime import date as _date

from jobwatch import tools


def _job(**over):
    base = dict(current_stage="build", promised_ship_date=_date(2026, 3, 20))
    plan = {"kickoff": "2025-10-01", "design_release": "2025-12-01", "build_start": "2026-01-05",
            "parts_complete": "2026-01-20", "runoff": "2026-02-20", "fat": "2026-03-01", "ship": "2026-03-10"}
    for k, v in plan.items():
        base[f"{k}_planned"] = _date.fromisoformat(v)
        base[f"{k}_actual"] = None
    base.update(over)
    return base


def test_schedule_facts_carries_the_current_slip_forward():
    j = _job(kickoff_actual=_date(2025, 10, 1), design_release_actual=_date(2025, 12, 15))   # released 14 days late
    f = tools.schedule_facts(j, as_of=_date(2026, 1, 1))
    assert f["buffer_days"] == 10                       # promised 20 Mar, planned 10 Mar
    assert f["current_slip_days"] == 14
    assert f["projected_days_vs_promise_if_nothing_recovered"] == 4   # 10 Mar + 14 days = 24 Mar
    assert f["slip_measured_at"] == "design_release" and not f["slip_is_still_growing"]
    assert f["milestones"][1]["status"] == "done 14 days late"


def test_schedule_facts_counts_an_overdue_milestone_as_slip():
    j = _job(kickoff_actual=_date(2025, 10, 1))         # design release planned 1 Dec, still not done
    f = tools.schedule_facts(j, as_of=_date(2025, 12, 21))
    assert f["milestones"][1]["status"] == "overdue by 20 days"
    assert f["current_slip_days"] == 20 and f["projected_days_vs_promise_if_nothing_recovered"] == 10
    assert f["slip_is_still_growing"]


def test_tools_refuse_bad_requests_before_touching_the_database():
    import pytest
    for name, args, msg in [("drop_table", {}, "unknown tool"),
                            ("get_parts", {}, "missing"),
                            ("get_parts", {"job_number": "J-1", "sql": "x"}, "unexpected")]:
        with pytest.raises(tools.ToolRefused, match=msg):
            tools.call(name, args, _date(2026, 1, 1))


def test_every_tool_has_a_spec_and_an_implementation():
    assert tools.NAMES == set(tools.IMPL)
    for spec in tools.SPECS:
        assert len(spec["description"]) > 80, f"{spec['name']}: the model needs a real description"
