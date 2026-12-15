# Keystone

[![CI](https://github.com/umeshcsystems-eng/keystone/actions/workflows/ci.yml/badge.svg)](https://github.com/umeshcsystems-eng/keystone/actions/workflows/ci.yml)

**A data platform and governed AI assistant for an engineer-to-order manufacturer, built end to end on simulated data.**

> **KEYSTONE · an independent working prototype**
> A data, AI and automation workflow for a custom-machine builder, modeled on the kind of work SDC Automation does.
> Designed and built from scratch by **Umesh Chandra Bandla**, December 2026. The commit history shows it built step by step.
> *Synthetic data only. Not affiliated with or endorsed by SDC.*

Keystone follows one idea from source system to AI answer: **a number is only useful if everyone gets the same one,
and can prove where it came from.** It simulates a custom-machine builder's ERP and timesheets, copies the data
incrementally into a PostgreSQL warehouse, models it Kimball-style, proves it with tests, publishes certified
business measures, and puts a Claude assistant on top that can only answer from those measures, for the people
allowed to see them, with every question audited.

## See it

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/img/chat.png"><img src="docs/img/chat.png" alt="Keystone chat: a question answered from certified measures, with the SQL it ran shown underneath"></a>
      <br><sub><b>Chat.</b> Claude answers only by calling certified measures. "How I got this" shows the exact SQL and rows behind every number.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="docs/img/dashboard-finance.png"><img src="docs/img/dashboard-finance.png" alt="Finance dashboard with billed, collected, days to pay and monthly billing"></a>
      <br><sub><b>Finance dashboard.</b> Pick a reporting period; every tile says what it's based on (invoice date, or a forecast snapshot) and shows its definition on hover.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/img/dashboard-locked-sales.png"><img src="docs/img/dashboard-locked-sales.png" alt="Operations dashboard viewed by a sales engineer, with labor and purchasing tiles locked"></a>
      <br><sub><b>Same page, different role.</b> A sales engineer sees job metrics; labor and purchasing tiles lock and say why.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="docs/img/dashboard-purchasing-dark.png"><img src="docs/img/dashboard-purchasing-dark.png" alt="Purchasing dashboard in dark mode"></a>
      <br><sub><b>Purchasing, dark mode.</b> Charts are hand-drawn SVG with no chart library, so the app runs fully offline.</sub>
    </td>
  </tr>
</table>

## Results

| What | Proof | Where |
| --- | --- | --- |
| Whole platform rebuilds from empty databases | **~35 s** in CI on every push, 10 stages | `scripts/ci.sh` |
| Planted data problems caught | **1,702 of 1,702**, **0 false alarms**, graded against an answer key | `python -m loaders dq --verify` |
| Re-running a load changes nothing | **0 new rows** on a second run (idempotent) | CI stage 4 |
| Certified measures match their Power BI (DAX) definitions | **24 of 24**, across 6,940 groups | `python -m semantic parity` |
| AI assistant evaluation | **25 of 25** (answers, refusals, no invented numbers) | [`evals/results/latest.md`](evals/results/latest.md) |
| Every question audited, history can't be rewritten | append-only audit log; `UPDATE`/`DELETE`/`TRUNCATE` refused | `python -m semantic audit` |
| Web app: streaming chat + role-aware dashboards | every tile a certified query; locked tiles say why | `python -m web` |

## Architecture

```mermaid
flowchart LR
    subgraph Sources["1 · Source systems (simulated)"]
        ERP[(ERP<br/>12 tables)]
        TK[/Timesheets<br/>daily CSV/]
    end
    subgraph WH["Warehouse · Postgres + pgvector"]
        RAW[raw<br/>every version]
        STG[staging<br/>typed, flagged]
        DW[marts<br/>Kimball star]
        SEM[semantic<br/>24 certified measures]
    end
    subgraph Guard["Guards"]
        DQ[27 data tests<br/>18 health checks<br/>CI]
        ACC[access policy<br/>+ audit log]
    end
    ERP -- "2 · incremental copy<br/>(watermarks)" --> RAW
    TK -- "file manifest<br/>(checksums)" --> RAW
    RAW -- 3 --> STG --> DW --> SEM
    DQ -. "4 · proves" .-> DW
    SEM -- "5 · safe compiler<br/>READ ONLY role" --> ACC
    ACC --> TOOLS[4 read-only tools]
    TOOLS --> MCP[MCP server<br/>Claude Desktop]
    TOOLS --> AI["6 · Claude assistant"]
    AI --> EV[25-case eval set]
    AI --> WEB["7 · Web chat"]
```

## Build steps

Every step is its own commit, in order; `docs/` has the notes for each.

| Step | What got built | Notes |
| --- | --- | --- |
| 1 | Simulated ERP + daily timesheet files for **Ridgeway Automation**, with 10 kinds of planted data problems and an answer key | [step 1](docs/step1-source-systems.md) |
| 2 | Incremental ERP loader (watermarks, 1-hour lookback, atomic commits), file loader (manifest, checksums), run log, 18 health checks | [step 2](docs/step2-raw-loaders.md) |
| 3 | Typed staging (latest version wins, flag never delete, quarantine) and a Kimball model: dimensions, facts, an accumulating milestone snapshot, a monthly estimate-at-completion snapshot | [step 3](docs/step3-staging-and-model.md) |
| 4 | 27 data tests + 5 monitors graded against the answer key; GitHub Actions CI from empty databases | [step 4](docs/step4-data-quality-and-ci.md) |
| 5 | Certified measure catalog: DAX translated to SQL with parity tests, a safe query compiler, pgvector semantic search | [step 5](docs/step5-semantic-layer.md) |
| 6 | Per-person permissions and an append-only audit log; a read-only MCP server; a Claude assistant; a 25-case evaluation set | [step 6](docs/step6-assistant.md) |
| 7 | Web chat with streaming answers, role switcher and "how I got this" (7.1); dashboards on the same measures (7.2) | [step 7](docs/step7-web.md) |
| 8 *(in progress)* | **Job Watch agent.** 8.1: answer key, SQL baseline, grader, backtest over 10 past dates (bar to beat: F1 0.44). 8.2: six read-only, audited investigation tools and a signal check (the baseline's parts rule is pure noise; PO commitments are the early cost warning). 8.3: the agent loop (one conversation per job, a checked verdict form with a grounding check, traces, a morning digest), a scripted stand-in for testing, and two fixes to the exam (the key now matches the books; balanced accuracy). Rules over the agent's tools: 0.72 balanced vs the baseline's 0.50 | [step 8](docs/step8-jobwatch.md) |

## Try it

Requirements: Docker Desktop, Python 3.11+, git. For the assistant, an `ANTHROPIC_API_KEY` environment variable.

```bash
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt
docker compose up -d --wait            # Postgres (port 5433) with the erp and warehouse databases

python -m generator init               # create the ERP
python -m generator run --as-of 2026-11-30    # ~3 years of company history, a few seconds
python -m loaders migrate              # warehouse tables, roles and audit log
python -m loaders cycle                # load, rebuild the marts, run health checks
python -m loaders dq --verify          # data tests + proof every planted problem is caught
python -m semantic sync                # certified measures + search documents
```

Then the parts worth seeing:

```bash
python -m semantic query on_time_delivery_pct --by vendor_name --where item_category=Robot
python -m semantic query labor_cost --as mika          # refused: sales can't see labor cost
python -m semantic audit                               # every question, allowed or refused
python scripts/mcp_smoke.py                            # the MCP server, started like Claude Desktop starts it
python -m assistant --as hana                          # chat with the assistant as Hana from finance
python -m web                                          # chat + dashboards in the browser: http://127.0.0.1:8000
python -m evals report                                 # the last evaluation run (no API key needed)
bash scripts/ci.sh                                     # everything, from empty databases
```


## Design decisions

* **Simulated, not scraped.** No public dataset links quotes, parts, timesheets and schedules for custom
  machines, and real company data is private. A deterministic simulator (seed 1998) gives realistic patterns,
  planted problems with an answer key, and identical numbers on every machine.
* **Copy only what changed.** Watermarks with a lookback window, unique keys that make reloads harmless, and
  rows + watermark + run status committed together. The second run of the same day loads zero rows.
* **Flag, never delete.** Bad rows are kept with a reason in a quarantine view, so they can be fixed, counted
  and traced to the source file and line.
* **One definition per number.** Measures live in a catalog with their DAX, their SQL and a parity test.
  Dashboards and the assistant both read the catalog, so they can't disagree.
* **The AI never writes SQL.** It chooses catalog names through four read-only tools. Three guards sit behind
  them: a role policy, a compiler that only accepts catalog names, and a database role that can only read the
  semantic layer. There is no "run SQL" tool to misuse.
* **Measure the assistant.** A 25-case eval with live ground truth checks numbers, refusals and declines. The
  first run scored 24 of 25; the miss was the grader being too strict, which was fixed and pinned with a
  regression test.

## do next

* Run the cycle on a scheduler (Airflow or Dagster) instead of the simulator loop, with alerts to Teams.
* Replace `--as` with real sign-in (SSO) so the assistant knows who's asking without being told.
* More eval cases from real user questions, tracked over time and across models.

## The fictional company

| | |
| --- | --- |
| People | ~97 employees in 14 teams across Engineering, Shop, Project Management, Growth and Sales, Finance, Operations |
| Work | ~42 custom machines a year across 7 machine types, $150k to $1.5M each |
| History | ERP went live 1 Jan 2024; the simulation runs forward from there |
| Built-in cause and effect | engineering overruns delay design release; one chronically late vendor per part category delays builds; late shipments delay invoices and cash; project managers' early estimates are optimistic |

## Repository layout

```
generator/          simulator for the source systems (Step 1)
source_erp/         ERP schema
loaders/            warehouse loaders, run log, health checks, mart build, data quality (Steps 2-4)
warehouse/          warehouse migrations (numbered SQL, applied once each, checksummed)
semantic/           measure catalog, safe compiler, parity, search (Step 5); access policy, audit log
                    and the four shared read-only tools (Step 6)
keystone_mcp/       read-only MCP server for Claude Desktop or any MCP client (Step 6)
assistant/          Claude assistant: tool loop + terminal chat (Step 6)
evals/              25-case evaluation set, grader and saved results (Step 6)
web/                web app: chat with streaming answers and role-aware dashboards (Step 7)
keystone_about.py   the "independent prototype" banner shown on every interface
simulate.py         fast-forward the company and run the pipeline day by day
scripts/            ci.sh (the whole project from empty databases), mcp_smoke.py, web_smoke.py
tests/              unit tests: determinism, realism, access policy, assistant loop, grader
docs/               step-by-step build notes
```

---
*KEYSTONE · an independent working prototype by Umesh Chandra Bandla. Synthetic data only. Not affiliated with or endorsed by SDC.*
