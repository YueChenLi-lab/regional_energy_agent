"""Local, versioned request traces. Payloads and free-form exception text stay out."""
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from time import perf_counter
from uuid import uuid4


_ACTIVE = ContextVar("energy_agent_span", default=None)
_TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")


def safe_label(value):
    value = str(value)
    if re.fullmatch(r"[\w./:-]{1,100}", value) and not re.search(
        r"sk[-_]|bearer|password|secret|api[-_]?key", value, flags=re.IGNORECASE
    ):
        return value
    return "[redacted]"


def time_utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    kind: str
    name: str
    started_at: str = field(default_factory=time_utc)
    ended_at: str | None = None
    elapsed_ms: float | None = None
    status: str = "ok"
    error_type: str | None = None
    run_id: str | None = None
    input_version: int | None = None
    artifact_ref: str | None = None
    model: str | None = None
    provider: str | None = None
    attempt: int | None = None
    retry: bool = False
    usage: dict = field(default_factory=dict)
    context: dict = field(default_factory=dict)
    schema_version: int = 1

    def fail(self, error_type, status="error"):
        self.status = status
        self.error_type = error_type

    def provider_usage(self, usage):
        self.usage = {k:usage[k] for k in _TOKEN_KEYS if type(usage.get(k)) is int and usage[k]>=0}


def trace_root(directory):
    return Path(os.getenv("ENERGY_AGENT_TRACE_DIR") or Path(directory)/"traces")


@contextmanager
def span(kind, name, *, root=None, run_id=None, input_version=None, artifact_ref=None):
    parent = _ACTIVE.get()
    if parent is None and root is None:
        yield Span("", "", None, kind, name)
        return
    ancestor, root = parent if parent else (None, Path(root))
    item = Span(ancestor.trace_id if ancestor else uuid4().hex, uuid4().hex,
                ancestor.span_id if ancestor else None, kind, name,
                run_id=run_id or (ancestor.run_id if ancestor else None),
                input_version=input_version if input_version is not None else (ancestor.input_version if ancestor else None),
                artifact_ref=artifact_ref)
    token = _ACTIVE.set((item,root))
    started = perf_counter()
    try:
        yield item
    except BaseException as exc:
        if item.error_type is None:
            item.fail(getattr(exc,"category",None) or type(exc).__name__)
        raise
    finally:
        _ACTIVE.reset(token)
        item.ended_at = time_utc()
        item.elapsed_ms = (perf_counter()-started)*1000
        try:
            root.mkdir(parents=True,exist_ok=True)
            with (root/f"{item.trace_id}.jsonl").open("a",encoding="utf-8") as handle:
                handle.write(json.dumps(asdict(item),ensure_ascii=False,separators=(",",":"))+"\n")
        except OSError:
            # Observability must never turn an already saved solution into a failed request.
            import warnings
            warnings.warn("无法写入本地 Trace", RuntimeWarning, stacklevel=2)


def read_trace(path):
    rows = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                if not line.endswith("\n"):
                    break  # writer may still be appending the last line
                raise ValueError("Trace 中间记录损坏") from None
            if row.get("schema_version")==1:
                rows.append(row)
    return rows


def stage_summary(rows):
    buckets = {}
    for row in rows:
        stage = buckets.setdefault(row["kind"],{"spans":0,"cumulative_ms":0.0,"failures":Counter()})
        stage["spans"] += 1
        stage["cumulative_ms"] += row["elapsed_ms"]
        if row.get("error_type"):
            stage["failures"][row["error_type"]] += 1
    return buckets


def call_tree(rows):
    indexed = {}
    for row in rows:
        indexed.setdefault(row["parent_span_id"],[]).append(row)

    def visit(parent_id,depth):
        for row in sorted(indexed.get(parent_id,[]),key=lambda entry:entry["started_at"]):
            yield {"depth":depth,**row}
            yield from visit(row["span_id"],depth+1)

    return list(visit(None,0))
