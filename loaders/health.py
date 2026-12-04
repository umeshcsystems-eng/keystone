"""
Health checks: is every pipeline running, complete and current?

Each check returns results with a status:
  ok    - all good
  warn  - needs attention soon (e.g. the loader is behind)
  fail  - something is broken or data is wrong (e.g. a load failed)

Results are saved to ops.health_results (history) and printed. If anything
fails, the command exits with code 1, so a scheduler or CI job notices, and an
alert is posted to ALERT_WEBHOOK_URL if one is configured (Slack, Teams, etc.).
"""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass

import psycopg

from .erp import TABLES, source_columns
from .timekeeping import LANDING, sha256_of

STUCK_AFTER_MINUTES = 30
ERP_WARN_HOURS, ERP_FAIL_HOURS = 2, 26          # ERP is meant to load hourly
FILES_WARN_HOURS, FILES_FAIL_HOURS = 26, 50     # timekeeping is meant to load daily


@dataclass
class Result:
    check: str
    subject: str
    status: str
    detail: str


def check_stuck_runs(wh: psycopg.Connection) -> list[Result]:
    rows = wh.execute(
        "SELECT run_id, pipeline, source_object FROM ops.load_runs "
        "WHERE status = 'running' AND started_at < now() - make_interval(mins => %s)",
        (STUCK_AFTER_MINUTES,)).fetchall()
    if not rows:
        return [Result("stuck_runs", "all pipelines", "ok", "no run has been 'running' too long")]
    return [Result("stuck_runs", f"{p}:{s}", "fail", f"run {r} still 'running' after {STUCK_AFTER_MINUTES} min")
            for r, p, s in rows]


def check_last_success(wh: psycopg.Connection, pipeline: str, warn_h: int, fail_h: int) -> Result:
    age = wh.execute(
        "SELECT extract(epoch FROM now() - max(finished_at)) / 3600 FROM ops.load_runs "
        "WHERE pipeline = %s AND status = 'succeeded'", (pipeline,)).fetchone()[0]
    if age is None:
        return Result("last_success_age", pipeline, "fail", "never loaded successfully")
    age = float(age)
    status = "fail" if age > fail_h else "warn" if age > warn_h else "ok"
    return Result("last_success_age", pipeline, status, f"last successful load {age:.1f} h ago")


def check_erp_tables(wh: psycopg.Connection, erp: psycopg.Connection) -> list[Result]:
    """Per table: did the latest run fail? Is the warehouse behind? Do the key counts reconcile?"""
    out = []
    for table in TABLES:
        latest = wh.execute(
            "SELECT status, coalesce(error, '') FROM ops.load_runs WHERE pipeline = 'erp' AND source_object = %s "
            "ORDER BY run_id DESC LIMIT 1", (table,)).fetchone()
        if latest and latest[0] == "failed":
            out.append(Result("erp_table", table, "fail", f"latest load failed: {latest[1][:120]}"))
            continue
        wm = wh.execute("SELECT high_watermark FROM ops.watermarks WHERE pipeline = 'erp' AND source_object = %s",
                        (table,)).fetchone()
        if not wm:
            out.append(Result("erp_table", table, "fail", "never loaded"))
            continue
        behind = erp.execute(f"SELECT count(*) FROM erp.{table} WHERE updated_at > %s", (wm[0],)).fetchone()[0]
        if behind:
            out.append(Result("erp_table", table, "warn", f"{behind:,} source rows changed since the last load"))
            continue
        _, pk = source_columns(erp, table)
        source_keys = erp.execute(f"SELECT count(*) FROM erp.{table}").fetchone()[0]
        raw_keys = wh.execute(f"SELECT count(*) FROM (SELECT DISTINCT {', '.join(pk)} FROM raw.erp_{table}) k"
                              ).fetchone()[0]
        if source_keys == raw_keys:
            out.append(Result("erp_table", table, "ok", f"current; {raw_keys:,} keys reconcile with source"))
        else:
            out.append(Result("erp_table", table, "fail",
                              f"key count mismatch: source {source_keys:,}, raw {raw_keys:,}"))
    erp.rollback()
    return out


def check_timekeeping_files(wh: psycopg.Connection) -> list[Result]:
    manifest = dict(wh.execute("SELECT file_name, sha256 FROM ops.loaded_files").fetchall())
    on_disk = {p.relative_to(LANDING).as_posix(): p for p in LANDING.rglob("*.csv")}
    pending = sorted(set(on_disk) - set(manifest))
    changed = sorted(n for n, p in on_disk.items() if n in manifest and sha256_of(p) != manifest[n])
    missing = sorted(set(manifest) - set(on_disk))
    return [
        Result("timekeeping_files", "pending", "warn" if pending else "ok",
               f"{len(pending)} file(s) waiting to load" + (f", oldest {pending[0]}" if pending else "")),
        Result("timekeeping_files", "changed_after_load", "fail" if changed else "ok",
               f"{len(changed)} loaded file(s) changed on disk" + (f": {', '.join(changed[:3])}" if changed else "")),
        Result("timekeeping_files", "missing_from_landing", "warn" if missing else "ok",
               f"{len(missing)} loaded file(s) no longer in the landing folder"),
    ]


def run_checks() -> list[Result]:
    from . import db
    with db.warehouse() as wh, db.erp() as erp:
        results = (check_stuck_runs(wh)
                   + [check_last_success(wh, "erp", ERP_WARN_HOURS, ERP_FAIL_HOURS)]
                   + check_erp_tables(wh, erp)
                   + [check_last_success(wh, "timekeeping", FILES_WARN_HOURS, FILES_FAIL_HOURS)]
                   + check_timekeeping_files(wh))
        with wh.cursor() as cur:
            cur.executemany("INSERT INTO ops.health_results (check_name, subject, status, detail) "
                            "VALUES (%s, %s, %s, %s)", [(r.check, r.subject, r.status, r.detail) for r in results])
        wh.commit()
    return results


def alert(results: list[Result]) -> str:
    bad = [r for r in results if r.status == "fail"]
    if not bad:
        return "no failures; no alert sent"
    text = "Keystone health check FAILED:\n" + "\n".join(f"- {r.check} / {r.subject}: {r.detail}" for r in bad)
    url = os.getenv("ALERT_WEBHOOK_URL")
    if not url:
        return "failures recorded in ops.health_results (set ALERT_WEBHOOK_URL to also post alerts)"
    req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10)
    return "alert posted to webhook"


def print_results(results: list[Result]) -> None:
    icon = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"}
    print(f"\n  {'':4}  {'check':<19}{'subject':<22}detail")
    for r in results:
        print(f"  {icon[r.status]}  {r.check:<19}{r.subject:<22}{r.detail}")
    counts = {s: sum(r.status == s for r in results) for s in ("ok", "warn", "fail")}
    print(f"\n  {counts['ok']} ok, {counts['warn']} warn, {counts['fail']} fail")