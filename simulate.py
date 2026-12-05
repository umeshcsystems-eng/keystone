"""
Fast-forward the fictional company day by day, running the warehouse pipeline
after each day, exactly as a scheduler would.

    python simulate.py --days 7

Each line is one simulated day: what the source systems produced, what the
pipeline loaded, and the health result. Use it to show the pipeline keeping up
with a live business, including weekends and holidays.
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta

from generator.sync import connect, get_state, sync
from generator.world import build_world
from loaders.cycle import run_cycle


def main() -> None:
    ap = argparse.ArgumentParser(description="Advance the source systems and run the pipeline, day by day")
    ap.add_argument("--days", type=int, default=7)
    args = ap.parse_args()

    world = build_world()                      # built once, reused for every day (fast)
    with connect() as conn:
        current = get_state(conn, "as_of")
        if not current:
            raise SystemExit("Load the source first: python -m generator run --as-of 2026-11-30")
        day = date.fromisoformat(current)
        print(f"\n  {'day':<16}{'source changes':>15}{'new files':>11}{'erp rows':>10}{'file rows':>11}   health")
        for _ in range(args.days):
            day += timedelta(days=1)
            src = sync(world, day, conn)
            changes = sum(t["inserted"] + t["updated"] for t in src["tables"].values())
            out = run_cycle()
            erp_rows = "FAILED" if out["erp_rows"] is None else f"{out['erp_rows']:,}"
            c = out["counts"]
            health = f"{c['ok']} ok, {c['warn']} warn, {c['fail']} fail"
            print(f"  {day:%a %Y-%m-%d}  {changes:>15,}{src['files']:>11}{erp_rows:>10}"
                  f"{out['files']['rows']:>11,}   {health}")
            if not out["ok"]:
                raise SystemExit(f"\n  Pipeline unhealthy on {day}; stopping. Run: python -m loaders health")
    print("\n  Done. See every run with: python -m loaders runs --limit 30\n")


if __name__ == "__main__":
    main()