"""
One pipeline cycle: load the ERP, load new timekeeping files, rebuild the
marts, check health.

This is what a scheduler runs (hourly in production). Each part is isolated:
a failing ERP table doesn't stop the file load, and health always runs last,
so it reports on whatever actually happened.
"""
from __future__ import annotations


def run_cycle() -> dict:
    from .build import build_all
    from .erp import load_all as load_erp
    from .health import alert, run_checks
    from .timekeeping import load_all as load_files

    out: dict = {"erp_error": None}
    try:
        out["erp"] = load_erp()
        out["erp_rows"] = sum(r["rows"] for r in out["erp"])
    except SystemExit as exc:                 # load_all raises after recording failed tables
        out["erp"], out["erp_rows"], out["erp_error"] = [], None, str(exc)
    out["files"] = load_files()
    try:
        out["build"], out["build_error"] = build_all(), None
    except Exception as exc:                  # recorded in the run log as a failed 'build' run
        out["build"], out["build_error"] = [], str(exc).splitlines()[0]
    out["health"] = run_checks()
    out["alert"] = alert(out["health"])
    out["counts"] = {s: sum(r.status == s for r in out["health"]) for s in ("ok", "warn", "fail")}
    out["ok"] = (out["erp_error"] is None and not out["files"]["failed"]
                 and out["build_error"] is None and out["counts"]["fail"] == 0)
    return out
