"""Step 6.3: the assistant's tool loop, tested with a scripted fake Claude (no API key, no database)."""
from types import SimpleNamespace as NS

from assistant import agent
from semantic import tools
from semantic.access import Principal

HANA = Principal("hana", "Hana (finance)", "finance", frozenset({"billing", "job_financials", "labor"}), False)


def text(t):
    return NS(type="text", text=t)


def tool_use(id_, name, args):
    return NS(type="tool_use", id=id_, name=name, input=args)


class FakeClaude:
    """Replays scripted responses and records what it was sent."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})   # snapshot: the list keeps growing
        content, stop = self.responses.pop(0)
        return NS(content=content, stop_reason=stop, usage=NS(input_tokens=100, output_tokens=20))


def fake_tools(name, args, user, channel):
    assert channel == "assistant" and user == "hana"
    if name == "query_measure" and args["measures"] == ["po_spend"]:
        raise tools.ToolRefused("Refused: hana (finance) may not query 'po_spend'")
    return {"row_count": 3, "rows": [[2024, 1.0], [2025, 2.0], [2026, 3.0]], "columns": ["year", "billed_amount"]}


def test_answers_after_running_the_tool_claude_chose():
    claude = FakeClaude(
        ([tool_use("t1", "query_measure", {"measures": ["billed_amount"], "by": ["year"]})], "tool_use"),
        ([text("We billed $3 in 2026.\n\nMeasure: Billed amount (billed_amount)")], "end_turn"),
    )
    a = agent.ask("What did we bill by year?", "hana", client=claude, principal=HANA, run_tool=fake_tools)
    assert a.text.startswith("We billed")
    assert [s.tool for s in a.steps] == ["query_measure"] and a.steps[0].status == "ok"
    assert "→ 3 rows" in a.steps[0].summary
    sent_back = claude.calls[1]["messages"][-1]["content"][0]
    assert sent_back["type"] == "tool_result" and sent_back["tool_use_id"] == "t1" and not sent_back["is_error"]
    assert a.input_tokens == 200 and a.output_tokens == 40


def test_refusals_go_back_to_claude_as_errors():
    claude = FakeClaude(
        ([tool_use("t1", "query_measure", {"measures": ["po_spend"]})], "tool_use"),
        ([text("Your finance role can't see purchasing data.")], "end_turn"),
    )
    a = agent.ask("What's our PO spend?", "hana", client=claude, principal=HANA, run_tool=fake_tools)
    assert a.steps[0].status == "refused"
    result = claude.calls[1]["messages"][-1]["content"][0]
    assert result["is_error"] and "Refused" in result["content"]


def test_system_prompt_carries_the_role_and_the_rules():
    claude = FakeClaude(([text("Hi")], "end_turn"))
    agent.ask("hello", "hana", client=claude, principal=HANA, run_tool=fake_tools)
    system = claude.calls[0]["system"]
    assert "finance" in system and "billing" in system and "NOT see people-level detail" in system
    assert {t["name"] for t in claude.calls[0]["tools"]} == tools.NAMES


def test_gives_up_after_too_many_tool_calls():
    loop = [([tool_use(f"t{i}", "list_measures", {})], "tool_use") for i in range(agent.MAX_STEPS)]
    a = agent.ask("loop forever", "hana", client=FakeClaude(*loop), principal=HANA, run_tool=fake_tools)
    assert "couldn't finish" in a.text and len(a.steps) == agent.MAX_STEPS


def test_history_continues_the_conversation():
    first = agent.ask("hi", "hana", client=FakeClaude(([text("Hello")], "end_turn")),
                      principal=HANA, run_tool=fake_tools)
    claude = FakeClaude(([text("Again")], "end_turn"))
    agent.ask("and now?", "hana", history=first.messages, client=claude, principal=HANA, run_tool=fake_tools)
    assert len(claude.calls[0]["messages"]) == 3


class StreamingClaude(FakeClaude):
    """Same script, but through the streaming API the web chat uses."""

    def stream(self, **kwargs):
        resp = self.create(**kwargs)
        pieces = [b.text for b in resp.content if b.type == "text"]
        return NS(__enter__=lambda: NS(text_stream=pieces, get_final_message=lambda: resp),
                  __exit__=lambda *a: False)


class _Ctx:
    def __init__(self, inner):
        self.inner = inner

    def __enter__(self):
        return self.inner.__enter__()

    def __exit__(self, *a):
        return False


def test_streaming_reports_text_turns_and_tool_details():
    claude = StreamingClaude(
        ([text("Let me check."), tool_use("t1", "query_measure", {"measures": ["billed_amount"], "by": ["year"]})],
         "tool_use"),
        ([text("We billed $3 in 2026.")], "end_turn"),
    )
    claude.stream = lambda **kw: _Ctx(StreamingClaude.stream(claude, **kw))
    seen, turns = [], []
    a = agent.ask("bill?", "hana", client=claude, principal=HANA, run_tool=fake_tools,
                  on_text=seen.append, on_turn=lambda: turns.append(1))
    assert seen == ["Let me check.", "We billed $3 in 2026."] and turns == [1]
    assert a.text == "We billed $3 in 2026."
    assert a.steps[0].detail["rows"] == [[2024, 1.0], [2025, 2.0], [2026, 3.0]]
