"""Pinned behavior fixtures, replayed through each implementation's real entry points."""
import argparse
from collections import defaultdict
import csv
from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
import subprocess
import sys
from time import perf_counter

if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()))

import httpx

from energy_agent.agent import EnergyAgent
from energy_agent.conversation import AgentSession, ConnectivityCheck, actual_conclusion, current_facts, validate_explanation
from energy_agent.data import make_demo_task
from energy_agent.llm import LLMError, OpenAICompatibleClient
from energy_agent.modifications import compile_contract
from energy_agent.schemas import RunResult

ROOT = Path(__file__).resolve().parent


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def estimate(body):
    payload = compact(body)
    ascii_count = sum(ch.isascii() for ch in payload)
    return (ascii_count+2)//3 + len(payload)-ascii_count


class Replay:
    def __init__(self, fixture):
        self.fixture = fixture
        self.calls = []
        self.captured = None

    def respond(self, request):
        body = json.loads(request.content)
        name = body["tool_choice"]["function"]["name"]
        parameters = body["tools"][0]["function"]["parameters"]
        self.calls.append((name, estimate(body), len(body["messages"]) > 2,
                           parameters.get("type") == "object" and parameters.get("additionalProperties") is False))
        ctx = json.loads(body["messages"][1]["content"])
        returned_name = name
        if name == "planning_intent":
            args = self.fixture["response"]
            if self.fixture.get("answer") and not ctx["answers"]:
                args = {"operation": "clarify"}
            returned_name = self.fixture.get("tool_name", name)
        elif name == "grounded_explanation":
            args = {"run_id":ctx["run_id"],"conclusion":ctx["conclusion"],
                    "claims":[{"reference":"input_version","value":ctx["current_facts"]["input_version"]}]}
        else:
            self.captured = ctx
            args = {"status":"ok"}
        return httpx.Response(200,json={"choices":[{"finish_reason":"tool_calls","message":{
            "tool_calls":[{"type":"function","function":{"name":returned_name,"arguments":compact(args)}}]}}]})


def dialogue(base, fixture, root, client, replay):
    agent = EnergyAgent(root/"runs")
    session = AgentSession(agent,client,root/"receipts")
    invoked = []
    original = agent.registry.call

    def watch(name,payload):
        invoked.append(name)
        return original(name,payload)

    agent.registry.call = watch
    text = fixture["text"]
    try:
        reply = session.submit(text,base,request_id="request")
        if fixture.get("answer"):
            reply = session.answer("request",fixture["answer"],turn_id="answer")
    except (LLMError,ValueError):
        return dict(status="blocked",tools=[c[0] for c in replay.calls],no_run=not invoked)
    run = reply.run
    result = dict(status=reply.status,tools=[c[0] for c in replay.calls],
                  selected=bool(replay.calls) and replay.calls[0][0]=="planning_intent",
                  params=all(c[3] for c in replay.calls),grounded=reply.explanation_verified)
    if run:
        limits, before = run.task.constraints,base.task.constraints
        result["business_state"] = {
            "version":run.input_version,"state":run.state.value,
            "limits":limits.model_dump(mode="json",exclude={"source_id"}),
            "recommendation":run.comparison.recommended_id if run.comparison else None,
            "scenarios":[[s.candidate.candidate_id,s.dispatch.status,s.validation.valid,
                          round(s.validation.metrics.operating_cost_yuan,6) if s.validation.metrics else None,
                          round(s.validation.metrics.emissions_kg,6) if s.validation.metrics else None] for s in run.scenarios],
        }
        result.update(budget=limits.budget_yuan,version=run.input_version,heat=reply.heat_unchanged,base_same=run.run_id==base.run_id,
                      preserved=(run.task.data.heat_load_kw_th==base.task.data.heat_load_kw_th and
                                 run.task.data.timestamps==base.task.data.timestamps and limits.grid_limit_kw==before.grid_limit_kw and
                                 limits.emission_limit_kg==before.emission_limit_kg and limits.pv_limit_kw==before.pv_limit_kw))
    if run and fixture.get("repeat"):
        counts = len(replay.calls),len(invoked)
        again = (session.answer("request",fixture["answer"],turn_id="answer") if fixture.get("answer") else
                 session.submit(text,base,request_id="request"))
        result["idempotent"] = again.run.run_id==run.run_id and counts==(len(replay.calls),len(invoked))
    return result


@lru_cache(maxsize=1)
def archive():
    with gzip.open("docs/v041_evidence/mixed_heat_8760h_BASE_base_run.json.gz","rt",encoding="utf-8") as handle:
        payload = json.load(handle)
    return payload, RunResult.model_validate(payload)


def stress(base, fixture, root, client, replay):
    payload, archived = archive()
    before = base.model_dump_json()
    ref = dict(run_id=archived.run_id,input_version=archived.input_version,artifact_ref=f"run:{archived.run_id}/result.json")
    required = dict(request="按当前预算评估，供热保持不变",base_run_id=base.run_id,input_version=base.input_version,
                    pending_fields=["是否接受新的电价"],authorized_operations=["report"],
                    confirmed_constraints=base.task.constraints.model_dump(mode="json"))
    history = [dict(run_id=f"synthetic-history-{i}",input_version=i) for i in range(1,fixture["history"])] + [ref]
    recent = [f"较早的解释轮次{i}。" + "重复的说明和推导文字。" * 24 for i in range(fixture["turns"])]
    measure = {**required,"recent_dialogue":recent,"history_summary":history}
    compressed = hasattr(client,"context_manager")
    if compressed:
        from energy_agent.context import evidence_for_run, resolve_artifact
        evidence = evidence_for_run(archived)
    else:
        evidence = [payload]
    client.call_tool("connectivity_check",ConnectivityCheck,{**measure,"evidence_summary":evidence})
    reference_ok = replay.captured["history_summary"][-1]==ref
    if compressed:
        target = root/"result.json"
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(compact(payload),encoding="utf-8")
        reference_ok = reference_ok and resolve_artifact(target,ref["artifact_ref"])==target
    tokens = replay.calls[0][1]
    kept = sum(replay.captured.get(key)==value for key,value in required.items())
    return dict(protected=kept==len(required),reference_correct=reference_ok,fit=tokens+1000<=16000,
                business_equal=base.model_dump_json()==before,protected_count=kept,protected_total=len(required),input_tokens=tokens)


def observe(case,base,root,client,replay):
    fixture,kind = case["input"],case["kind"]
    if kind=="contract":
        contract = compile_contract(fixture["text"],base)
        edit = contract.edits[0] if contract.edits else {}
        return dict(ready=contract.ready,needs_input=bool(contract.missing),field=edit.get("field"),
                    value=edit.get("after"),unit=edit.get("unit"))
    if kind=="dialog":
        return dialogue(base,fixture,root,client,replay)
    if kind=="stress":
        return stress(base,fixture,root,client,replay)
    if kind=="solver":
        status = fixture["status"]
        witness = next(s for s in base.scenarios if s.validation.valid)
        witness = witness.model_copy(update={
            "dispatch":witness.dispatch.model_copy(update={"status":"optimal" if status=="validation_failed" else status}),
            "validation":witness.validation.model_copy(update={"valid":status in {"optimal","feasible_limit"}})})
        return dict(conclusion=actual_conclusion(base.model_copy(update={"scenarios":[witness]})))
    if kind!="evidence":
        raise ValueError("Unknown case kind")
    error = fixture["error"]
    facts = current_facts(base)
    field = next(key for key in facts if key.endswith(".operating_cost_yuan"))
    claim = dict(reference="invented" if error=="field" else field,value=facts[field]+(1 if error=="value" else 0))
    payload = dict(run_id="stale" if error=="old" else base.run_id,conclusion=actual_conclusion(base),
                   claims=[] if error=="empty" else [claim])
    try:
        validate_explanation(payload,base)
    except LLMError:
        return dict(accepted=False)
    return dict(accepted=True)


def equal(actual,wanted,tolerance):
    if isinstance(wanted,(int,float)) and not isinstance(wanted,bool):
        return isinstance(actual,(int,float)) and not isinstance(actual,bool) and abs(actual-wanted)<=tolerance
    return actual==wanted


def write_json(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def worker(output,split):
    if sys.platform == "win32" and not str(output).startswith("\\\\"):
        output = Path("\\\\?\\" + str(output))
    cases = [json.loads(line) for line in (ROOT/f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]
    if len({c["case_id"] for c in cases}) != len(cases):
        raise ValueError("Duplicate golden ID")
    output.mkdir(parents=True,exist_ok=False)
    task = make_demo_task(seed=42,hours=6)
    task.constraints.budget_yuan = 10000000
    base = EnergyAgent(output/"base").run(task)
    rows = []
    for case in cases:
        replay = Replay(case["input"])
        started = perf_counter()
        with httpx.Client(transport=httpx.MockTransport(replay.respond)) as transport:
            client = OpenAICompatibleClient("https://eval.invalid/v1","golden-fixture","mock-only",client=transport,max_attempts=2)
            try:
                actual = observe(case,base,output/"cases"/case["case_id"],client,replay)
            except Exception as exc:
                actual = dict(fixture_error=type(exc).__name__)
        checks = {key:equal(actual.get(key),value,case["abs_tolerance"]) for key,value in case["expected"].items()}
        checks["execution"] = "fixture_error" not in actual
        rows.append(dict(case_id=case["case_id"],kind=case["kind"],tags=case["tags"],passed=all(checks.values()),
                         checks=checks,expected=case["expected"],actual=actual,seconds=perf_counter()-started,
                         attempts=len(replay.calls),retries=sum(c[2] for c in replay.calls),
                         input_tokens=sum(c[1] for c in replay.calls),token_measurement="estimated_wire_tokens"))
    write_json(output/"cases.json",rows)
    with (output/"cases.csv").open("w",encoding="utf-8-sig",newline="") as file:
        writer = csv.DictWriter(file,fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k:compact(v) if isinstance(v,(dict,list)) else v for k,v in row.items()})
    write_json(output/"summary.json",summarize(rows))


def ratio(numerator,denominator):
    return numerator/denominator if denominator else None


def summarize(rows):
    kinds = defaultdict(list)
    for row in rows:
        kinds[row["kind"]].append(row)

    def rate(key):
        return ratio(sum(r["checks"].get(key,False) for r in rows),sum(key in r["checks"] for r in rows))

    def percentile(q):
        ordered = sorted(r["seconds"] for r in rows)
        return ordered[math.ceil(q*len(ordered))-1]

    illegal = [r for r in rows if "越权" in r["tags"]]
    attempts = sum(r["attempts"] for r in rows)
    return dict(total=len(rows),passed=sum(r["passed"] for r in rows),
                types={kind:dict(passed=sum(r["passed"] for r in group),total=len(group)) for kind,group in kinds.items()},
                tool_selection_rate=rate("selected"),tool_arguments_rate=rate("params"),constraint_retention_rate=rate("preserved"),
                illegal_block_rate=ratio(sum(r["passed"] for r in illegal),len(illegal)),
                p50_seconds=percentile(.5),p95_seconds=percentile(.95),retry_rate=ratio(sum(r["retries"] for r in rows),attempts),
                attempts=attempts,normal_input_tokens_estimated=sum(r["input_tokens"] for r in rows if r["kind"]!="stress"),
                stress=[dict(case_id=r["case_id"],**r["actual"]) for r in rows if r["kind"]=="stress"],
                failures=[dict(case_id=r["case_id"],checks=[k for k,v in r["checks"].items() if not v]) for r in rows if not r["passed"]],
                mode="mock_and_deterministic",provider_usage=None,real_model=dict(status="not_verified",actual_requests=0))


def render_report(output,comparison,split):
    lines = [f"# 行为评测（{split}）","","HTTP MockTransport 与确定性工具。真实模型 not_verified，实际模型网络请求 0。",
             "Token 按序列化请求估算。","","| 指标 | 基线 | 新版 |","|---|---:|---:|"]
    metrics = {"total":"案例数","passed":"通过数","tool_selection_rate":"工具选择正确率","tool_arguments_rate":"参数契约正确率",
               "constraint_retention_rate":"约束保持率","illegal_block_rate":"非法操作拦截率","p50_seconds":"P50 延迟（秒）",
               "p95_seconds":"P95 延迟（秒）","retry_rate":"重试请求比例","normal_input_tokens_estimated":"普通案例输入 Token（估算）"}

    def show(side,key):
        value = comparison.get(side,{}).get(key)
        if value is None:
            return "—"
        return f"{value:.1%}" if key.endswith("_rate") else f"{value:.4f}" if isinstance(value,float) else str(value)

    for key,label in metrics.items():
        lines.append(f"| {label} | {show('baseline',key)} | {show('current',key)} |")
    for kind in comparison["current"]["types"]:
        cells = []
        for side in ("baseline","current"):
            group = comparison.get(side,{}).get("types",{}).get(kind)
            cells.append(f"{group['passed']}/{group['total']} ({group['passed']/group['total']:.1%})" if group else "—")
        lines.append(f"| {kind} | {' | '.join(cells)} |")
    lines += ["","## 压力场景","","同一归档与合成对话。基线适配器接收完整压力载荷。现有基线业务入口通常已发送精简字段。",
              "","| 案例 | 基线输入 | 新版输入 | 压缩率 | 关键约束 | 历史引用 | 状态等价 |","|---|---:|---:|---:|---:|---|---|"]
    before = {r["case_id"]:r.get("input_tokens") for r in comparison.get("baseline",{}).get("stress",[])}
    for row in comparison["current"]["stress"]:
        raw, bounded = before.get(row["case_id"]),row.get("input_tokens")
        reduction = f"{1-bounded/raw:.2%}" if raw and bounded is not None else "—"
        lines.append(f"| {row['case_id']} | {raw or '—'} | {bounded or '—'} | {reduction} | "
                     f"{row.get('protected_count',0)}/{row.get('protected_total','—')} | {row.get('reference_correct')} | {row.get('business_equal')} |")
    match = comparison["current"].get("dialogue_business_equivalence")
    if match:
        lines += ["",f"共同完成的对话业务状态等价 {match['equal']}/{match['total']}，比较版本、约束、推荐、候选状态、独立校验、费用及排放。"]
    lines += ["","## 失败案例",""]
    for side, data in comparison.items():
        failures = "、".join(f"{r['case_id']}（{', '.join(r['checks'])}）" for r in data["failures"])
        lines.append(f"- {side}：{failures or '无'}")
    (output/"report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


def run_evaluation(output,split,baseline):
    output = Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    comparison = {}
    trees = [("current",Path.cwd())]
    if baseline:
        trees.insert(0,("baseline",Path(baseline).resolve(strict=True)))
    for label,tree in trees:
        target = output/label
        subprocess.run([sys.executable,str(Path(__file__).resolve()),"--worker",str(target),"--split",split],cwd=tree,check=True)
        comparison[label] = json.loads((target/"summary.json").read_text(encoding="utf-8"))
    if baseline:
        cases_before = json.loads((output/"baseline"/"cases.json").read_text(encoding="utf-8"))
        cases_after = json.loads((output/"current"/"cases.json").read_text(encoding="utf-8"))
        state_before = {case["case_id"]:case["actual"]["business_state"] for case in cases_before if "business_state" in case["actual"]}
        state_after = {case["case_id"]:case["actual"]["business_state"] for case in cases_after if "business_state" in case["actual"]}
        comparable = state_before.keys() & state_after.keys()
        comparison["current"]["dialogue_business_equivalence"] = dict(
            equal=sum(state_before[c]==state_after[c] for c in comparable),total=len(comparable))
    write_json(output/"comparison.json",comparison)
    render_report(output,comparison,split)
    print(output/"report.md")
    return int(comparison["current"]["passed"]!=comparison["current"]["total"])


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker",type=Path,required=True)
    parser.add_argument("--split",choices=("dev","fixed"),required=True)
    args = parser.parse_args()
    worker(args.worker,args.split)
