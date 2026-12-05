# Keystone

[![CI](https://github.com/umeshcsystems-eng/keystone/actions/workflows/ci.yml/badge.svg)](https://github.com/umeshcsystems-eng/keystone/actions/workflows/ci.yml)

**A data platform and governed AI assistant for an engineer-to-order manufacturer, built end to end on simulated data.**

> **KEYSTONE · an independent working prototype**
> A data, AI and automation workflow for a custom-machine builder, modeled on the kind of work SDC Automation does.
> Designed and built from scratch by **Umesh Chandra Bandla**, December 2026. The commit history shows it built step by step.
> *Synthetic data only. Not affiliated with or endorsed by SDC.*

Keystone models the data work of a custom-automation machine builder: every machine is a one-off project that is quoted, designed, purchased, built, tested and supported. The business runs on project data such as bills of material, purchase orders, labor hours, schedules and cost forecasts. Keystone copies that data out of the source systems, loads it into a PostgreSQL warehouse with a Kimball dimensional model, publishes a catalog of certified business measures, and puts a Claude assistant on top that answers questions only from certified data, with per-person permissions, audit logging and an evaluation set.

> All data is synthetic. The company, **Ridgeway Automation Co.**, is fictional; its shape (teams, machine platforms, cost structure, project lifecycle) is modeled on how custom-automation builders describe their business publicly.

## Architecture

```mermaid
flowchart LR
    subgraph Sources["Source systems (simulated)"]
        ERP[(ERP<br/>Postgres)]
        TK[/Timekeeping<br/>daily CSV files/]
    end
    subgraph WH["Warehouse (Postgres + pgvector)"]
        RAW[raw<br/>exact copies]
        STG[staging<br/>typed, cleaned views]
        DW[marts<br/>Kimball facts + dims]
        SEM[semantic<br/>certified measures]
        OPS[ops<br/>run log, health, DQ results]
    end
    ERP -- hourly incremental copy --> RAW
    TK -- daily file load --> RAW
    RAW --> STG --> DW --> SEM
    SEM --> MCP[Read-only MCP server<br/>permissions + audit log]
    MCP --> AI[Claude assistant<br/>+ evaluation set]
```

## Build plan (4 days)

| Step | Day | What gets built | Status |
| --- | --- | --- | --- |
| 1 | 1 | Simulated source systems: ERP database + daily timekeeping files, with deliberate data-quality problems | Done |
| 2 | 1 | Raw-layer loaders: hourly incremental ERP copy (watermarks), daily file loads, run tracking, health checks | Done |
| 3 | 2 | Typed staging views and the Kimball model: conformed dimensions, labor and purchasing facts, a job-milestone accumulating snapshot, a monthly job-financials snapshot (estimate at completion) | Done |
| 4 | 2 | Data-quality checks that catch every injected problem, plus GitHub Actions CI | Done |
| 5 | 3 | Certified measures catalog: measures written in DAX translated to SQL with parity tests; pgvector semantic search | Done |
| 6 | 4 | Per-person permissions and an append-only audit log (6.1); read-only MCP server (6.2); Claude assistant (6.3); evaluation set (6.4); demo (6.5) | 6.1–6.4 done |

## Quick start

Requirements: Docker Desktop, Python 3.11+, git.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

docker compose up -d --wait        # Postgres with the erp and warehouse databases
python -m generator init           # create the ERP tables
python -m generator run --as-of 2026-11-30   # load ~3 years of history (a few seconds)

python -m loaders migrate          # create the warehouse tables
python -m loaders cycle            # load ERP + timekeeping, rebuild the marts, run health checks
python simulate.py --days 7        # fast-forward a week, running the pipeline after each day
python -m loaders runs             # the run log
python -m loaders dq --verify      # data-quality tests + proof every planted problem is caught
python -m semantic sync            # certified measures + search documents into the warehouse
python -m semantic parity          # prove every SQL measure equals its DAX definition
python -m semantic query on_time_delivery_pct --by vendor_name --where item_category=Robot
python -m semantic search "which suppliers deliver late"
python -m semantic users           # who may see which models (Step 6)
python -m semantic query labor_cost --as mika   # refused: sales can't see labor cost
python -m semantic audit           # every question, allowed or refused
python scripts/mcp_smoke.py        # start the MCP server the way Claude Desktop does; call every tool
python -m assistant --as hana      # chat with the Claude assistant (needs ANTHROPIC_API_KEY)
python -m evals run                # 25-question evaluation of the assistant; python -m evals report shows the last run
pytest -q                          # determinism, realism, access policy and assistant-loop tests
```

Postgres listens on port **5433** on your machine (5432 inside the container), so it can run next to another local Postgres. Connection settings come from `ERP_DSN`, `WAREHOUSE_DSN` and `LANDING_DIR` if set (see `.env.example`).

## The fictional company

| | |
| --- | --- |
| People | ~97 employees in 14 teams across Engineering, Shop, Project Management, Growth and Sales, Finance, Operations |
| Work | ~42 custom machines a year across 7 machine types, $150k to $1.5M each |
| History | ERP went live 1 Jan 2024; the simulation runs forward from there |
| Built-in cause and effect | engineering overruns delay design release; one chronically late vendor per part category delays builds; late shipments delay invoices and cash; project managers' early estimate-to-complete figures are optimistic |

## Repository layout

```
generator/        simulator for the source systems (Step 1)
source_erp/       ERP schema
loaders/          warehouse loaders, run log, health checks, build, data quality (Steps 2-4)
semantic/         measure catalog, safe query compiler, parity tests, semantic search (Step 5);
                  access policy + audit log, the four shared read-only tools (Step 6)
keystone_mcp/     read-only MCP server for Claude Desktop or any MCP client (Step 6)
assistant/        Claude assistant: tool loop + terminal chat (Step 6)
evals/            25-case evaluation set, grader and saved results (Step 6)
keystone_about.py the "independent prototype" banner shown on every interface
warehouse/        warehouse migrations (numbered SQL, applied once each)
simulate.py       fast-forward the company and run the pipeline day by day
scripts/ci.sh     the whole project from an empty database (what CI runs)
.github/          GitHub Actions workflow
infra/            database bootstrap
tests/            automated tests
docs/             step-by-step build notes
data/             generated files (git-ignored; recreate any time from the seed)
```

See `docs/` for detailed notes on each step: what was built, why, and the trade-offs.
