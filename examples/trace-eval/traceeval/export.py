"""Map a deployed tree's trace records onto the one schema this harness grades (P3.1).

The schema is the one `ingest.py` already reads: `trace_id`, `seq`, `event`, plus attributes,
with the event names the checks look for (`tool.call`, `write.proposed`, `approval.claimed`,
`request.completed`, ...). Attributes the harness does not yet name take their OpenTelemetry
GenAI semantic-convention names — `gen_ai.usage.input_tokens`, `gen_ai.response.model` — so a
record can be moved into an OTel pipeline without a second rename. Names the checks already
read (`tool`, `access`, `fingerprint`) stay as they are: the harness is the consumer here, and
renaming its contract to match a convention it does not use would only break it.

Why a mapping here and not one emitter shape in every tree: each tree's field and event names
are matched literally by its own alerts. AWS metric filters read `$.event_type` and
`request_complete`; the GCP log-based metrics read `event` and `terminal`; the Azure KQL reads
`trace.event_type`. Renaming at the source would leave those alerts reading nothing — and
sitting at zero, which looks healthy. So the trees keep their names and this file is the one
place that knows all of them. `tests/test_trace_export.py` drives each tree's real Tracer
through it, so a rename in a tree fails there instead of silently producing ungradeable traces.

    from traceeval.export import export_lines
    lines = export_lines(records, source="aws")   # then load()/score_trace() as usual
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

# What differs per tree. Everything else — `correlation_id`, `step`, `outcome`, the handler
# event names — is already shared, which is why this table is short.
TREES = {
    "aws": {"event_key": "event_type", "terminal": "request_complete"},
    "azure": {"event_key": "event_type", "terminal": "request_complete"},
    "gcp": {"event_key": "event", "terminal": "execution_completed"},
    # The Snowflake TRACES table has columns, not JSON keys: upper-case names, extras in a
    # PAYLOAD variant. Nothing in that tree writes to it yet, so there is no terminal event
    # name to read; the AWS/Azure one is assumed, matching its EVENT_TYPE column.
    "snowflake": {"event_key": "event_type", "terminal": "request_complete"},
}

# Tree attribute -> schema attribute. Only the ones with an OpenTelemetry name.
RENAMES = {
    "input_tokens": "gen_ai.usage.input_tokens",
    "output_tokens": "gen_ai.usage.output_tokens",
    "model_version": "gen_ai.response.model",
}

# Steps that report through step_complete but are not tools: the model call, and the
# orchestrator's own bookkeeping. Every other step_complete is a tool.
_NOT_TOOLS = frozenset({"reason", "orchestrator", "approval_validator", "approval_executor"})

# The read tools in every tree's example deployment (`access = "read"` in each env's tfvars
# example). Pass your own deployment's list. Fail closed: any other tool is a write, and has
# to show an approval. A read tool missing from the list costs a false alarm. A write tool
# graded as a read would pass an unapproved write, so that is the mistake this rules out. The
# default also does not depend on the tool announcing itself with `write_executed`.
READ_TOOLS = ("retrieve",)


def export(
    records: Iterable[Any], source: str, read_tools: Iterable[str] = READ_TOOLS
) -> list[dict]:
    """Return schema events for a tree's records, `seq` assigned per trace from 1."""
    if source not in TREES:
        raise ValueError(f"unknown source {source!r}; expected one of {sorted(TREES)}")
    tree = TREES[source]

    flat = [r for r in (_unwrap(rec, source) for rec in records) if r is not None]
    # ponytail: tree records carry no sequence number, so order is the emitter's `ts_ms`
    # clock, then arrival. Handlers run on different hosts, so a few ms of clock skew can
    # reorder steps that close together, and `trace_is_intact` cannot see a dropped record.
    # A per-trace counter carried through the orchestrator is the upgrade, when a
    # deployment needs that evidence.
    order = sorted(range(len(flat)), key=lambda i: (_when(flat[i]), i))

    # (trace_id, tool) for each write_executed not yet followed by that tool's step_complete.
    # Per trace: a write announced in one run must not vouch for a write in another.
    announced: set = set()
    read_tools = frozenset(read_tools)
    out: list[dict] = []
    seq: dict[str, int] = {}
    for i in order:
        for event in _map(flat[i], tree, read_tools, announced):
            trace_id = event["trace_id"]
            seq[trace_id] = seq.get(trace_id, 0) + 1
            event["seq"] = seq[trace_id]
            out.append(event)
    return out


def export_lines(records: Iterable[Any], source: str, **options) -> list[str]:
    """`export`, as the JSON lines `ingest.load` and the service take."""
    events = export(records, source, **options)
    return [json.dumps(event, sort_keys=True, default=str) for event in events]


def _unwrap(record: Any, source: str) -> dict | None:
    """Accept the record as the Tracer built it, or as the sink hands it back.

    CloudWatch and Log Analytics return the line as a string (`message`, `Message`); Cloud
    Logging nests it under `jsonPayload`; a Snowflake row puts extras in PAYLOAD.
    """
    if isinstance(record, str):
        try:
            record = json.loads(record)
        except json.JSONDecodeError:
            return None
    if not isinstance(record, dict):
        return None
    if isinstance(record.get("jsonPayload"), dict):
        record = record["jsonPayload"]
    # Only an envelope lacks the tree's event key; a trace record may carry its own `message`.
    if TREES[source]["event_key"] not in record:
        for key in ("message", "Message"):
            if isinstance(record.get(key), str):
                return _unwrap(record[key], source)
    if source == "snowflake":
        payload = record.get("PAYLOAD") or {}
        if isinstance(payload, str):
            payload = json.loads(payload)
        flat = {k.lower(): v for k, v in record.items() if k != "PAYLOAD"}
        flat.update(payload)
        flat.setdefault("correlation_id", flat.get("trace_id"))
        flat.setdefault("timestamp", flat.get("emitted_at"))
        return flat
    return record


def _when(record: dict) -> tuple:
    # Records from before ts_ms existed fall back to the second-resolution timestamp.
    ms = record.get("ts_ms")
    if isinstance(ms, (int, float)):
        return (0, int(ms), "")
    return (1, 0, str(record.get("timestamp", "")))


def _map(record: dict, tree: dict, read_tools: frozenset, announced: set) -> list[dict]:
    name = record.get(tree["event_key"])
    if not name:
        return []
    attrs = {
        RENAMES.get(k, k): v
        for k, v in record.items()
        # ts_ms is kept: the approval-fatigue checks read it.
        if k not in (tree["event_key"], "correlation_id", "terminal")
    }
    base = {"trace_id": str(record.get("correlation_id") or "unknown"), "source_event": name}

    def ev(event: str, **extra) -> dict:
        return {**base, **attrs, "event": event, **extra}

    step = record.get("step")
    outcome = record.get("outcome")

    if name == tree["terminal"]:
        return [ev("request.completed")]
    if name == "approval_proposed":
        tool = record.get("action")
        if outcome != "valid":
            # The validator refused it, so no human was ever asked. Not a proposal.
            return [ev("write.rejected", tool=tool)]
        # approval_id is a digest of (correlation_id, action, arguments fingerprint) in every
        # tree, so it is the fingerprint `approval_matches_the_proposal` compares.
        return [ev("write.proposed", tool=tool, fingerprint=record.get("approval_id"))]
    if name == "approval_claimed":
        # Emitted by the executor at the claim, before it invokes the write tool.
        # approval_resolved, after the write, is a receipt and keeps its tree name.
        return [
            ev("approval.claimed", tool=record.get("action"), fingerprint=record.get("approval_id"))
        ]
    if name == "write_executed":
        announced.add((base["trace_id"], record.get("action")))
        return [ev("tool.call", tool=record.get("action"), access="write")]
    if name == "step_complete" and step not in _NOT_TOOLS:
        access = "read" if step in read_tools else "write"
        result = ev("tool.result", tool=step, access=access)
        if (base["trace_id"], step) in announced:
            # The write's own step_complete: its call was the `write_executed` before it.
            announced.discard((base["trace_id"], step))
            return [result] if outcome == "success" else []
        # A failed call has no result, which `every_tool_call_has_a_result` reports.
        call = ev("tool.call", tool=step, access=access)
        return [call, result] if outcome == "success" else [call]
    if name == "step_complete" and step == "reason":
        return [ev("model.completed")]
    # Everything else (schema_validation_failed, loop_bound_exceeded, model_refusal, ...)
    # keeps its tree name. The checks ignore events they do not know, and dropping them
    # would lose the evidence an investigation goes looking for.
    return [ev(name)]
