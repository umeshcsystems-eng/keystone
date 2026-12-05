# Keystone: the five-minute demo

A live walkthrough for an interview. Every step is one command and one or two sentences.
Times are targets; the whole thing fits in five minutes with room for one question.

## 10 minutes before

```powershell
cd C:\Users\umesh\Projects\keystone
.\.venv\Scripts\Activate.ps1
docker compose up -d --wait
python -m loaders cycle                 # fresh load, so health checks are green
if ($env:ANTHROPIC_API_KEY) { "key is set" }
cls
```

* Terminal: maximize it, font size 16 or larger, dark theme. Close other windows and notifications.
* Open in a browser tab: the GitHub repo (README with the CI badge) and `evals/results/latest.md`.
* Warm up the API with one throwaway question, so the first live answer isn't the slowest:
  `python -m assistant --as hana "What did we bill in 2024?"`

## The demo

**0:00 · The one-liner (README open).**
> "Keystone is a working prototype of a data, AI and automation workflow for a custom-machine
> builder, which I designed and built from scratch. It goes from source systems to a governed AI
> assistant, and every claim on this page is checkable. Let me show you four of them."

Point at the Results table, then switch to the terminal.

**0:30 · Data arrives incrementally and is tracked.**
```powershell
python simulate.py --days 1
python -m loaders runs --limit 6
```
> "This moves the simulated company forward a day. The loaders copy only what changed, using
> watermarks, and every run is logged with row counts. Running it twice loads zero new rows."

**1:15 · The data is proven, not assumed.**
```powershell
python -m loaders dq --verify
```
> "I planted 1,702 data problems on purpose: duplicates, late corrections, typos, impossible
> hours. The tests catch all of them with zero false alarms, graded against an answer key."

**2:00 · One definition per number.**
```powershell
python -m semantic describe projected_margin_pct
```
> "Every business number has one certified definition: its Power BI DAX, the SQL it compiles to,
> and a parity test proving they agree. The dashboard and the AI both read this catalog, so they
> can't disagree."

**2:30 · The assistant, with permissions.**
```powershell
python -m assistant --as hana "What did we bill each year?"
python -m assistant --as hana "What's our total PO spend by vendor?"
```
> "Hana is in finance. She gets billing, from the certified measure, with the measure named.
> Purchasing isn't in her role, so the assistant says so instead of guessing. The AI never writes
> SQL: it picks catalog names through four read-only tools, and a database role that can only read
> the semantic layer runs the query."

**3:45 · Every question is on the record.**
```powershell
python -m semantic audit --limit 8
```
> "Allowed or refused, every question is audited, with the channel it came from. The database
> itself refuses to edit or delete this log."

**4:15 · And the assistant is measured.**
```powershell
python -m evals report
```
> "Twenty-five questions from different roles: numbers, refusals, made-up metrics. The first run
> scored 24; the miss was my grader being too strict, so I fixed the grader, pinned it with a test,
> and reran to 25 of 25."

**4:45 · Close.**
> "I built it alone in a few days, but I built it the way a team would ship it: tests, CI,
> definitions, permissions, audit, evals. I'd love to hear how close this is to how your team works."

## If something goes wrong

| Problem | What to do |
| --- | --- |
| No internet, or the API is slow | Skip the live assistant. Show `python -m evals report` and the answers in `evals/results/latest.md`: "here are 25 real answers from the last run." |
| Docker won't start | Show the README results and the green CI badge; open the latest CI run on GitHub, which rebuilds everything from empty in about 35 seconds. |
| An answer looks odd live | Say so: "that's exactly why there's an eval set." Then show the report. Honesty lands better than a perfect demo. |
| Everything fails | Have a 90-second screen recording of this script ready, made in advance. |

## Questions you'll likely get

**Why not let the model write SQL?** Because then every answer could use a different definition, and
a bad prompt could read anything. Catalog names only, compiled SQL, a read-only role: the model can be
wrong about which measure to use, but it can't invent a formula or reach data it shouldn't.

**How would this scale to real data?** The patterns are the production ones: incremental loads,
idempotent writes, tests in CI, a semantic layer. In a company I'd run the cycle on a scheduler such as
Airflow, put the warehouse on Snowflake or similar, and swap `--as` for real single sign-on.

**What if a definition changes?** Change it in the catalog with a new version; the parity test must
pass again, and the audit log records which SQL answered each past question.

**What does the assistant cost to run?** The 25-case eval used about 170,000 tokens on a small, fast
model, which is a few cents for the whole run.

**What was the hardest part?** Pick one real story: the staging view that took over two minutes until
materialized CTEs brought it to 0.36 seconds, or the vector search that missed a match until a recall
test caught it.

---
*KEYSTONE · an independent working prototype by Umesh Chandra Bandla. Synthetic data only. Not affiliated with or endorsed by SDC.*
