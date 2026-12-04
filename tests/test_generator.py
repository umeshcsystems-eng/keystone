"""
Tests for the source-system simulator. They need no database.

They prove the three promises the rest of the project relies on:
  1. Determinism   - same seed, same world, every time, on every machine.
  2. No leakage    - an as-of snapshot never shows a fact from the future.
  3. Monotonic     - moving as-of forward only adds or updates, never removes.
"""
from datetime import date, datetime

import pytest

from generator.materialize import erp_snapshot, timekeeping_export
from generator.world import build_world

AS_OF = date(2026, 6, 30)


@pytest.fixture(scope="module")
def world():
    return build_world()


def test_world_is_deterministic(world):
    again = build_world()
    assert len(again.time_entries) == len(world.time_entries)
    assert again.time_entries[1000] == world.time_entries[1000]
    assert [j.job_number for j in again.jobs] == [j.job_number for j in world.jobs]


def test_snapshot_has_no_future_facts(world):
    snap = erp_snapshot(world, AS_OF)
    for table, (cols, rows) in snap.items():
        for row in rows:
            for col, val in zip(cols, row):
                if col in ("promised_ship_date", "planned_date", "promised_date", "period_end"):
                    continue          # plans and promises legitimately point into the future
                if isinstance(val, datetime):
                    assert val.date() <= AS_OF, f"{table}.{col} = {val} leaks the future"
                elif isinstance(val, date):
                    assert val <= AS_OF, f"{table}.{col} = {val} leaks the future"


def test_moving_forward_never_removes_rows(world):
    early, late = erp_snapshot(world, date(2025, 6, 30)), erp_snapshot(world, AS_OF)
    for table in early:
        assert len(late[table][1]) >= len(early[table][1]), table


def test_injected_issues_are_present(world):
    _, issues = timekeeping_export(world)
    kinds = {i["issue"] for i in issues}
    assert {"time_duplicate_row", "time_late_correction", "time_job_format_noise",
            "time_unknown_job", "time_hours_out_of_range", "time_after_termination"} <= kinds


def test_business_is_realistic(world):
    """Guard rails: if a config change breaks realism, fail loudly."""
    late = [(j.actual_ms["ship"] - j.promised_ship).days for j in world.jobs]
    on_time = sum(d <= 0 for d in late) / len(late)
    assert 0.3 < on_time < 0.8, f"on-time share {on_time:.0%} is unrealistic"
    assert 120 < len(world.jobs) < 220
