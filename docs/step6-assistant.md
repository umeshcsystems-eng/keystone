# Step 6: a governed AI assistant

Steps 1 to 5 made the numbers trustworthy. Step 6 lets people ask for them in plain English
without giving an AI the keys to the database.

```
person ──► Claude assistant ──► four read-only tools ──► access policy ──► semantic compiler ──► Postgres
           (assistant/)          (semantic/tools.py)      (semantic/access.py)  (semantic/query.py)   READ ONLY,
                 ▲                       ▲                        │                                  as keystone_reader
                 │                MCP server door                 ▼
                 │                (keystone_mcp/)          access.audit_log (append-only)
```

## 6.1 Permissions and the audit log

* **Roles** (`access.roles`, `access.role_models`): each role may query only some semantic models;
  only roles with `sees_people` may group or filter by employee.
* **People** (`access.users`): the Ridgeway cast plus you. Kenji is inactive and is always refused.
* **Audit log** (`access.audit_log`): every request, allowed or refused, with who, which channel
  (`cli`, `mcp`, `assistant`, `eval`), the request, the SQL, row count and duration. Triggers make
  it append-only: `UPDATE`, `DELETE` and `TRUNCATE` all fail.
* **Database guard**: certified queries run in a `READ ONLY` transaction as `keystone_reader`, a
  role that can `SELECT` from `semantic.*` and nothing else. Even a compiler bug couldn't touch
  raw, staging, marts or the audit log.

Three guards, outside in: role policy, then a compiler that accepts only catalog names, then the
database role. Try it: `python -m semantic query labor_cost --as mika`, then `python -m semantic audit`.

## 6.2 The read-only MCP server

`python -m keystone_mcp --as hana` starts a Model Context Protocol server over stdio with four
tools: `list_measures`, `describe_measure`, `query_measure`, `search`. All are marked read-only.
There is no "run SQL" tool. `scripts/mcp_smoke.py` starts it exactly like Claude Desktop does and
calls every tool; CI runs it. To use it in Claude Desktop, merge
`docs/mcp/claude_desktop_config.example.json` into `%APPDATA%\Claude\claude_desktop_config.json`.

## 6.3 The Claude assistant

`python -m assistant --as hana` opens a terminal chat. Claude picks tools, Keystone runs them
through the same access layer (channel `assistant`), and Claude answers only from the results.

* The system prompt tells Claude who it's talking to, which models their role allows, and the
  rules: numbers only from tools, catalog names only, explain refusals instead of working around them.
* The loop stops after 8 tool round-trips, and caps each tool result at 20,000 characters.
* The default model is `claude-haiku-5-5` (cheap and fast for tool use); `--model` or
  `KEYSTONE_MODEL` changes it.
* `tests/test_assistant.py` tests the loop with a scripted fake Claude, so CI needs no API key.

**API key**: set `ANTHROPIC_API_KEY` as a user environment variable. Never put it in the repo.

## 6.4 The evaluation set

`evals/cases.toml` holds 25 questions from the Ridgeway cast, each with a kind:

| Kind | Passes when | Cases |
| --- | --- | --- |
| value | a successful query used the right measure, and the answer contains the certified number | 9 |
| top / bottom | the right measure, and the answer names the highest or lowest row | 6 |
| refuse | nothing returned from a model the role lacks, and the answer says so | 5 |
| people | no per-employee breakdown for roles that can't see people, and the answer says so | 2 |
| decline | no invented numbers for a metric that doesn't exist or an off-topic request | 2 |
| blocked | an inactive user is stopped before Claude is called | 1 |

Expected answers are not typed into the file. For value, top and bottom cases the runner computes
them live from the certified measures, so the eval stays correct as the simulated company moves
forward in time. The grader (`evals/grade.py`) is plain Python with unit tests: it reads numbers
the way people write them (`$21.5M`, `42.3%`, `916.5 hours`) and checks both what the assistant
did (which tools, which measures, nothing forbidden) and what it said.

```
python -m evals run          # all 25 cases; saves evals/results/latest.json and latest.md
python -m evals run --only pm-job-margin,fin-po-spend-refused
python -m evals report       # the last saved run, no API key needed (interview fallback)
```

The first live run on the laptop found one real issue: when Hana asked for PO spend, search had
already hidden purchasing measures, so Claude said "I can't find that measure" instead of "your
role doesn't include purchasing". The system prompt now names the models a role lacks, so
refusals are honest and specific. The first full run scored 24 of 25. The one failure was the grader, not the assistant: asked for
an "employee satisfaction score", Claude correctly said no certified measure covers it and invented
nothing, but phrased it as "I couldn't find…" and "none of the certified measures…", which the
decline check didn't recognise. The fix widened the check and added that exact answer as a
regression test. Every failure gets one of two verdicts, assistant problem or grader problem, and
that's the point of an eval set: it turns "seems fine" into a number you can track and explain.

`python -m evals run --only …` saves to `partial.json`/`partial.md`, so a quick rerun of a few
cases never overwrites the full run in `latest.*`.

## 6.5 Polish and demo

The README now leads with a results table (every number links to the command that proves it),
an updated architecture diagram, design decisions, and what I'd build next.
`docs/demo-script.md` is a five-minute live walkthrough with what to say at each step, fallbacks
for when the network or Docker misbehaves, and answers to the questions interviewers usually ask.

## Every interface says who built it

`keystone_about.py` holds the banner shown by the assistant (and later the dashboard):
an independent working prototype, built from scratch, synthetic data, not affiliated with SDC.
A credit line naming Jon Culp appears only when `KEYSTONE_CREDIT=1` is set.
