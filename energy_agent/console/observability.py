"""Read-only views over the local trace schema and eval comparison."""
import hashlib
import json
import os
from pathlib import Path

import streamlit as st

from ..tracing import call_tree, read_trace, stage_summary


def render():
    st.title("运行观测")
    configured = os.getenv("ENERGY_AGENT_TRACE_DIR")
    base = Path(os.getenv("ENERGY_AGENT_OUTPUT_DIR", "outputs"))
    roots = [Path(configured)] if configured else [base/"traces", Path("outputs/ui_annual/traces")]
    session_id = st.session_state.get("assistant_session_id")
    if session_id and not configured:
        from ..storage import local_directory
        digest = hashlib.sha256(session_id.encode()).hexdigest()
        roots.append(local_directory(base/"ui_conversations"/digest/"receipts",suffix_budget=145)/"traces")
    try:
        files = {path for root in roots for path in root.glob("*.jsonl")}
        paths = sorted(files,key=lambda p:p.stat().st_mtime,reverse=True)[:50]
    except OSError:
        paths = []
    if paths:
        selected = st.selectbox("调用链",paths,format_func=lambda p:p.stem)
        try:
            rows = read_trace(selected)
            st.dataframe([{"阶段":kind,"记录数":stage["spans"],"累计毫秒":round(stage["cumulative_ms"],2),
                           "异常类别":", ".join(f"{k} ×{v}" for k,v in stage["failures"].items())}
                          for kind,stage in stage_summary(rows).items()],hide_index=True)
            st.caption("父子阶段的时间范围会重叠。调用链按父子关系展开。")
            st.dataframe([{"操作":"  "*r["depth"]+r["name"],"状态":r["status"],"毫秒":round(r["elapsed_ms"],2),
                           "运行":r["run_id"],"版本":r["input_version"],"异常":r["error_type"],"证据":r["artifact_ref"]}
                          for r in call_tree(rows)],hide_index=True)
        except (OSError,ValueError) as exc:
            st.warning(f"读取调用链失败（{type(exc).__name__}）。")
    else:
        st.caption("此目录暂无 Trace。")
    st.subheader("离线评测对照")
    report = Path(os.getenv("ENERGY_AGENT_EVAL_REPORT") or "outputs/eval/comparison.json")
    try:
        comparison = json.loads(report.read_text(encoding="utf-8"))
        st.dataframe([{"版本":key,"通过":item["passed"],"案例":item["total"],"P50秒":item["p50_seconds"],
                       "P95秒":item["p95_seconds"],"违规拦截率":item["illegal_block_rate"],
                       "真实模型":item["real_model"]["status"]} for key,item in comparison.items()],hide_index=True)
    except (OSError,ValueError,KeyError,TypeError):
        st.caption("暂无可读取的评测对照。")
