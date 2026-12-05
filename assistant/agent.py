"""
Step 6.3: the Claude assistant.

Claude reads a question, decides which of the four read-only tools to call,
and answers only from what the tools return. The loop:

    question ─► Claude ─► tool calls? ─yes─► run each through semantic.tools ─┐
                  ▲                                                          │
                  └──────────── tool results (or "Refused: …") ◄─────────────┘
                  │ no more tool calls
                  ▼
               answer

Claude never sees a database connection or writes SQL. It chooses catalog
names; the semantic compiler writes the SQL; the access layer applies the
person's role; every tool call is audited with channel = 'assistant'.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Callable

from loaders import db
from semantic import access, tools

MODEL = os.getenv("KEYSTONE_MODEL", "claude-haiku-5-5")
MAX_STEPS = 8              # tool round-trips per question before giving up
MAX_RESULT_CHARS = 20_000  # keep one tool result from flooding the context


@dataclass
class Step:
    tool: str
    input: dict
    status: str            # "ok" or "refused"
    summary: str
    detail: dict | None = None   # for query_measure: the certified SQL and the first rows ("how I got this")


@dataclass
class Answer:
    text: str
    steps: list[Step] = field(default_factory=list)
    messages: list = field(default_factory=list)     # the full conversation, for follow-up questions
    model: str = MODEL
    input_tokens: int = 0
    output_tokens: int = 0


def system_prompt(p: access.Principal) -> str:
    people = ("They may see people-level detail (employee names)." if p.sees_people
              else "They may NOT see people-level detail: never group or filter by employee.")
    other = sorted(set(tools.CAT.models) - set(p.models))
    outside = (f"Keystone also has these models, which their role does NOT include: {', '.join(other)}. "
               "Their measures are hidden from this person's tools. If a question needs one of them "
               "(for example purchasing = POs, vendors, lead times; billing = invoices, payments; "
               "jobs = contract value, shipments; labor = hours, labor cost; job_financials = margins, "
               "estimate at completion), say clearly that this data exists but their role doesn't "
               "include it." if other else "")
    return f"""\
You are Keystone's analytics assistant for Ridgeway Automation, a fictional builder of custom
automation machines (robotic cells, assembly lines, test stations). All data is synthetic.

You are talking to {p.display_name}, role: {p.role}.
Their role may use these semantic models: {", ".join(sorted(p.models))}. {people}
{outside}

Rules:
1. Answer business questions only with numbers returned by the tools. Never estimate or invent a
   number. Simple arithmetic on returned values is fine if you say what you calculated.
2. Find the right certified measure with search or list_measures, check describe_measure when the
   meaning or dimensions are unclear, then call query_measure. Use only names the tools give you.
3. If a tool answers "Refused", explain plainly what this person's role can't see. Do not try to
   get the same information another way. Suggest asking the data team if they need access.
4. Be concise: lead with the answer, add a small markdown table when there are several rows, and
   end with one line: "Measure: <label> (<name>)".
5. If the question isn't about Ridgeway's data, say you can only answer from Keystone's certified
   metrics."""


def summarize(name: str, args: dict, result: dict | None, refusal: str | None) -> str:
    if refusal:
        return refusal.replace("Refused: ", "")[:160]
    if name == "query_measure":
        by = f" by {', '.join(args['by'])}" if args.get("by") else ""
        where = f" where {args['where']}" if args.get("where") else ""
        return f"{', '.join(args.get('measures', []))}{by}{where} → {result['row_count']} rows"
    if name == "search":
        return f"\"{args.get('question', '')}\" → {', '.join(h['ref'] for h in result['results'])}"
    if name == "describe_measure":
        return f"{args.get('name')}: {result.get('label', '')}"
    return f"{len(result.get('measures', []))} measures available"


def query_detail(result: dict) -> dict:
    return {"measures": [m["name"] for m in result.get("measures", [])], "sql": result.get("sql"),
            "params": result.get("params"), "columns": result.get("columns"),
            "rows": result.get("rows", [])[:20], "row_count": result.get("row_count")}


def _create(client, on_text, **request):
    """One model call. With on_text, stream the reply so text appears as it's written."""
    if on_text is None:
        return client.messages.create(**request)
    with client.messages.stream(**request) as stream:
        for piece in stream.text_stream:
            on_text(piece)
        return stream.get_final_message()


def load_principal(user: str) -> access.Principal:
    with db.warehouse() as conn:
        conn.autocommit = True
        return access.load_principal(conn, user)


def ask(question: str, user: str, history: list | None = None, *, client=None, model: str | None = None,
        channel: str = "assistant", principal: access.Principal | None = None,
        run_tool: Callable[[str, dict, str, str], dict] = tools.call,
        on_step: Callable[[Step], None] | None = None,
        on_text: Callable[[str], None] | None = None,
        on_turn: Callable[[], None] | None = None) -> Answer:
    """Answer one question for one person. Pass history (Answer.messages) to continue a conversation.

    on_step is called after each tool call; on_text streams the reply as it's written; on_turn is
    called when Claude finishes a turn by asking for tools (any text so far was a preamble).
    """
    if client is None:
        import anthropic
        client = anthropic.Anthropic()          # reads ANTHROPIC_API_KEY from the environment
    model = model or MODEL
    p = principal or load_principal(user)       # unknown or inactive users stop here
    messages = list(history or []) + [{"role": "user", "content": question}]
    answer = Answer(text="", model=model)

    for _ in range(MAX_STEPS):
        resp = _create(client, on_text, model=model, max_tokens=1500, system=system_prompt(p),
                       tools=tools.SPECS, messages=messages)
        answer.input_tokens += resp.usage.input_tokens
        answer.output_tokens += resp.usage.output_tokens
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            answer.text = "".join(b.text for b in resp.content if b.type == "text").strip()
            break
        if on_turn:
            on_turn()

        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            args = dict(block.input or {})
            try:
                out = run_tool(block.name, args, user, channel)
                content, is_error, status, refusal = json.dumps(out, default=str), False, "ok", None
            except tools.ToolRefused as exc:
                out, content, is_error, status, refusal = None, str(exc), True, "refused", str(exc)
            step = Step(block.name, args, status, summarize(block.name, args, out, refusal),
                        detail=query_detail(out) if block.name == "query_measure" and out else None)
            answer.steps.append(step)
            if on_step:
                on_step(step)
            results.append({"type": "tool_result", "tool_use_id": block.id,
                            "content": content[:MAX_RESULT_CHARS], "is_error": is_error})
        messages.append({"role": "user", "content": results})
    else:
        answer.text = f"I couldn't finish within {MAX_STEPS} tool calls. Try a narrower question."

    answer.messages = messages
    return answer
