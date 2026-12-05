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
