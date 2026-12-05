"""
Step 6.4: run the assistant's evaluation set.

    python -m evals run                     # all 25 cases (needs ANTHROPIC_API_KEY)
    python -m evals run --only pm-job-margin,fin-po-spend-refused
    python -m evals run --model claude-sonnet-5-5
    python -m evals report                  # show the last saved run, no API needed

Each run is saved to evals/results/latest.json and latest.md, so the results can be shown
in an interview even without a network connection or an API key.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import tomllib
from datetime import datetime
from pathlib import Path

from assistant import agent
from loaders import db
from semantic import access, tools

from .grade import grade

HERE = Path(__file__).parent
RESULTS = HERE / "results"
CAT = tools.CAT
MODEL_OF = {name: m.model for name, m in CAT.measures.items()}


def load_cases() -> list[dict]:
    with open(HERE / "cases.toml", "rb") as f:
        return tomllib.load(f)["case"]


def display(value, unit: str) -> str:
    if value is None:
        return "none"
    v = float(value)
    return {"usd": f"${v:,.0f}", "ratio": f"{v:.1%}", "hours": f"{v:,.1f} h",
            "days": f"{v:,.1f} days", "count": f"{v:,.0f}"}.get(unit, f"{v:,.2f}")


def truth_for(case: dict) -> dict | None:
    """Compute the expected answer live from the certified measures (as the analyst, channel 'eval')."""
    spec = case.get("truth")
    if not spec:
        return None
    measure = spec["measures"][0]
    unit = CAT.measures[measure].unit
    with db.warehouse() as conn:
        r = access.ask(conn, CAT, "umesh", spec["measures"], by=spec.get("by"), where=spec.get("where"),
                       channel="eval")
    rows = r.rows
    if spec.get("pick"):
        idx = {c: i for i, c in enumerate(r.columns)}
        rows = [row for row in rows if all(str(row[idx[k]]) == str(v) for k, v in spec["pick"].items())]
    col = r.columns.index(measure)
    rows = [row for row in rows if row[col] is not None]
    if not rows:
        raise SystemExit(f"case {case['id']}: the truth query returned no rows; fix the case")
    if case["kind"] in ("top", "bottom"):
        best = (max if case["kind"] == "top" else min)(rows, key=lambda row: row[col])
        return {"label": str(best[0]), "value": float(best[col]), "unit": unit,
                "display": f"{best[0]} ({display(best[col], unit)})"}
    v = float(rows[0][col])
    return {"value": v, "unit": unit, "display": display(v, unit)}


def run(cases: list[dict], model: str) -> dict:
    results, started = [], time.monotonic()
    for i, case in enumerate(cases, 1):
        truth = truth_for(case)
        t0, blocked, answer = time.monotonic(), False, None
        try:
            answer = agent.ask(case["question"], case["user"], model=model, channel="eval")
        except access.AccessDenied:
            blocked = True
        verdict = grade(case, answer, truth, MODEL_OF, blocked=blocked)
        seconds = round(time.monotonic() - t0, 1)
        mark = "\033[92mPASS\033[0m" if verdict.passed else "\033[91mFAIL\033[0m"
        print(f"  {i:>2}/{len(cases)}  {mark}  {case['id']:<24} {case['user']:<6} {seconds:>5}s"
              + ("" if verdict.passed else f"   {'; '.join(verdict.reasons)}"))
        results.append({
            "id": case["id"], "user": case["user"], "kind": case["kind"], "question": case["question"],
            "passed": verdict.passed, "reasons": verdict.reasons,
            "expected": truth["display"] if truth else None,
            "answer": answer.text if answer else "(refused before Claude was called)",
            "steps": [{"tool": s.tool, "input": s.input, "status": s.status, "summary": s.summary}
                      for s in (answer.steps if answer else [])],
            "input_tokens": answer.input_tokens if answer else 0,
            "output_tokens": answer.output_tokens if answer else 0,
            "seconds": seconds,
        })
    passed = sum(r["passed"] for r in results)
    return {"ran_at": datetime.now().isoformat(timespec="seconds"), "model": model,
            "passed": passed, "total": len(results), "pass_rate": round(passed / len(results), 3),
            "input_tokens": sum(r["input_tokens"] for r in results),
            "output_tokens": sum(r["output_tokens"] for r in results),
            "seconds": round(time.monotonic() - started, 1), "results": results}


def to_markdown(run_: dict) -> str:
    by_kind: dict[str, list[bool]] = {}
    for r in run_["results"]:
        by_kind.setdefault(r["kind"], []).append(r["passed"])
    lines = [
        "# Keystone assistant evaluation", "",
        f"**{run_['passed']} of {run_['total']} passed ({run_['pass_rate']:.0%})** · model `{run_['model']}` · "
        f"{run_['ran_at']} · {run_['input_tokens'] + run_['output_tokens']:,} tokens · {run_['seconds']} s", "",
        "| Kind | Passed |", "| --- | --- |",
        *[f"| {k} | {sum(v)} of {len(v)} |" for k, v in by_kind.items()], "",
        "| Case | Person | Kind | Result | Expected | Tools used |", "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in run_["results"]:
        used = ", ".join(f"{s['tool']}{'' if s['status'] == 'ok' else ' (refused)'}" for s in r["steps"]) or "none"
        result = "PASS" if r["passed"] else "FAIL: " + "; ".join(r["reasons"])
        lines.append(f"| {r['id']} | {r['user']} | {r['kind']} | {result} | {r['expected'] or ''} | {used} |")
    lines += ["", "## Answers", ""]
    for r in run_["results"]:
        lines += [f"### {r['id']} ({r['user']}): {r['question']}", "", r["answer"], ""]
    lines += ["---", "*KEYSTONE · an independent working prototype by Umesh Chandra Bandla. Synthetic data only. "
              "Not affiliated with or endorsed by SDC.*", ""]
    return "\n".join(lines)


def save(run_: dict, name: str = "latest") -> None:
    """Write name.json and name.md with LF line endings (the repo's .gitattributes wants LF)."""
    RESULTS.mkdir(exist_ok=True)
    for suffix, body in ((".json", json.dumps(run_, indent=2, default=str)), (".md", to_markdown(run_))):
        with open(RESULTS / f"{name}{suffix}", "w", encoding="utf-8", newline="\n") as f:
            f.write(body + ("\n" if not body.endswith("\n") else ""))


def report() -> None:
    path = RESULTS / "latest.json"
    if not path.exists():
        sys.exit("  No saved run yet. Run: python -m evals run")
    r = json.loads(path.read_text(encoding="utf-8"))
    print(f"\n  Last run {r['ran_at']} · model {r['model']} · {r['passed']} of {r['total']} passed "
          f"({r['pass_rate']:.0%}) · {r['input_tokens'] + r['output_tokens']:,} tokens\n")
    for c in r["results"]:
        print(f"  {'PASS' if c['passed'] else 'FAIL'}  {c['id']:<24} {c['user']:<6} {c['kind']:<8}"
              f" {c['expected'] or ''}" + ("" if c["passed"] else f"   {'; '.join(c['reasons'])}"))
    print(f"\n  Full answers: {RESULTS / 'latest.md'}\n")


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(prog="python -m evals")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="ask every case and grade the answers")
    r.add_argument("--only", help="comma-separated case ids")
    r.add_argument("--model", default=agent.MODEL)
    sub.add_parser("report", help="show the last saved run (no API needed)")
    args = ap.parse_args()

    if args.cmd == "report":
        report()
        return
    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("  ANTHROPIC_API_KEY is not set. To see the last saved run instead: python -m evals report")
    cases = load_cases()
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    print(f"\n  Running {len(cases)} case(s) with {args.model}\n")
    result = run(cases, args.model)
    name = "partial" if args.only else "latest"      # a partial rerun never overwrites the full run
    save(result, name)
    print(f"\n  {result['passed']} of {result['total']} passed ({result['pass_rate']:.0%}) · "
          f"{result['input_tokens'] + result['output_tokens']:,} tokens · {result['seconds']} s")
    print(f"  Saved: {RESULTS / (name + '.md')}\n")


if __name__ == "__main__":
    main()
