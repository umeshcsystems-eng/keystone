"""
Step 7.1: the web chat.

A small Starlette app with one page and four JSON endpoints:

    GET  /              the chat page (web/static/index.html)
    GET  /api/about     banner text, the model, and whether an API key is configured
    GET  /api/people    active people with their role, models and suggested questions
    POST /api/chat      ask a question; the reply streams back as server-sent events:
                          step  a tool call finished (ok or refused), with its summary
                          text  a piece of the answer as Claude writes it
                          turn  Claude asked for tools, so text so far was a preamble
                          done  the final answer, tool details ("how I got this"), token counts
                          error something went wrong; the message says what
    POST /api/reset     forget a conversation
    GET  /api/dashboard/{name}?user=…&period=…   one dashboard's tiles for that person and period
    GET  /api/health    the pipeline's own vital signs (7.2)

The browser is just another door into semantic.tools: same roles, same read-only database
role, and every tool call is audited with channel = 'web'. Conversations live in memory.

"Viewing as" someone is a demo switch for showing how roles change answers. A real
deployment would take the person from single sign-on instead.
"""
from __future__ import annotations

import json
import os
import queue
import threading
from collections import OrderedDict
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import keystone_about
from assistant import agent
from loaders import db
from semantic import access

from . import dashboards

STATIC = Path(__file__).parent / "static"
MAX_QUESTION = 2000
MAX_CONVERSATIONS = 100
CONVERSATIONS: OrderedDict[str, list] = OrderedDict()   # "user:conversation_id" -> messages
LOCK = threading.Lock()

# Questions that show off each role, including one its role can't answer.
SUGGESTIONS = {
    "analyst": ["Which machine types make the most money?", "Which vendors deliver late most often?",
                "How has billing changed year over year?", "Which team logs the most hours?"],
    "finance": ["What did we bill each year?", "What share of invoices get paid late?",
                "Which customers take longest to pay?", "What's our PO spend by vendor?"],
    "project_manager": ["What's our on-time shipment rate by machine type?",
                        "What's the projected margin on job J-26026?",
                        "Which vendors are slowest on robot parts?", "Show billing by customer"],
    "purchasing": ["Which vendors deliver on time most often?", "What's the average lead time by item category?",
                   "What was our PO spend by year?", "How much have we billed customers?"],
    "sales": ["Which machine type has the highest contract value?", "How many jobs do we have per industry?",
              "Which customers have the most jobs?", "What's our total labor cost?"],
    "engineering": ["Which team logged the most hours?", "Which jobs used the most labor hours?",
                    "What's utilization by department?", "How long do customers take to pay?"],
}
OFF_LIMITS = {   # the last suggestion for each role is one it can't see
    "finance": True, "project_manager": True, "purchasing": True, "sales": True, "engineering": True,
}


async def index(request: Request):
    return FileResponse(STATIC / "index.html")


async def about(request: Request):
    return JSONResponse({"title": keystone_about.TITLE, "lines": keystone_about.LINES,
                         "disclaimer": keystone_about.DISCLAIMER, "model": agent.MODEL,
                         "api_key": bool(os.getenv("ANTHROPIC_API_KEY"))})


async def people(request: Request):
    with db.warehouse() as conn:
        rows = access.users(conn)
    out = []
    for uid, name, role, active, sees_people, models in rows:
        if not active or uid in access.SERVICE_ACCOUNTS:     # agents aren't people you can act as
            continue
        ideas = SUGGESTIONS.get(role, [])
        out.append({"id": uid, "name": name, "role": role, "models": (models or "").split(", "),
                    "sees_people": sees_people,
                    "suggestions": [{"text": q, "off_limits": OFF_LIMITS.get(role, False) and i == len(ideas) - 1}
                                    for i, q in enumerate(ideas)]})
    return JSONResponse(out)


def _sse(kind: str, data: dict) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, default=str)}\n\n"


def _remember(key: str, messages: list) -> None:
    with LOCK:
        CONVERSATIONS[key] = messages
        CONVERSATIONS.move_to_end(key)
        while len(CONVERSATIONS) > MAX_CONVERSATIONS:
            CONVERSATIONS.popitem(last=False)


async def chat(request: Request):
    body = await request.json()
    user = str(body.get("user", "")).strip()
    question = str(body.get("message", "")).strip()
    key = f"{user}:{str(body.get('conversation', ''))[:64]}"
    if not user or not question:
        return JSONResponse({"error": "user and message are required"}, status_code=400)
    if len(question) > MAX_QUESTION:
        return JSONResponse({"error": f"questions are limited to {MAX_QUESTION} characters"}, status_code=400)
    if not os.getenv("ANTHROPIC_API_KEY"):
        return JSONResponse({"error": "ANTHROPIC_API_KEY is not set on the server"}, status_code=503)

    events: queue.Queue = queue.Queue()
    with LOCK:
        history = CONVERSATIONS.get(key)

    def work():
        try:
            a = agent.ask(
                question, user, history, channel="web",
                on_step=lambda s: events.put(_sse("step", {"tool": s.tool, "status": s.status,
                                                            "summary": s.summary})),
                on_text=lambda t: events.put(_sse("text", {"t": t})),
                on_turn=lambda: events.put(_sse("turn", {})))
            _remember(key, a.messages)
            events.put(_sse("done", {
                "text": a.text, "model": a.model, "tokens": a.input_tokens + a.output_tokens,
                "steps": [{"tool": s.tool, "status": s.status, "summary": s.summary, "input": s.input,
                           "detail": s.detail} for s in a.steps]}))
        except access.AccessDenied as exc:
            events.put(_sse("error", {"message": f"Refused: {exc}"}))
        except Exception as exc:                       # network, API limits, database down
            events.put(_sse("error", {"message": f"{type(exc).__name__}: {exc}"}))
        finally:
            events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream():
        while (item := events.get()) is not None:
            yield item

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def dashboard(request: Request):
    name = request.path_params["name"]
    if name not in dashboards.DASHBOARDS:
        return JSONResponse({"error": f"unknown dashboard '{name}'"}, status_code=404)
    try:
        return JSONResponse(dashboards.build(name, request.query_params.get("user", ""),
                                             request.query_params.get("period", "all")))
    except access.AccessDenied as exc:
        return JSONResponse({"error": f"Refused: {exc}"}, status_code=403)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def health(request: Request):
    return JSONResponse(dashboards.health())


async def reset(request: Request):
    body = await request.json()
    with LOCK:
        CONVERSATIONS.pop(f"{body.get('user', '')}:{body.get('conversation', '')}", None)
    return JSONResponse({"ok": True})


app = Starlette(routes=[
    Route("/", index),
    Route("/api/about", about),
    Route("/api/people", people),
    Route("/api/chat", chat, methods=["POST"]),
    Route("/api/reset", reset, methods=["POST"]),
    Route("/api/dashboard/{name}", dashboard),
    Route("/api/health", health),
    Mount("/static", StaticFiles(directory=STATIC), name="static"),
])
