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
