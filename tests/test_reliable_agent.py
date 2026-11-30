import json
from pathlib import Path

import httpx
import pytest

from energy_agent.agent import EnergyAgent, Tool
from energy_agent.context import ContextManager, resolve_artifact, run_reference
from energy_agent.conversation import AgentSession, ConnectivityCheck
from energy_agent.data import make_demo_task
from energy_agent.llm import LLMError, OpenAICompatibleClient
from energy_agent.schemas import DispatchResult
from energy_agent.tracing import call_tree, read_trace


def tool_response(name, arguments, usage=None):
    return httpx.Response(200,json={"usage":usage or {},"choices":[{"finish_reason":"tool_calls","message":{
        "tool_calls":[{"type":"function","function":{"name":name,"arguments":json.dumps(arguments)}}]}}]})


@pytest.fixture
def base(tmp_path):
    return EnergyAgent(tmp_path/"base").run(make_demo_task(hours=6))


def test_context_keeps_required_and_reserves_before_http():
    seen = []

    def respond(request):
        seen.append(json.loads(json.loads(request.content)["messages"][1]["content"]))
        return tool_response("connectivity_check",{"status":"ok"})

    required = {"confirmed_run_id":"known","input_version":2,"approved":{"budget":123},
                "pending_fields":["购电上限"],"request":"继续当前请求"}
    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        model = OpenAICompatibleClient("https://offline.invalid","mock","mock",client=transport,
                                       context_manager=ContextManager(window_tokens=2200),parse_max_tokens=100)
        context = {**required,"recent_dialogue":["旧对话"*900]*25,
                   "history_summary":[{"run_id":"known","input_version":2,"artifact_ref":"run:known/result.json"}]}
        model.call_tool("connectivity_check",ConnectivityCheck,context)
        assert {key:seen[0][key] for key in required} == required
        assert "recent_dialogue" not in seen[0]
        assert seen[0]["history_summary"][0]["run_id"] == "known"
        assert model.budget.records[0]["context"]["output_reserve"] == 100
        with pytest.raises(LLMError,match="超出上下文预算"):
            model.call_tool("connectivity_check",ConnectivityCheck,{**required,"request":"必须保留"*3000})
        assert len(seen) == model.budget.count == 1


def test_versioned_history_resolves_local_snapshots_and_tool_references(tmp_path,base):
    def respond(request):
        return tool_response("planning_intent",{"operation":"clarify"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        model = OpenAICompatibleClient("https://offline.invalid","mock","mock",client=transport)
        session = AgentSession(EnergyAgent(tmp_path/"edit"),model,tmp_path/"session")
        assert session.submit("预算调低一点",base,request_id="one").status=="clarification"
        newer = EnergyAgent(tmp_path/"other").run(base.task.model_copy(update={"version":2}))
        pending = session.rebase("one",newer).pending
        assert pending.archived_runs[0]["artifact_ref"]==run_reference(base)["artifact_ref"]
        assert session.read_history("one",run_reference(base)["artifact_ref"]).input_version==1
        assert session.read_history("one",run_reference(newer)["artifact_ref"]).input_version==2
        with pytest.raises(ValueError):
            session.read_history("one","run:other/result.json")
    reference = f"run:{base.run_id}/tools/{Path(base.tool_calls[0].result_file).name}"
    assert resolve_artifact(base.files["json"],reference).read_bytes()
    with pytest.raises(ValueError):
        resolve_artifact(base.files["json"],f"run:{base.run_id}/tools/../result.json")


@pytest.mark.parametrize(("failure","reason"), [("timeout","model_timeout"),("http","model_unavailable"),
                                                 ("schema","schema_invalid")])
def test_model_faults_have_linked_redacted_spans(tmp_path,base,failure,reason):
    calls = 0

    def respond(request):
        nonlocal calls
        calls += 1
        if failure=="timeout":
            raise httpx.ReadTimeout("sensitive-token-string",request=request)
        if failure=="http":
            return httpx.Response(503,text="sensitive-token-string")
        return tool_response("planning_intent",{"operation":"shell","secret":"sensitive-token-string"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        model = OpenAICompatibleClient("https://offline.invalid","mock","sensitive-token-string",
                                       client=transport,max_attempts=2)
        agent = EnergyAgent(tmp_path/"never")
        session = AgentSession(agent,model,tmp_path/"session")
        with pytest.raises(LLMError):
            session.submit("敏感的原始请求",base,request_id="private-id")
    trace = next((session.directory/"traces").glob("*.jsonl"))
    assert "sensitive-token-string" not in trace.read_text(encoding="utf-8")
    assert "敏感的原始请求" not in trace.read_text(encoding="utf-8")
    assert "private-id" not in trace.read_text(encoding="utf-8")
    tree = call_tree(read_trace(trace))
    assert tree[0]["kind"]=="request" and all(row["trace_id"]==tree[0]["trace_id"] for row in tree)
    assert any(row["error_type"]==reason for row in tree)
    assert sum(row["name"]=="http_completion" for row in tree)==calls
    assert not agent.output_dir.exists()


def test_explanation_timeout_uses_saved_deterministic_result(tmp_path,base):
    def respond(request):
        name = json.loads(request.content)["tool_choice"]["function"]["name"]
        if name=="grounded_explanation":
            raise httpx.ReadTimeout("private",request=request)
        return tool_response(name,{"operation":"modify","patch":{"budget_multiplier":.8,"preserve_heat":True}},
                             {"prompt_tokens":123,"completion_tokens":18,"total_tokens":141,"secret":99})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        model = OpenAICompatibleClient("https://offline.invalid","mock","mock",client=transport)
        session = AgentSession(EnergyAgent(tmp_path/"runs"),model,tmp_path/"session")
        reply = session.submit("预算减少20%，供热不变",base,request_id="one")
        assert reply.run and reply.heat_unchanged and not reply.explanation_verified
        assert "已降级为确定性报告" in reply.text
        assert session.submit("预算减少20%，供热不变",base,request_id="one").run.run_id==reply.run.run_id
    all_rows = [row for file in (session.directory/"traces").glob("*.jsonl") for row in read_trace(file)]
    solve = next(r for r in all_rows if r["kind"]=="solver")
    chain = [r for r in all_rows if r["trace_id"]==solve["trace_id"]]
    assert {"llm","tool","solver","validation","report"} <= {r["kind"] for r in chain}
    assert any(r["usage"]=={"prompt_tokens":123,"completion_tokens":18,"total_tokens":141} for r in chain)
    assert any(r["status"]=="degraded" for r in chain)


@pytest.mark.parametrize(("failure","expected"),[("no_solution_limit","solver_limit"),
                                                   ("infeasible",None),("validation","independent_validation_failed")])
def test_solver_and_validation_fault_classification(tmp_path,failure,expected):
    agent = EnergyAgent(tmp_path/"runs")
    if failure=="validation":
        original = agent.registry._tools["validate_solution"]

        def invalid(request):
            return original.function(request).model_copy(update={"valid":False})

        agent.registry._tools["validate_solution"] = Tool(original.input_schema,original.output_schema,invalid)
    else:
        original = agent.registry._tools["solve_dispatch"]

        def injected(request):
            return DispatchResult(candidate_id=request.candidate.candidate_id,status=failure,message="test fixture")

        agent.registry._tools["solve_dispatch"] = Tool(original.input_schema,original.output_schema,injected)
    run = agent.run(make_demo_task(hours=6))
    assert not run.comparison.recommended_id
    rows = read_trace(next((agent.output_dir/"traces").glob("*.jsonl")))
    if failure!="validation":
        assert any(row["kind"]=="solver" and row["status"]==failure for row in rows)
    if expected:
        assert any(row["error_type"]==expected for row in rows)
    else:
        assert all(not row["error_type"] for row in rows)


def test_observation_page_is_passive(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest

    run = EnergyAgent(tmp_path).run(make_demo_task(hours=6))
    monkeypatch.setenv("ENERGY_AGENT_TRACE_DIR",str(tmp_path/"traces"))

    def forbidden(*args,**kwargs):
        raise AssertionError("read-only refresh invoked a tool")

    monkeypatch.setattr(EnergyAgent,"run",forbidden)
    monkeypatch.setattr(httpx.Client,"post",forbidden)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"),default_timeout=30).run()
    app.toggle(key="console_observability").set_value(True).run()
    assert not app.exception and len(app.dataframe)>=2
    assert run.run_id in app.dataframe[1].value["运行"].tolist()
    app.run()
    assert not app.exception


def test_pool_deadline_and_cancel_mark_unlaunched_jobs(tmp_path):
    from time import perf_counter
    from energy_agent.scenario_pool import map_bounded

    cancel = tmp_path/"cancel"
    outcome = map_bounded(abs,[-1,-2],workers=2,deadline=perf_counter()-1,cancel_file=cancel)
    assert outcome.stop_reason=="batch_timeout" and not outcome.submitted
    cancel.touch()
    outcome = map_bounded(abs,[-1,-2],workers=2,deadline=perf_counter()+5,cancel_file=cancel)
    assert outcome.stop_reason=="cancelled" and not outcome.submitted



def test_pool_isolated_results_match_serial_and_replay(tmp_path, base):
    import os

    from energy_agent.counterfactual import digest
    from energy_agent.regret import RegretRequest, available_candidates, default_scenarios, evaluate_minimax_regret

    fields = dict(baseline=base, base_run_id=base.run_id, input_version=base.input_version,
                  input_sha256=digest(base.task), candidates=available_candidates(base)[:1],
                  scenarios=default_scenarios()[:2], cost_basis="period_energy", output_dir=str(tmp_path/"matrix"))
    serial = evaluate_minimax_regret(RegretRequest(request_id="serial", **fields))
    request = RegretRequest(request_id="pool", workers=min(2, os.cpu_count() or 1), solver_threads=1, **fields)
    parallel = evaluate_minimax_regret(request)
    assert parallel.solver_calls == serial.solver_calls == 2
    assert [(c.candidate_id,c.scenario_id,c.feasibility) for c in parallel.cells] == [
        (c.candidate_id,c.scenario_id,c.feasibility) for c in serial.cells]
    assert [c.cost_yuan for c in parallel.cells] == pytest.approx([c.cost_yuan for c in serial.cells])
    assert all(c.validation.valid for c in parallel.cells)
    assert evaluate_minimax_regret(request) == parallel


@pytest.mark.parametrize(("operation", "text"), [
    ("sensitivity", "请解释上次运行敏感性分析的结果"),
    ("evaluate", "只解释重新评估的结果"),
])
def test_readonly_requests_cannot_authorize_recompute(tmp_path, base, operation, text):
    def respond(request):
        return tool_response("planning_intent", {"operation": operation})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        model = OpenAICompatibleClient("https://offline.invalid", "mock", "mock", client=transport)
        agent = EnergyAgent(tmp_path/"never")
        session = AgentSession(agent, model, tmp_path/"session")
        with pytest.raises(LLMError, match="未授权"):
            session.submit(text, base, request_id="read-only")
    assert not agent.output_dir.exists()
