# Step 8 · Job Watch: an agent that finds jobs drifting off course

Every night, Job Watch looks at each open job and asks the question a good project
manager asks: *is this machine going to ship late, or cost more than we quoted, and
why?* It writes a short brief, with evidence, for the jobs that need attention. A
person reads the brief and decides what to do. The agent never changes anything.

This step is built in small pieces, and each piece comes with the lesson behind it.

| Part | What gets built | The lesson |
|---|---|---|
| **8.1** | Answer key, a rule-based baseline, a grader, a backtest over 10 past dates | Decide how you'll grade an agent before you build it |
| 8.2 | Read-only investigation tools for one job | An agent is only as good as its tools |
| 8.3 | The agent loop: triage every job, investigate the suspicious ones, write a brief | Planning, stopping, budgets, structured output |
| 8.4 | Backtest the agent against the baseline; an LLM judge for brief quality | Evals tell you whether a change helped |
| 8.5 | Run it nightly: run log, traces, cost limits, failure handling | Operating an agent is most of the work |
| 8.6 | A review queue in the web app: approve or dismiss each brief | A person stays in charge |

---

## What an agent is (you already built one)

An agent is a model working in a loop: it looks at the situation, decides on its
own what to do next, uses a tool, reads the result, and repeats until it's done.
Five parts:

| Part | What it is | Where it already lives in Keystone |
|---|---|---|
| Model | Decides the next step | `MODEL` in `assistant/agent.py` |
| Tools | The only things it can *do* | the 4 read-only tools in `semantic/tools.py` |
| Loop | Call model → run tools → feed results back | the `for _ in range(MAX_STEPS)` loop in `ask()` |
| Instructions | Its job, rules and limits | `system_prompt()` |
| Stop rules | When to stop: done, or out of budget | `stop_reason != "tool_use"`, `MAX_STEPS` |

The Step 6 assistant is a small agent: a person asks, it decides which tools to call,
and it stops when it can answer. Job Watch adds three things:

1. **Nobody asks it a question.** It runs on a schedule and decides for itself which jobs deserve a closer look.
2. **It investigates.** For a suspicious job it follows the evidence across schedules, hours, forecasts and purchase orders, the way a person would.
3. **Its output is a work item, not a chat reply.** Each brief has a fixed structure and goes into a review queue.

---

## 8.1 · Grade first, build second

The biggest mistake with agents is building one, trying it on a few examples, and
deciding it "seems good". Agents are non-deterministic and persuasive: a wrong
answer reads just as confidently as a right one. So before any AI, this step builds
the exam.

### The answer key (`jobwatch/key.py`)

The generator creates the whole timeline up front, including each job's future.
For any date, it knows how every open job really ends:

* **Late**: ships more than 5 days after the date promised to the customer.
* **Over budget**: final cost more than 10% above the quoted cost (same formula as the warehouse: hours × company rate + material).
* **At risk**: late, over budget, or both.
* **Cause**: from the hidden factors. Schedule: `engineering` (design released late), `parts` (critical parts late), `build` (build took longer). Cost: `engineering` hours, `build` hours, or `material`.

These thresholds are business decisions, not technical ones. At SDC you'd agree on them with the project managers first.

```
python -m jobwatch key          # today's open jobs and how they really end
```

### The baseline (`jobwatch/baseline.py`)

Four plain SQL rules, reading only the warehouse:

| Rule | Fires when |
|---|---|
| cost | latest forecast EAC is more than 5% above the quoted cost |
| engineering | design release is more than 7 days late |
| parts | a critical PO line is more than 7 days overdue, or a critical part arrived more than 10 days late |
| build | the build is running more than 15% longer than planned |

An agent costs money, takes longer and can be wrong in creative ways. It has to beat
the boring version on the same exam, or you don't need it.

### The grader and the backtest (`jobwatch/grade.py`, `jobwatch/backtest.py`)

One day holds about 20 open jobs, which is too few to judge anything. The backtest rebuilds
the company as it stood on 10 dates between September 2024 and November 2026 (in
scratch databases, so your real ones aren't touched), runs the detector on each,
and grades every run:

* **Precision**: of the jobs it flagged, how many really were at risk. Low precision = false alarms, and people stop reading.
* **Recall**: of the jobs really at risk, how many it flagged.
* **F1**: one number balancing the two.
* **Cause hit**: for correctly flagged jobs, did it name a true cause?

```
python -m jobwatch grade --with baseline      # today only
python -m jobwatch backtest --with baseline   # 10 dates, ~1.5 minutes
```

### Result: the rules are no better than flagging everything

| Detector | Jobs | Precision | Recall | F1 |
|---|---|---|---|---|
| SQL rules (baseline) | 218 | 33% | 66% | 0.44 |
| Flag every open job | 218 | 28% | 100% | 0.44 |

Full report: [`jobwatch/results/baseline.md`](../jobwatch/results/baseline.md).

The rules *see* the warning signs but can't *judge* them. After design release they
catch 92% of at-risk jobs, but they raise 82 false alarms to find 37 real ones. Most
false alarms come from the parts rule. A critical part that arrives 15 days late
doesn't matter if it still arrived before the build needed it: job J-24017 had
exactly that, and shipped 16 days early. Before design release, the rules
catch almost nothing (18%), because there's barely any data yet.

That defines the agent's job precisely:

1. **Cut the false alarms.** Check whether a warning sign actually threatens the promise date: how much float is left, whether the late part was on the critical path, whether the forecast already accounts for it.
2. **Keep the recall** the rules already have after design release.
3. **Say why** in a sentence a PM can act on, with the numbers behind it.

Without this step, a demo of the agent would look impressive whether or not it was
any good. With it, the agent has a number to beat: **0.44**.

---

## Words worth knowing from this step

* **Ground truth / answer key**: the correct answers you grade against.
* **Baseline**: the simplest reasonable solution; anything fancier must beat it.
* **Backtest**: replaying history to evaluate a method on many past situations.
* **Precision vs recall**: false alarms vs misses. For alerts people read, precision matters most.
* **Base rate**: how common the thing is (here 28% of open jobs). Any detector should be compared with it.
