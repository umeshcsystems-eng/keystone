"""
Step 8.5 · Running Job Watch every night.

Operating an agent is mostly boring code around it:

    one command      python -m jobwatch nightly (Task Scheduler or cron calls it)
    files            the verdicts, the digest and a trace per job, as for `run`
    a run log        results/runlog.jsonl: one line per run (model, prompt version,
                     jobs, flags, overrules, problems, tokens, seconds)
    loud failures    exit code 1 if any job errored or stayed undecided, so the
                     scheduler marks the run failed instead of a silent bad brief
    cost limits      the token budget per run (JOBWATCH_TOKEN_BUDGET) from 8.3

The run log is how you notice drift: flags per night creeping up, tokens per
job growing, a new prompt version that suddenly overrules the screen a lot.
"""
from __future__ import annotations

import json
import time
from datetime import datetime

from . import agent

LOG = agent.RESULTS / "runlog.jsonl"


def save(out: dict) -> str:
    name = f"{out['detector']}-{out['as_of']}"
    (agent.RESULTS / f"{name}.json").write_text(json.dumps(out, indent=1, default=str))
    (agent.RESULTS / f"{name}.md").write_text(agent.digest(out) + "\n")
    return name


def log_run(out: dict, started: float) -> dict:
    jobs = out["jobs"].values()
    u = out["usage"]
    row = {"started": datetime.fromtimestamp(started).isoformat(timespec="seconds"), "as_of": out["as_of"],
           "detector": out["detector"], "model": out["model"], "prompt": out["system_prompt_sha"],
           "jobs": len(out["jobs"]), "flagged": sum(j["at_risk"] for j in jobs),
           "overruled": sum(bool(j.get("overturned")) for j in jobs),
           "undecided": sum(not j["decided"] for j in jobs), "errors": sum(bool(j["error"]) for j in jobs),
           "problems": sum(bool(j["problems"]) for j in jobs),
           "tokens_in": u["input"] + u["cache_read"] + u["cache_write"], "tokens_out": u["output"],
           "seconds": out["seconds"]}
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps(row) + "\n")
    return row


def nightly(model: str | None = None) -> int:
    started = time.time()
    out = agent.run(None, model or agent.MODEL)
    name = save(out)
    row = log_run(out, started)
    print(f"  Job Watch {row['as_of']}: {row['flagged']} of {row['jobs']} flagged, {row['overruled']} overruled the "
          f"screen, {row['undecided']} undecided, {row['errors']} errors, {row['tokens_in']:,} in / "
          f"{row['tokens_out']:,} out tokens, {row['seconds']} s. Digest: jobwatch/results/{name}.md")
    return 1 if row["errors"] or row["undecided"] else 0


def show_log(limit: int = 20) -> str:
    if not LOG.exists():
        return "No runs logged yet. Run: python -m jobwatch nightly"
    rows = [json.loads(x) for x in LOG.read_text().splitlines() if x.strip()][-limit:]
    head = f"{'started':19} {'as of':10} {'model':18} {'prompt':12} {'jobs':>4} {'flag':>4} {'overr':>5} {'undec':>5} {'err':>3} {'tokens in':>10} {'sec':>6}"
    lines = [head, "-" * len(head)]
    for r in rows:
        lines.append(f"{r['started']:19} {r['as_of']:10} {r['model'][:18]:18} {r['prompt']:12} {r['jobs']:>4} "
                     f"{r['flagged']:>4} {r['overruled']:>5} {r['undecided']:>5} {r['errors']:>3} {r['tokens_in']:>10,} {r['seconds']:>6}")
    return "\n".join(lines)
