"""Bound model requests while preserving the inputs that authorize a decision."""
from collections.abc import Callable
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re


def wire_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def estimate_tokens(payload: str) -> int:
    """Offline wire-size heuristic, including fixed instructions and schema."""
    ascii_only = sum(ch.isascii() for ch in payload)
    return (ascii_only + 2) // 3 + len(payload) - ascii_only


class ContextBudgetExceeded(ValueError):
    pass


@dataclass(frozen=True)
class ContextManager:
    window_tokens: int = 16000
    recent_limit: int = 6
    history_limit: int = 8
    counter: Callable[[str], int] = estimate_tokens
    measurement: str = "estimated_wire_tokens"

    def __post_init__(self):
        if self.window_tokens < 1 or min(self.recent_limit, self.history_limit) < 0:
            raise ValueError("上下文窗口须为正整数，保留条数须为非负整数")

    @classmethod
    def from_environment(cls, environ=None):
        env = os.environ if environ is None else environ
        return cls(
            window_tokens=int(env.get("ENERGY_AGENT_CONTEXT_TOKENS", "16000")),
            recent_limit=int(env.get("ENERGY_AGENT_CONTEXT_RECENT", "6")),
            history_limit=int(env.get("ENERGY_AGENT_CONTEXT_HISTORY", "8")),
        )

    def prepare(self, body, *, optional=None):
        messages = [dict(message) for message in body["messages"]]
        request = {**body, "messages": messages}
        reserve = body["max_tokens"]
        required = json.loads(messages[1]["content"]) if optional else None
        if required is not None and set(required).intersection(optional):
            raise ValueError("可压缩内容不得覆盖已确认事实")
        optional = optional or {}
        recent = list(dict.fromkeys(optional.get("recent_dialogue", [])))
        history = optional.get("history_summary", [])
        groups = {
            "recent_dialogue": recent[-self.recent_limit:] if self.recent_limit else [],
            "history_summary": history[-self.history_limit:] if self.history_limit else [],
            "evidence_summary": list(optional.get("evidence_summary", [])),
        }

        def count():
            if required is not None:
                messages[1]["content"] = wire_json(
                    {**required, **{key: items for key, items in groups.items() if items}}
                )
            return self.counter(wire_json(request))

        used = count()
        for items in groups.values():
            while items and used + reserve > self.window_tokens:
                items.pop(0)
                used = count()
        if used + reserve > self.window_tokens:
            raise ContextBudgetExceeded("必要事实、当前请求和工具协议超出上下文预算，请缩短当前请求或扩大窗口。")
        return request, {"input_tokens": used, "measurement": self.measurement,
                         "output_reserve": reserve, "window_tokens": self.window_tokens}


def run_reference(run):
    return {"run_id": run.run_id, "input_version": run.input_version,
            "artifact_ref": f"run:{run.run_id}/result.json"}


def evidence_for_run(run, limit=8):
    """Summarize verified scalars without serializing dispatch points or report prose."""
    sources = list(dict.fromkeys(run.task.data.source_ids.values())) if run.task.data else []
    summaries = []
    for scenario in run.scenarios[:limit]:
        dispatch, validation = scenario.dispatch, scenario.validation
        metrics = validation.metrics if validation.valid else None
        quantities = {
            "operating_cost": {"value": metrics.operating_cost_yuan, "unit": "元"},
            "emissions": {"value": metrics.emissions_kg, "unit": f"kg{run.task.emission_species}"},
            "grid_energy": {"value": metrics.grid_kwh, "unit": "kWh"},
        } if metrics else {}
        if metrics and scenario.economics:
            quantities["npv"] = {"value": scenario.economics.npv_cost_yuan, "unit": "元"}
        summaries.append({
            **run_reference(run), "candidate_id": scenario.candidate.candidate_id,
            "solver_status": dispatch.status, "independent_validation": validation.valid,
            "intervals": len(dispatch.points), "mip_gap": dispatch.mip_gap,
            "source_ids": sources[:12], "source_count": len(sources), "metrics": quantities,
        })
    return summaries


def tool_reference(run, call):
    return f"run:{run.run_id}/tools/{Path(call.result_file).name}"


def resolve_artifact(run_file, reference):
    """Resolve references against a caller-selected local run."""
    from .schemas import RunResult

    path = Path(run_file).resolve(strict=True)
    if not isinstance(reference, str) or not re.fullmatch(r"run:[\w-]+/(?:result\.json|tools/[\w.-]+\.json)", reference):
        raise ValueError("无效运行证据引用")
    run = RunResult.model_validate_json(path.read_bytes())
    if reference == run_reference(run)["artifact_ref"]:
        return path
    for call in run.tool_calls:
        if call.run_id == run.run_id and tool_reference(run, call) == reference:
            artifact = (path.parent / "tools" / Path(call.result_file).name).resolve(strict=True)
            if not artifact.is_relative_to(path.parent):
                raise ValueError("证据文件不在已选运行目录")
            return artifact
    raise ValueError("证据引用与已选运行不匹配")
