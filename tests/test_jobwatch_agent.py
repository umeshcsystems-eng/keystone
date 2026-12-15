"""Step 8.3: the agent loop, tested with fake models and fake tools (no database, no API)."""
from datetime import date
from types import SimpleNamespace as NS

import pytest

from jobwatch import agent, tools

AS_OF = date(2026, 12, 3)
JOB = {"job_number": "J-1", "machine_type": "Robotic Cell", "current_stage": "build_start",
       "promised_ship_date": "2027-02-01", "days_to_promise": 60, "percent_complete": 0.5, "eac_vs_quote": 0.08}
CANNED = {
    "get_schedule": {"job_number": "J-1", "current_slip_days": 14, "buffer_days": 10,
                     "slip_measured_at": "design_release", "similar_past_jobs": {"jobs": 20}},
    "get_parts": {"job_number": "J-1", "days_last_part_is_past_safe_date": 0, "latest_safe_arrival": "2027-01-04"},
    "get_forecast": {"job_number": "J-1", "latest_eac_vs_quote_pct": 8.2, "typical_eac_vs_quote_pct_at_this_progress": -2.1,
                     "material_commitments": {"vs_typical_pct": 15.6, "committed_pct_of_quoted_material": 58.1}},
    "get_hours": {"job_number": "J-1", "phases": []},
    "get_history": {"machine_type": "Robotic Cell", "shipped_jobs": 19},
}


def fake_tools(calls):
    def call(name, args, as_of):
        calls.append((name, args))
        if name == "list_open_jobs":
            return {"jobs": [JOB]}
        if name not in CANNED:
            raise tools.ToolRefused(f"Refused: unknown tool '{name}'")
        return CANNED[name]
    return call


class Scripted:
    """Plays back a fixed list of turns. Each turn is a list of (tool name, input)."""
    name = "scripted"

    def __init__(self, turns):
        self.turns, self.requests = list(turns), []

    def create(self, **request):
        self.requests.append(request)
        n = len(self.requests)
        uses = self.turns[min(n, len(self.turns)) - 1]
        if isinstance(uses, Exception):
            raise uses
        return NS(content=[NS(type="tool_use", id=f"u{n}_{i}", name=t, input=inp) for i, (t, inp) in enumerate(uses)],
                  stop_reason="tool_use", usage=NS(input_tokens=100, output_tokens=20,
                                                   cache_read_input_tokens=0, cache_creation_input_tokens=0))


GOOD = {"late": True, "over_budget": True, "causes": ["engineering", "material"], "confidence": "medium",
        "summary": "Design released 14 days late against a 10-day buffer; material running above typical.",
        "evidence": [{"tool": "get_schedule", "fact": "slip 14 days at design_release vs 10-day buffer"},
                     {"tool": "get_forecast", "fact": "material committed 15.6% above typical (58.1% of quote)"}],
        "next_step": "Ask engineering for a recovery plan."}


def test_the_facts_model_runs_the_whole_loop():
    calls = []
    rv = agent.investigate(JOB, AS_OF, agent.FactsModel(), call_tool=fake_tools(calls))
    assert rv.error is None and rv.verdict and rv.problems == []
    assert rv.turns == 2 and rv.tool_calls == 3
    assert rv.verdict["late"] and rv.verdict["over_budget"]
    assert all(args == {"job_number": "J-1"} for _, args in calls)     # code bound the job, not the model


def test_a_made_up_number_is_sent_back_once_and_fixed():
    bad = {**GOOD, "evidence": [{"tool": "get_forecast", "fact": "forecast is 23.4% over the quote"}]}
    model = Scripted([[("get_schedule", {}), ("get_forecast", {})], [("submit_verdict", bad)], [("submit_verdict", GOOD)]])
    rv = agent.investigate(JOB, AS_OF, model, call_tool=fake_tools([]))
    rejected = rv.trace[1]["calls"][0]
    assert rejected["status"] == "not accepted" and "23.4" in rejected["problems"][0]
    assert rv.verdict == GOOD and rv.problems == [] and rv.turns == 3
    # the model saw the reason, as an error result it can act on
    last_user = model.requests[2]["messages"][-1]["content"][0]
    assert last_user["is_error"] and last_user["content"].startswith("Not accepted:")


def test_a_verdict_next_to_other_tool_calls_is_rejected():
    model = Scripted([[("get_schedule", {}), ("submit_verdict", GOOD)], [("get_forecast", {})], [("submit_verdict", GOOD)]])
    rv = agent.investigate(JOB, AS_OF, model, call_tool=fake_tools([]))
    assert "on its own" in rv.trace[0]["calls"][1]["problems"][0]
    assert rv.verdict == GOOD and rv.turns == 3


def test_unknown_tools_and_refusals_go_back_to_the_model():
    model = Scripted([[("drop_table", {})], [("get_schedule", {}), ("get_forecast", {})], [("submit_verdict", GOOD)]])
    rv = agent.investigate(JOB, AS_OF, model, call_tool=fake_tools([]))
    assert rv.trace[0]["calls"][0]["status"] == "unknown tool"
    assert rv.verdict == GOOD


def test_the_last_turn_forces_submit_and_a_stubborn_model_ends_undecided():
    model = Scripted([[("get_schedule", {})]])                 # never submits
    rv = agent.investigate(JOB, AS_OF, model, call_tool=fake_tools([]), max_turns=3)
    assert [r["tool_choice"] for r in model.requests] == [{"type": "any"}, {"type": "any"},
                                                          {"type": "tool", "name": "submit_verdict"}]
    assert rv.verdict is None and rv.error is None and rv.turns == 3


def test_a_crash_is_contained_to_one_job():
    rv = agent.investigate(JOB, AS_OF, Scripted([RuntimeError("API down")]), call_tool=fake_tools([]))
    assert rv.verdict is None and "API down" in rv.error


def test_validate_checks_causes_and_sources():
    seen = {"get_schedule": '{"current_slip_days": 14, "buffer_days": 10}'}
    v = {**GOOD, "causes": ["material"], "over_budget": False,
         "evidence": [{"tool": "get_schedule", "fact": "slip 14 days vs 10"}]}
    assert any("schedule cause" in p for p in agent.validate(v, seen))
    v = {**GOOD, "late": False, "over_budget": False, "causes": ["parts"]}
    assert any("flagged none" in p for p in agent.validate(v, seen))
    v = {**GOOD, "evidence": [{"tool": "get_parts", "fact": "x"}]}
    assert any("didn't call" in p for p in agent.validate(v, seen))


def test_grounding_allows_rounding_dates_and_ids():
    result = '{"vs_typical_pct": 15.6, "latest_safe_arrival": "2027-01-04", "percent_complete": 0.1687}'
    assert agent.ungrounded("J-26042 is 16% above typical, safe date 2027-01-04, 16.9% complete", result) == []
    assert agent.ungrounded("safe date 2027-02-01", result) == ["2027-02-01"]
    assert agent.ungrounded("commitments 22% above typical", result) == ["22"]
    # field names quoted by the model aren't claims (first real run: "more_than_5_days" was rejected)
    hist = '{"share_shipped_more_than_5_days_late_pct": 16, "avg_days_vs_promise": 1.4}'
    assert agent.ungrounded("share_shipped_more_than_5_days_late_pct 16, avg_days_vs_promise 1.4", hist) == []
    assert agent.ungrounded("16% of past jobs shipped more than 5 days late", hist) == ["5"]


def test_the_opening_says_plainly_when_the_promise_has_passed():
    assert "1 day ago, and it has not shipped" in agent.opening({**JOB, "days_to_promise": -1}, AS_OF)
    assert "60 days away" in agent.opening(JOB, AS_OF)


def test_job_tools_take_no_arguments():
    specs = {s["name"]: s for s in agent.job_tool_specs()}
    assert set(specs) == set(agent.JOB_TOOLS) | {"submit_verdict"}
    assert all(specs[n]["input_schema"]["properties"] == {} for n in agent.JOB_TOOLS)


def test_a_run_writes_verdicts_traces_and_a_digest(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "RESULTS", tmp_path)
    out = agent.run(AS_OF, "facts", call_tool=fake_tools([]))
    j = out["jobs"]["J-1"]
    assert j["at_risk"] and j["decided"] and j["evidence"][0].startswith("get_schedule:")
    assert (tmp_path / "traces" / "facts" / "2026-12-03" / "J-1.json").exists()
    assert "Needs attention" in agent.digest(out)
    assert "submit_verdict" in agent.show_trace(tmp_path / "traces" / "facts" / "2026-12-03" / "J-1.json")


def test_the_real_sdk_builds_a_valid_request(monkeypatch):
    """ClaudeModel through the real anthropic SDK, against a fake server: checks the request and parsing."""
    import json as _json

    import anthropic
    try:                                    # the SDK ships its own copy of httpx in 2.x
        import httpx2 as httpx
    except ImportError:
        import httpx

    sent = []

    def server(request: httpx.Request) -> httpx.Response:
        body = _json.loads(request.content)
        sent.append(body)
        if len(sent) == 1:
            content = [{"type": "text", "text": "Checking the schedule, parts and forecast."}] + [
                {"type": "tool_use", "id": f"toolu_{n}", "name": n, "input": {}}
                for n in ("get_schedule", "get_parts", "get_forecast")]
        else:
            content = [{"type": "tool_use", "id": "toolu_v", "name": "submit_verdict", "input": GOOD}]
        return httpx.Response(200, json={
            "id": f"msg_{len(sent)}", "type": "message", "role": "assistant", "model": body["model"],
            "content": content, "stop_reason": "tool_use", "stop_sequence": None,
            "usage": {"input_tokens": 1200, "output_tokens": 90, "cache_creation_input_tokens": 0,
                      "cache_read_input_tokens": 800 if len(sent) > 1 else 0}})

    client = anthropic.Anthropic(api_key="test-key", http_client=httpx.Client(transport=httpx.MockTransport(server)))
    rv = agent.investigate(JOB, AS_OF, agent.ClaudeModel("claude-haiku-5-5", client=client), call_tool=fake_tools([]))
    assert rv.error is None and rv.verdict == GOOD and rv.tool_calls == 3
    first, second = sent
    assert first["model"] == "claude-haiku-5-5" and first["tool_choice"] == {"type": "any"}
    assert first["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert {t["name"] for t in first["tools"]} == set(agent.JOB_TOOLS) | {"submit_verdict"}
    assert first["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    results = second["messages"][-1]["content"]
    assert [r["type"] for r in results] == ["tool_result"] * 3 and results[-1]["cache_control"]
    assert "cache_control" not in second["messages"][0]["content"][-1]     # only the newest block is marked
    assert rv.tokens == {"input": 2400, "output": 180, "cache_read": 800, "cache_write": 0}


def test_the_screen_goes_into_the_opening_and_overrules_are_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "RESULTS", tmp_path)
    calm = {**GOOD, "late": False, "over_budget": False, "causes": [],
            "summary": "Slip is inside the buffer once the design catch-up is counted."}
    model = Scripted([[("get_schedule", {}), ("get_forecast", {})], [("submit_verdict", calm)]])
    model.name = "claude-test"
    monkeypatch.setattr(agent, "make_model", lambda name: model)
    out = agent.run(AS_OF, "claude-test", call_tool=fake_tools([]))
    assert "The screening rules say: LATE, OVER BUDGET" in model.requests[0]["messages"][0]["content"][0]["text"]
    j = out["jobs"]["J-1"]
    assert j["screen"]["late"] and j["overturned"] == ["late", "over_budget"]
    assert "overruled the screening rules (1)" in agent.digest(out)


def test_nightly_logs_every_run_and_fails_loudly(tmp_path, monkeypatch):
    from jobwatch import ops
    monkeypatch.setattr(agent, "RESULTS", tmp_path)
    monkeypatch.setattr(ops, "LOG", tmp_path / "runlog.jsonl")
    out = agent.run(AS_OF, "facts", call_tool=fake_tools([]))
    row = ops.log_run(out, 0)
    assert row["jobs"] == 1 and row["undecided"] == 0 and "facts" in ops.show_log()
