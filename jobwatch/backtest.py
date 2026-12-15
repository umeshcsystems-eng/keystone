"""
Step 8.1 · Backtesting: replay history and grade a detector on many days.

Lesson: one snapshot (about 20 open jobs) is too small to judge anything.
So we rebuild the company as it stood on several past dates, run the detector
on each, and grade every run against the answer key.

Each date gets its own scratch databases (keystone_bt_erp, keystone_bt_warehouse)
and its own landing folder, so your real Keystone databases are never touched.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from loaders import db

from .grade import Score, grade, grade_kind
from .key import answer_key

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "results" / "runs"
DATES = ["2024-09-30", "2024-12-31", "2025-03-31", "2025-06-30", "2025-09-30",
         "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30", "2026-11-30"]


def _dsn(base: str, dbname: str) -> str:
    return make_conninfo(**{**conninfo_to_dict(base), "dbname": dbname})


def _sh(args: list[str], env: dict) -> None:
    r = subprocess.run([sys.executable, *args], env=env, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"backtest step failed: python {' '.join(args)}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")


def build_snapshot(as_of: str, env: dict) -> None:
    """Fresh scratch databases holding the company exactly as it stood on as_of."""
    admin = _dsn(db.WAREHOUSE_DSN, "postgres")
    with psycopg.connect(admin, autocommit=True) as conn:
        for name in ("keystone_bt_erp", "keystone_bt_warehouse"):
            conn.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
            conn.execute(f"CREATE DATABASE {name}")
    for step in (["-m", "generator", "init"], ["-m", "generator", "run", "--as-of", as_of],
                 ["-m", "loaders", "migrate"], ["-m", "loaders", "cycle"], ["-m", "semantic", "sync"]):
        _sh(step, env)


def run(detector: str, dates: list[str], fresh: bool = False, extra: list[str] | None = None) -> dict:
    out_dir = RUNS / detector
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="keystone_bt_"))
    env = {**os.environ,
           "ERP_DSN": _dsn(db.ERP_DSN, "keystone_bt_erp"),
           "WAREHOUSE_DSN": _dsn(db.WAREHOUSE_DSN, "keystone_bt_warehouse"),
           "LANDING_DIR": str(tmp / "landing")}
    total, by_phase, per_date = Score(), {"early": Score(), "mid_late": Score()}, {}
    by_kind: dict[str, Score | None] = {"late": Score(), "over": Score()}
    for d in dates:
        path = out_dir / f"{d}.json"
        t0 = time.time()
        if fresh or not path.exists():
            build_snapshot(d, env)
            _sh(["-m", "jobwatch", "detect", "--with", detector, "--out", str(path), *(extra or [])], env)
        det = json.loads(path.read_text())
        key = answer_key(date.fromisoformat(d))
        s = grade(det, key)
        per_date[d] = s
        total = total.add(s)
        for ph in by_phase:
            by_phase[ph] = by_phase[ph].add(grade(det, key, phase=ph))
        for kind in by_kind:
            k = grade_kind(det, key, kind)
            by_kind[kind] = by_kind[kind].add(k) if (k and by_kind[kind] is not None) else None
        print(f"  {d}  {s.line()}  [{time.time() - t0:4.0f}s]")
    return {"detector": detector, "total": total, "by_phase": by_phase, "per_date": per_date, "by_kind": by_kind}


def write_report(res: dict) -> Path:
    det, total = res["detector"], res["total"]
    lines = [f"# Job Watch backtest: `{det}`", "",
             f"{len(res['per_date'])} as-of dates, {total.n} open-job snapshots, graded against the answer key "
             "(`python -m jobwatch backtest --with " + det + "`).", "",
             "Headline: **balanced accuracy** (average of catching at-risk jobs and leaving fine jobs alone; "
             "flagging everything or nothing scores 0.50).", "",
             "| Slice | Jobs | Balanced | Precision | Recall | F1 | Cause hit |", "|---|---|---|---|---|---|---|"]
    for name, s in [("All", total), ("Design released (mid/late)", res["by_phase"]["mid_late"]),
                    ("Design not released (early)", res["by_phase"]["early"])]:
        lines.append(f"| {name} | {s.n} | **{s.balanced:.2f}** | {s.precision:.0%} | {s.recall:.0%} | {s.f1:.2f} | "
                     f"{s.cause_accuracy:.0%} |")
    for kind, label in (("late", "Late only"), ("over", "Over budget only")):
        k = res.get("by_kind", {}).get(kind)
        if k:
            lines.append(f"| {label} | {k.n} | **{k.balanced:.2f}** | {k.precision:.0%} | {k.recall:.0%} | {k.f1:.2f} | |")
    pos = sum(r["truth"] for r in total.rows)
    lines += ["", "Reference points: a detector has to beat these to be worth anything.", "",
              "| Trivial detector | Balanced | Precision | Recall | F1 |", "|---|---|---|---|---|",
              f"| Flag every open job | 0.50 | {pos / total.n:.0%} | 100% | {2 * (pos / total.n) / (1 + pos / total.n):.2f} |",
              "| Flag nothing | 0.50 | n/a | 0% | 0.00 |"]
    lines += ["", "## By date", "", "| As of | Jobs | Balanced | Precision | Recall | F1 |", "|---|---|---|---|---|---|"]
    for d, s in res["per_date"].items():
        lines.append(f"| {d} | {s.n} | {s.balanced:.2f} | {s.precision:.0%} | {s.recall:.0%} | {s.f1:.2f} |")
    misses = [r for r in total.rows if r["truth"] and not r["flagged"] and r["phase"] == "mid_late"]
    lines += ["", f"## Missed at-risk jobs after design release ({len(misses)})", "",
              "| As of | Job | Stage | Really | True cause |", "|---|---|---|---|---|"]
    for r in misses[:40]:
        really = []
        if r["ship_days_vs_promise"] > 5:
            really.append(f"ships {r['ship_days_vs_promise']} days late")
        if r["cost_overrun_pct"] > 0.10:
            really.append(f"cost {r['cost_overrun_pct']:+.0%}")
        lines.append(f"| {r['as_of']} | {r['job']} | {r['stage']} | {', '.join(really)} | {', '.join(r['true_causes'])} |")
    path = ROOT / "results" / f"{det}.md"
    path.write_text("\n".join(lines) + "\n")
    (ROOT / "results" / f"{det}.rows.json").write_text(json.dumps(total.rows, indent=1, default=str))
    return path
