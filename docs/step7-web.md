# Step 7: the web interface

## 7.1 Web chat

`python -m web` serves a chat page at http://127.0.0.1:8000 (local only). It's the same assistant
as Step 6, in the browser.

```
browser ── POST /api/chat ──► web/app.py ──► assistant.agent.ask(channel="web") ──► semantic.tools ──► access ──► Postgres
   ▲                              │
   └── server-sent events ◄───────┘   step · text · turn · done · error
```

**What's on the page**

* A header with a "viewing as" switcher. Picking Hana, Mika, Ren and so on changes which models
  the assistant can use, so the same question can be shown answered, or refused, by role. This is
  a demo switch; a real deployment would take the person from single sign-on.
* The prototype ribbon and banner (from `keystone_about.py`) on every view.
* Suggested questions per role, including one outside the role, labelled so it can be shown refusing.
* Streaming answers: the text appears as Claude writes it, and a chip appears for each tool call
  (queried, searched, read a definition, or refused).
* "How I got this" under each answer: the certified measures, the compiled SQL and parameters, and
  the first rows the query returned, or the access policy's reason for a refusal.
* Light and dark themes follow the operating system.

**How it's built**

* Backend: Starlette (already installed as part of the MCP library) and uvicorn. No new services.
* Frontend: one HTML file, one stylesheet and one script, no build step. A small markdown renderer
  escapes everything before formatting, so model output can't inject HTML.
* Streaming: the assistant gained `on_text` and `on_turn` callbacks and uses the API's streaming
  mode when they're set. The agent runs in a worker thread and pushes events into a queue that the
  response streams out as server-sent events.
* Conversations are kept in memory per person and conversation id (capped at 100); switching
  person starts a new conversation.
* Migration 013 adds `web` to the audit log's allowed channels, so browser questions are audited
  separately from the command line, MCP and evals.

**Tests**: `scripts/web_smoke.py` (CI stage 10) drives the page and API against the real warehouse
with a scripted stand-in for Claude: streamed events arrive in order, the tool call really runs and
returns certified SQL and rows, finance is refused purchasing, an inactive user is refused, empty
questions are rejected, and web requests are audited with channel `web`.

## 7.2 Dashboards

Tabs in the same app: **Operations**, **Finance**, **Purchasing** and **Data health**.

* Every business tile is a certified query, run for the person viewing the page through
  `semantic.access`. A tile outside the role comes back locked, with the reason in plain words
  ("sales role doesn't include labor"), and every tile query is audited with channel `web`.
  KPI tiles that share a model are fetched in a single query.
* Charts are drawn by hand (HTML bars and an SVG column chart), with no chart library, so they
  match the page, work offline and follow the light and dark themes.
* Each chart has an **Ask about this** button that opens the chat with a follow-up question, so
  a dashboard becomes the start of a conversation rather than the end of one.
* **Data health** reads the pipeline's own run log, health checks, data tests and quarantine
  counts from the `ops` schema. It holds no business figures, so every role sees it.

The tiles are declared in `web/dashboards.py`: adding one is a measure, a dimension, a chart
type and a follow-up question. `scripts/web_smoke.py` checks a full dashboard for finance, an
all-locked one for sales, a mixed one, data health, and a 404 for an unknown dashboard.


### Reporting periods and labels

Feedback on the first version: the KPI cards needed context (which period? which date?), and the
word "certified" under each number could read as audited or company-approved figures. Changes:

* A **reporting period** selector on each business dashboard: all time, last 12 months, year to
  date, 2025, 2024. It filters models that have a date (labor by work date, purchasing by PO order
  date, billing by invoice date) through the compiler's existing `date_from`/`date_to`.
* Jobs and job forecasts are current snapshots, so their tiles say so ("latest forecast · period
  doesn't apply") rather than quietly ignoring the selector.
* Each tile's footer states what the number is based on instead of "certified", and hovering it
  shows the catalog definition. In this project "certified" only means "defined once in the
  metric catalog and checked against its DAX twin"; it never meant audited financials.
* **Projected margin** carries a visible note: calculated from each job's latest cost forecast
  (estimate at completion), not booked profit.
* A **Synthetic data** label sits in every dashboard header, not only in the top banner.
* "Ask about this" passes the selected period to the chat, so the follow-up answers the same
  question the tile showed.

`scripts/web_smoke.py` checks that 2025 billing is smaller than all-time billing, the 2025
monthly chart has 12 bars, snapshot tiles are labeled, and an unknown period is rejected.
