"""
Command line for the source-system simulator.

    python -m generator init                     # create ERP tables
    python -m generator run --as-of 2026-11-30   # load history up to a date
    python -m generator advance --days 1         # move the world forward (new data appears)
    python -m generator status                   # where the simulation is now
    python -m generator reset --yes              # wipe ERP + landing files (local dev only)
"""
from __future__ import annotations

import argparse
import time
from datetime import date, timedelta

from . import config as C
from .sync import connect, get_state, init_schema, reset, sync
from .world import build_world


def print_report(r: dict, seconds: float) -> None:
    print(f"\nSource systems moved from {r['from'] or 'empty'} to {r['to']}  ({seconds:.1f}s)\n")
    print(f"  {'ERP table':<18}{'rows now':>10}{'inserted':>10}{'updated':>10}")
    for t, s in r["tables"].items():
        print(f"  {t:<18}{s['rows']:>10,}{s['inserted']:>10,}{s['updated']:>10,}")
    print(f"\n  Timekeeping files written: {r['files']:,} ({r['file_rows']:,} rows)")
    print(f"  Injected data issues visible so far: {r['issues_visible']:,} (see data/answer_key/)\n")


def main() -> None:
    ap = argparse.ArgumentParser(prog="generator", description=f"Source systems for {C.COMPANY_NAME}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    run = sub.add_parser("run")
    run.add_argument("--as-of", type=date.fromisoformat, default=C.DEFAULT_AS_OF)
    adv = sub.add_parser("advance")
    adv.add_argument("--days", type=int, default=1)
    sub.add_parser("status")
    rs = sub.add_parser("reset")
    rs.add_argument("--yes", action="store_true", help="confirm you want to delete everything")
    args = ap.parse_args()

    with connect() as conn:
        if args.cmd == "init":
            init_schema(conn)
            print("ERP schema created.")
        elif args.cmd == "status":
            print(f"Source systems are at: {get_state(conn, 'as_of') or 'not loaded yet'}")
        elif args.cmd == "reset":
            if not args.yes:
                raise SystemExit("This deletes the ERP schema and all landing files. Re-run with --yes.")
            reset(conn)
            print("Reset complete. Run 'init' then 'run'.")
        else:
            init_schema(conn)
            if args.cmd == "run":
                as_of = args.as_of
            else:
                current = get_state(conn, "as_of")
                if not current:
                    raise SystemExit("Nothing loaded yet. Run 'run --as-of YYYY-MM-DD' first.")
                as_of = date.fromisoformat(current) + timedelta(days=args.days)
            t0 = time.time()
            world = build_world()
            print_report(sync(world, as_of, conn), time.time() - t0)


if __name__ == "__main__":
    main()
