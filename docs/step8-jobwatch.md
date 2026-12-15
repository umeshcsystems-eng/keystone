# Step 8 · Job Watch: an agent that finds jobs drifting off course

Every night, Job Watch looks at each open job and asks the question a good project
manager asks: *is this machine going to ship late, or cost more than we quoted, and
why?* It writes a short brief, with evidence, for the jobs that need attention. A
person reads the brief and decides what to do. The agent never changes anything.

This step is built in small pieces, and each piece comes with the lesson behind it.

| Part | What gets built | The lesson |
|---|---|---|
| 8.1 ✓ | Answer key, a rule-based baseline, a grader, a backtest over 10 past dates | Decide how you'll grade an agent before you build it |
| 8.2 ✓ | Six read-only investigation tools, a signal check | An agent is only as good as its tools |
| 8.3 ✓ | The agent loop: one conversation per job, a checked verdict form, traces, a morning digest; and two fixes to the exam | Structured output, guardrails, stopping, testing without the model |
| 8.4 ✓ | Read the first real run; fix its caution with a rule screen and company base rates | A real run teaches more than a demo |
| 8.5 ✓ | `nightly` command, run log, loud failures, Windows Task Scheduler | Operating an agent is mostly boring code |
| next | A review queue in the web app; Claude backtested on held-out dates; an LLM judge for brief quality | Left for later, see the end |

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
* **Over budget**: final cost on the books (labor cost + purchase-order spend) more than 10% above the quoted cost. *(Corrected in 8.3: the first version costed material at the plan instead of the real PO spend.)*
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

> **Corrected in 8.3.** With the answer key fixed to the books, and scored with balanced
> accuracy (flag-everything = 0.50), the baseline scores **0.50** overall: still no better
> than flagging everything. On "late" alone it scores 0.56, on "over budget" 0.61. The
> story below is unchanged; the numbers in this section are the original 8.1 run.

Full report: `jobwatch/results/baseline.md` (written each time you run it).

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

## 8.2 · An agent is only as good as its tools

The model never sees the warehouse. It sees only what the tools return. If a fact
isn't in a tool's answer, the agent can't use it, however clever the model is. So
this step builds the tools first, checks them without any AI, and only then (8.3)
hands them to a model.

### Six tools, one question each (`jobwatch/tools.py`)

Each tool answers one question a project manager would ask:

| Tool | The PM's question | Returns (already worked out) |
|---|---|---|
| `list_open_jobs` | Which jobs should I look at? | stage, days to the promise date, % complete, forecast vs quote |
| `get_schedule(job)` | How far behind is it, and does that matter? | each milestone planned vs actual (or overdue), the buffer before the promise date, and **how similar past jobs really shipped** |
| `get_parts(job)` | Will a part hold up the build? | late or open critical lines, each vendor's track record, expected arrival, and whether the last part lands after the **latest safe date** |
| `get_hours(job)` | Are we burning hours faster than planned? | hours vs quote per phase, and pace vs a normal job |
| `get_forecast(job)` | Is the cost going to overrun? | monthly EAC vs quote and its trend, **material already committed on POs vs what past jobs of the same type had committed at the same point**, and how much this PM's past forecasts grew |
| `get_history(type)` | How do jobs like this usually go? | share shipped late, average days vs promise, average cost vs quote |

Five rules shaped them:

1. **One question per tool**, named the way a PM would ask it. The model picks tools by reading their names and descriptions, so the descriptions are written for it.
2. **Return facts, not tables.** "The last part lands 0 days past the safe date" beats 35 PO rows the model must do date arithmetic on. Models make arithmetic mistakes; SQL doesn't.
3. **Small answers.** About a page of JSON each. Every token the model reads costs money and dilutes its attention.
4. **Read-only and guarded.** A new user, `jobwatch`, has its own role (`job_watch`: no people-level detail). Every call checks the role, runs in a READ ONLY transaction as `keystone_reader` (which can only read `semantic.*`), and is written to the audit log under a new channel, `agent`. The `jobwatch` account is a *service account*: it only works through the `agent` channel, so nobody can borrow it from the CLI, MCP or the web app, and it doesn't appear in the web app's people list.
5. **Testable without a model.** A tool is a plain function. You can call it yourself and know exactly what the agent will see.

"Today" is passed in by the code that runs the agent, never chosen by the model, so it can't look at the future.

```
python -m jobwatch tool                          # list the tools and their descriptions
python -m jobwatch tool list_open_jobs           # call one yourself, exactly as the agent will
python -m jobwatch tool get_parts J-26026
python -m jobwatch tool get_parts J-26026 --as mika    # refused: sales can't use the agent's tools
python -m semantic audit --limit 5               # every call is in the audit log, channel 'agent'
```

### The signal check (`jobwatch/signal.py`)

Before giving tools to a model, check that the answer is in there. The signal check
replays the 10 backtest dates, calls every tool on every open job (218 "case
files"), and tests each fact against the answer key. **Lift** = how much more
often the fact is right than a blind guess (1.0 = useless).

```
python -m jobwatch signal        # ~2 minutes the first time, then cached
```

| Fact from the tools | Predicts | Precision | Recall | Lift |
|---|---|---|---|---|
| A critical part is late or overdue *(the baseline's parts rule)* | late | 22% | 74% | **1.0** |
| The last part lands after the latest safe date | late | 43% | 20% | 2.0 |
| Current slip is bigger than the buffer | late | 33% | 37% | 1.5 |
| ≥40% of similar past jobs shipped late | late | 36% | 26% | 1.7 |
| Forecast EAC > 5% over quote | over budget | 66% | 38% | 1.6 |
| Build hours pace > 1.2 | over budget | 62% | 9% | 1.5 |
| Material committed on POs > 8% above typical | over budget | 79% | 49% | 1.9 |

*(Over-budget rows re-scored in 8.3 against the corrected key; the late rows didn't change.)*

Full table: `jobwatch/results/signal.md` (written each time you run it).

What it taught us, in order:

* **The baseline's parts rule is pure noise** (lift 1.0). That's where 8.1's false alarms came from. Of 132 mid/late jobs with a late critical part, the last part still landed in time on 118, and those jobs were late at the normal rate (20%).
* **`get_parts` was wrong twice before it was right.** Version 1 judged parts against the planned "parts complete" date and scored no better than chance: in this shop the build carries on with what it has, and a part only delays the job if it lands later than about 8 days before internal runoff. Version 2 measured against the *actual* runoff date, which is circular: late parts push the runoff back, so the "safe date" moved with the parts and no part could ever look late. Running the tool by hand on J-26026 caught it: six late critical parts, all "in time", yet the answer key says the job shipped 8 days late *because of parts*. Version 3 measures against the runoff the build would have reached without waiting (build start + planned build span) and, once runoff has happened, checks whether it came right after the last part. Fixing the tool, not the prompt, fixed it. *When an agent is wrong, check the tools first, and read a few tool answers yourself.*
* **Committed cost is the early warning.** The PM's forecast barely moves in the first months. But the long-lead parts (robots, vision, PLCs, servos) are ordered within days of kickoff, and what they cost predicts the final material cost almost perfectly within a machine type (correlation 0.94–0.98 on shipped jobs). J-26042, a month after kickoff, has committed 58% of its quoted material against a Robotic Cell norm of 50%: 16% above typical, and it really ends 16% over on material. Project-controls teams call this tracking *commitments*.
* **Hours pace says little during design.** When engineering overruns, the team doesn't book more hours per week; the release date moves instead. That's true at most companies, and a real reason early warnings are hard.
* **No single fact is decisive** (the best lift is about 2.5). But simply combining them (any schedule, parts or cost fact) gives:

  | Balanced accuracy *(corrected key, see 8.3)* | All jobs | Late | Over budget | Before design release |
  |---|---|---|---|---|
  | Baseline (8.1) | 0.50 | 0.56 | 0.61 | 0.51 |
  | Tool facts, combined | **0.72** | **0.61** | **0.70** | **0.66** |

  The raw material to beat the baseline is there. Weighing it job by job, and explaining it, is the agent's work in 8.3.

Two honest caveats. Some lateness can't be predicted from today's data: after
runoff, FAT and shipping add up to ±10 days of shop-floor noise. And a few
constants (the 8 days before runoff, the share of hours inside each phase) were
read off the simulation, the way you'd ask a PM, and the thresholds above (5 days,
8%, 40%) were picked while looking at these same 10 dates. In 8.4 we'll grade on
**new dates** that nobody tuned anything on.

### Maintaining tools

* A tool's output is part of the agent's prompt. Changing a field name or a threshold changes the agent's behavior, so tools get tests (`tests/test_jobwatch.py`) and CI (stage 11).
* Errors are written for the model: *"Refused: no job 'J-9'. Use job numbers from list_open_jobs."* An agent can recover from a clear error; it can't recover from a stack trace.
* Watch the audit log. A tool that's called on every job but never changes a verdict is cost without value; a tool that's never called has a bad description.

---

## 8.3 · The agent loop

### First, the exam had two bugs

Before building the agent, a sanity check on the forecast tool turned up a number
that didn't fit: finished jobs' last forecasts averaged **+11%** over quote, yet the
answer key called only 12% of jobs over budget. Two bugs, both in the exam rather
than in anything being graded:

**1. The answer key disagreed with the books.** It costed material at the
generator's *plan*. But buyers overshoot the plan (by about 10% on average, and it
varies a lot), and the books carry what the purchase orders actually cost. On the
115 finished jobs, the key called 17 over budget where the books show 54. The
warehouse forecast tracks the books closely (correlation 0.91); the old key barely
did (0.38). An agent graded against costs it can't see would look wrong for the
wrong reason. Fixed: the key now uses labor cost plus PO spend, like the books.

With the right key, **42%** of open jobs end more than 10% over their quote (52% are
at risk in some way), and the median job runs **+7.9%** over. That's a finding in
itself: the simulated company quotes about 8% low across the board. That's a quoting
problem, not a project problem, and worth raising with whoever owns estimating.

**2. F1 rewarded doing nothing.** With 52% of jobs truly at risk, "flag every job"
scores F1 0.68 and beat every detector. The headline is now **balanced accuracy**:
the average of "caught the at-risk jobs" (recall) and "left the fine jobs alone"
(specificity). Flagging everything, or nothing, scores exactly 0.50. Late and over
budget are also scored separately, since they're different problems.

Re-scored, the 8.1 baseline is **0.50**: no better than flagging everything.

*Evals have bugs too. Check the answer key against the books, and pick a metric that a do-nothing strategy can't win.*

### How the agent works (`jobwatch/agent.py`)

```
code:   list the open jobs (triage is a query, not a judgment)
          │
          ▼  one fresh conversation per job, 4 in parallel
model:  read the job ─► call tools ─► read results ─► ... ─► submit_verdict
          ▲                │
          └── results, or a clear "Refused / Not accepted: ..." to recover from
code:   check the verdict, then write the run file, one trace per job, and the digest
```

The split between the model and code is deliberate:

| The model does | Code does |
|---|---|
| Weighs evidence that points different ways | Lists the open jobs |
| Decides late / over budget and names causes | Works out every fact inside the tools |
| Writes a one-line summary and a next step for the PM | Computes at_risk = late or over budget |
| | Checks every number in the evidence came from a tool |
| | Limits, retries, traces, the digest |

*Use the model for judgment and language. Use code for everything that can be computed or checked.*

### Guardrails, and what each one prevents

| Guardrail | Prevents |
|---|---|
| One job per conversation | A long context where job A's numbers leak into job B's verdict. One bad review can't spread. |
| Tools take no arguments | The agent looking at the wrong job or inventing a job number: code binds every call to the job. |
| `tool_choice: any` | Free-text endings. Every turn is a tool call, and the only way to finish is `submit_verdict`. |
| The verdict is a form | Unparseable answers. Late, over budget, causes (from a fixed list), confidence, summary, evidence, next step. |
| Validation with feedback | Bad verdicts. Causes must match the risk; evidence must cite tools that were called; **every number and date in the evidence must appear in that tool's result**. A failing verdict goes back once as "Not accepted: …" so the model can fix it. |
| Turn, tool-call and token limits | Runaway loops and bills: 6 turns and 10 tool calls per job (the last turn must submit), and a token budget per run (`JOBWATCH_TOKEN_BUDGET`). |
| Read-only tools | Real damage. The worst a confused or manipulated agent can do is write a wrong verdict, which a person reviews (8.6). |

The grounding check is the one to remember. Models write fluent, specific,
*invented* numbers. If the agent writes "forecast is 23.4% over the quote" and
get_forecast never said 23.4, the verdict comes back:
*Not accepted: evidence from get_forecast quotes 23.4, which get_forecast did not return (quote its numbers exactly).*

### Two models, one loop

The loop doesn't care what's behind `model.create(...)`:

* **`ClaudeModel`** calls the Anthropic API. It caches the system prompt and the conversation so far, so each new turn re-reads the earlier part at a much lower price.
* **`FactsModel`** is a scripted stand-in: in turn one it asks for three tools at once, and in turn two it submits a verdict from fixed rules over the same results (the 8.2 facts). No API key, no cost, deterministic.

That stand-in pays for itself three times. It's the **test harness**: the loop is
tested with no database and no API (`tests/test_jobwatch_agent.py`: an invented
number sent back and fixed, a verdict submitted too early, an unknown tool, a
model that never submits, a crash, and the real SDK talking to a fake server). It's
**CI stage 12**. And it's the **opponent**: if Claude can't beat a page of rules,
the rules are the product.

| Backtest, 218 job snapshots | Balanced | Late | Over budget | Before design release | Cause hit |
|---|---|---|---|---|---|
| Flag every job | 0.50 | 0.50 | 0.50 | 0.50 | |
| SQL rules (8.1 baseline) | 0.50 | 0.56 | 0.61 | 0.51 | 60% |
| **Fixed rules over the agent's tools** (`facts`) | **0.72** | **0.61** | **0.70** | **0.66** | 71% |
| Claude agent | *your run, then 8.4* | | | | |

Full report: `jobwatch/results/facts.md` (written each time you run it). The rules'
thresholds were picked while looking at these same 10 dates, so 0.72 is flattering.
8.4 grades everything on dates nobody tuned on.

### Run it

```
python -m jobwatch run --model facts                     # the loop with the scripted rules: free
python -m jobwatch run --jobs J-26042,J-26026            # Claude on two jobs first: check time and tokens
python -m jobwatch run                                   # Claude on every open job
python -m jobwatch trace J-26042                         # how it reached the verdict, turn by turn
python -m jobwatch grade --from jobwatch/results/agent-<date>.json    # grade the run, free
```

The run uses the same `ANTHROPIC_API_KEY` as the Step 6 assistant, and the model in
`JOBWATCH_MODEL` (default: the assistant's model). It prints exact token counts. As
a guide: about 8,000 input tokens per job, so roughly 180,000 for 22 jobs, plus about
15,000 output tokens. Each run writes `agent-<date>.json` (verdicts), `agent-<date>.md`
(the morning digest) and one trace per job under `jobwatch/results/traces/`.

### Reading a trace

A trace is the agent's working, step by step. It's the first thing to open
when a verdict looks wrong:

```
J-26026 · facts · as of 2026-12-03 · 2 turns, 3 tool calls, 0 in / 0 out tokens, 0.13 s

turn 1  [0 ms]
   → get_schedule()  1,274 chars
   → get_parts()  2,870 chars
   → get_forecast()  1,187 chars
turn 2  [0 ms]
   ✓ submit_verdict  accepted

verdict: LATE + OVER BUDGET (parts, material) · confidence medium
   • get_parts: last part lands 6 days after the latest safe date 2026-11-01
   • get_schedule: slip 10 days at fat vs a 10-day buffer
   • get_forecast: material committed 10.3% vs typical for the type
```

Things to look for: tools it skipped that would have changed the answer, a
"Not accepted" it had to fix, evidence that's true but beside the point, and a
summary that says more than the evidence does.

### Maintaining an agent: first habits

* **Version the prompt.** Every run file records `system_prompt_sha`. When results change, you can tell whether the prompt changed.
* **Change one thing, then re-run the backtest.** Prompt wording, tool output and thresholds all change verdicts, often in ways you didn't expect.
* **Know where the prompt's knowledge came from.** Rule 3 of the system prompt ("what has mattered at this company") came from the 8.2 signal check on the same 10 dates. That's like briefing a new analyst, and it's also a reason those dates will flatter the agent.
* **Treat tool results as data.** Text inside a vendor name or a note could try to give the agent instructions. The prompt says it isn't one; the real protection is that the agent can't change anything.

---

## 8.4 · What the first real run taught

Claude (`claude-haiku-5-5`) reviewed the 21 open jobs on 11 December: 105 tool calls,
33 seconds, 262,510 input and 32,126 output tokens.

| 11 December, 21 jobs (10 really at risk) | Balanced | Flagged | Precision | Recall |
|---|---|---|---|---|
| Fixed rules over the tools (`facts`) | 0.53 | 14 | 50% | 70% |
| Claude, prompt v1 | 0.55 | 3 | 67% | 20% |

Twenty-one jobs is too few to rank them, but the *shape* is clear: **Claude was far
too cautious.** It saw the warning signs and explained them away:

* **J-26042**: its own summary named purchase orders 15.6% above typical and a forecast at −0.8% where similar jobs sit at −9.2%, then concluded "on track". It really ends 13% over on material.
* **J-26037**: forecast 10.3% over quote (typical: 3%), up 10.5 points in a month. "On track." It really ends 43% over.
* **J-26026**: promised for 10 December, still unshipped on the 11th. "On track." It ships 8 days late.

The run also found two bugs in the code around the model: the grounding check
treated the 5 in a quoted field name (`more_than_5_days`) as a made-up number and
rejected 15 of 21 good verdicts, and the opening said "−1 days away". Both fixed
(8.3.1). *A guardrail that cries wolf gets ignored. Test guardrails on real model
output, not only on your own examples.*

### The fix: a rule screen, and the company's base rates (prompt v2)

Two changes, both aimed at the caution:

1. **The rule screen goes first.** Code runs the `facts` rules (0.72 balanced on 218 past snapshots) on each job and puts their call in the opening: *"The screening rules say: LATE, OVER BUDGET (last part lands 6 days after the latest safe date; material committed 10.3% vs typical)."* Claude checks that call with the tools, and may overrule it only with evidence, saying why. Every overrule is listed in the digest.
2. **The prompt states the base rates.** About half of open jobs end in trouble; the typical job already ends about 8% over its quote, so a job running above typical on cost usually ends over budget. And: *decide on what is more likely than not; low confidence still means choosing.*

That's a common production pattern: **rules for consistency, the model for
judgment and explanation**. The rules never miss what they're built to catch; the
model catches what they can't (a promise date already passed, a forecast already
explaining a late part) and writes the brief a PM reads.

```
python -m jobwatch run                                        # prompt v2, today's jobs
python -m jobwatch grade --from jobwatch/results/agent-<date>.json
```

## 8.5 · Running it every night

```
python -m jobwatch nightly       # review, save, log; exits 1 if any job errored or stayed undecided
python -m jobwatch runs          # the run log: one line per run
```

* **One command** for the scheduler: `scripts/jobwatch_nightly.ps1` (the schtasks line is at the top of the file). The scheduler only sees an API key saved with `setx`, not one set in a single window.
* **A run log** (`jobwatch/results/runlog.jsonl`): model, prompt version, jobs, flags, overrules, problems, tokens, seconds. Drift shows up here first: flags creeping up, tokens per job growing, a new prompt version that suddenly overrules the screen a lot.
* **Loud failures**: exit code 1 marks the scheduled run failed, instead of a quiet, half-empty brief.
* **Cost limits**: the per-run token budget from 8.3 (`JOBWATCH_TOKEN_BUDGET`).

## What I'd do next

* **A review queue in the web app.** Each flagged job's brief with approve / dismiss, so a PM stays in charge and every decision becomes a label for the next eval.
* **Backtest Claude on held-out dates.** About 12,000 input tokens per job review; 10 dates is about 2.7 million. Tune on some dates, report on others.
* **An LLM judge** that scores each brief for being specific, correct and actionable, checked against a few briefs graded by hand.

## Step 8 in one paragraph

I built an agent that reviews every open job each morning and flags the ones
heading for a late shipment or a cost overrun. I wrote the exam first: an answer
key from the simulation's hidden future and a backtest over 218 past job snapshots.
The SQL rules scored 0.50, no better than flagging everything. I gave the agent six
read-only, audited tools and checked that their facts carried signal. That showed
the old parts rule was pure noise and purchase-order commitments were the early
cost warning. Rules over those tools reached 0.72. The agent runs one conversation
per job, fills in a checked verdict form where every number must trace to a tool,
and leaves a trace. Its first real run was far too cautious, and it exposed two
bugs: one in my guardrail, one in my answer key. The fix pairs a rule screen with
the model's judgment. It runs nightly with a run log and cost limits.

---

## Words worth knowing from this step

* **Ground truth / answer key**: the correct answers you grade against.
* **Baseline**: the simplest reasonable solution; anything fancier must beat it.
* **Backtest**: replaying history to evaluate a method on many past situations.
* **Precision vs recall**: false alarms vs misses. For alerts people read, precision matters most.
* **Base rate**: how common the thing is (here 28% of open jobs). Any detector should be compared with it.
* **Tool spec**: a tool's name, description and input schema. It's all the model knows about the tool.
* **Least privilege**: give the agent its own identity with only the access its tools need.
* **Lift**: precision divided by the base rate. Below about 1.5, a signal barely helps.
* **Critical path**: the chain of work that sets the finish date. A delay off the critical path costs nothing.
* **Held-out data**: examples you didn't look at while tuning. The only fair final exam.
* **Circular evidence**: judging a cause against something the cause itself changed (late parts vs the runoff date they delayed). It always says "no problem".
* **Commitments**: cost locked in by purchase orders already placed. They show an overrun months before invoices or forecasts do.
* **Balanced accuracy**: the average of recall and specificity. Flag-everything and flag-nothing both score 0.50.
* **Structured output**: making the model answer by filling in a form (a tool with a schema) instead of free text.
* **`tool_choice`**: tells the model whether it may answer in text, must call some tool (`any`), or must call one specific tool.
* **Parallel tool calls**: several tool calls in one turn; all their results go back together.
* **Grounding check**: verifying that what the model states (here, every number and date) appears in what the tools returned.
* **Guardrail**: a check in code around the model, so a bad output is caught instead of trusted.
* **Trace**: the record of an agent's turns, tool calls and results. The agent's working.
* **Prompt caching**: the API stores the start of a prompt so that repeating it costs much less.
* **Stand-in model**: a fake or scripted model behind the same interface, for testing the loop without the real one.
* **Rule screen**: cheap, consistent rules that make a first call; the model checks it and can overrule with evidence.
* **Base rate (in a prompt)**: telling the model how often the outcome usually happens, so it doesn't default to "nothing's wrong".
* **Run log**: one line per run, for spotting drift and cost creep over time.
