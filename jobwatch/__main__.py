"""
Job Watch (Step 8): finds open jobs that are drifting toward a late shipment or a cost overrun.

    python -m jobwatch key                          # the answer key for today's open jobs
    python -m jobwatch detect --with baseline       # run a detector on the warehouse as it stands
    python -m jobwatch grade --with baseline        # detect today, then grade against the key
    python -m jobwatch backtest --with baseline     # replay 10 past dates and grade every one
    python -m jobwatch tool                         # list the agent's tools (Step 8.2)
    python -m jobwatch tool get_parts J-26019       # call one tool yourself, exactly as the agent will
    python -m jobwatch signal                       # do the tools' facts separate real risks from noise?
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

DETECTORS = ("baseline",)


def detect(name: str, as_of: date | None = None) -> dict:
    if name == "baseline":
        from .baseline import detect as run
        return run(as_of)
    raise SystemExit(f"unknown detector '{name}'. Choose from: {', '.join(DETECTORS)}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m jobwatch", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("key", help="show the answer key")
    k.add_argument("--as-of")
    for name in ("detect", "grade"):
        p = sub.add_parser(name)
        p.add_argument("--with", dest="detector", default="baseline", choices=DETECTORS)
        p.add_argument("--out")
    b = sub.add_parser("backtest")
    b.add_argument("--with", dest="detector", default="baseline", choices=DETECTORS)
    b.add_argument("--dates", help="comma-separated YYYY-MM-DD (default: 10 dates, 2024-09 to 2026-11)")
    b.add_argument("--fresh", action="store_true", help="re-run dates that already have results")
    t = sub.add_parser("tool", help="list the agent's tools, or call one")
    t.add_argument("name", nargs="?")
    t.add_argument("arg", nargs="?", help="the job number (or machine type for get_history)")
    t.add_argument("--as", dest="user", default="jobwatch", help="call as another user (to see a refusal)")
    c = sub.add_parser("casefile", help="every tool's answer for every open job (used by signal)")
    c.add_argument("--as-of")
    c.add_argument("--out", required=True)
    g = sub.add_parser("signal", help="replay the backtest dates and test each tool fact against the key")
    g.add_argument("--fresh", action="store_true")
    args = ap.parse_args()

    if args.cmd == "casefile":
        from .baseline import as_of_date
        from .signal import case_files
        out = case_files(date.fromisoformat(args.as_of) if args.as_of else as_of_date())
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, indent=1, default=str))
        return

    if args.cmd == "signal":
        from . import signal
        print(f"\n  Signal check: case files for {len(signal.DATES)} dates (cached after the first run)\n")
        signal.build(signal.DATES, fresh=args.fresh)
        text = signal.report(signal.analyse(signal.DATES))
        signal.REPORT.write_text(text)
        print("\n" + text + f"\n  Report: {signal.REPORT}\n")
        return

    if args.cmd == "tool":
        from . import tools
        if not args.name:
            for spec in tools.SPECS:
                need = spec["input_schema"].get("required", [])
                print(f"\n  {spec['name']}({', '.join(need)})\n    {spec['description']}")
            print()
            return
        from .baseline import as_of_date
        spec = tools.SPEC_BY_NAME.get(args.name, {"input_schema": {}})
        need = spec["input_schema"].get("required", [])
        call_args = {need[0]: args.arg} if need and args.arg else {}
        try:
            out = tools.call(args.name, call_args, as_of_date(), user=args.user)
        except tools.ToolRefused as exc:
            raise SystemExit(f"  {exc}")
        print(json.dumps(out, indent=2))
        return

    if args.cmd == "key":
        from .baseline import as_of_date
        from .key import answer_key
        as_of = date.fromisoformat(args.as_of) if args.as_of else as_of_date()
        key = answer_key(as_of)
        print(f"\n  Open jobs on {as_of}: {len(key)}, really at risk: {sum(t.at_risk for t in key.values())}\n")
        print(f"  {'job':9} {'stage':16} {'phase':9} {'ship vs promise':>15} {'cost vs quote':>13}  causes")
        for t in key.values():
            print(f"  {t.job_number:9} {t.stage:16} {t.phase:9} {t.ship_days_vs_promise:>+12} d {t.cost_overrun_pct:>+12.0%}  "
                  f"{', '.join(sorted(t.causes())) or '-'}")
        return

    if args.cmd in ("detect", "grade"):
        det = detect(args.detector)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(det, indent=1, default=str))
        if args.cmd == "detect":
            flagged = [j for j, d in det["jobs"].items() if d["at_risk"]]
            print(f"\n  {args.detector} on {det['as_of']}: {len(flagged)} of {len(det['jobs'])} open jobs flagged")
            for j in flagged:
                print(f"    {j}  {', '.join(det['jobs'][j]['causes']):22} {'; '.join(det['jobs'][j]['evidence'])}")
            return
        from .grade import grade
        from .key import answer_key
        key = answer_key(date.fromisoformat(det["as_of"]))
        s = grade(det, key)
        print(f"\n  {args.detector} on {det['as_of']}\n  {s.line()}\n")
        for r in s.rows:
            mark = ("✓" if r["flagged"] == r["truth"] else "✗")
            print(f"  {mark} {r['job']:8} {r['stage']:15} really {'AT RISK' if r['truth'] else 'fine   '} "
                  f"{','.join(r['true_causes']):18} flagged {'yes' if r['flagged'] else 'no '} {','.join(r['causes'])}")
        return

    from .backtest import DATES, run, write_report
    dates = args.dates.split(",") if args.dates else DATES
    print(f"\n  Backtest: {args.detector} on {len(dates)} dates (each date rebuilds scratch databases)\n")
    res = run(args.detector, dates, fresh=args.fresh)
    print(f"\n  ALL       {res['total'].line()}")
    print(f"  MID/LATE  {res['by_phase']['mid_late'].line()}")
    print(f"  EARLY     {res['by_phase']['early'].line()}")
    pos = sum(r["truth"] for r in res["total"].rows); base = pos / max(1, res["total"].n)
    print(f"  (flagging every open job would score precision {base:.0%}, recall 100%, F1 {2 * base / (1 + base):.2f})")
    print(f"\n  Report: {write_report(res)}\n")


if __name__ == "__main__":
    main()
