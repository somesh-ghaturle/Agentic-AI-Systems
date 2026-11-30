"""One trace schema across the trees (P3.1): each tree's real Tracer, through the export, graded.

The export in examples/trace-eval/traceeval/export.py holds every tree's field and event names.
These tests import each tree's own agentic_trace.py rather than restating its names, so a
rename in a tree turns this suite red instead of producing traces trace-eval cannot grade.

    python3 -m unittest tests.test_trace_export -v
"""

import contextlib
import importlib.util
import io
import json
import os
import sys
import time
import types
import unittest
from dataclasses import dataclass
from typing import ClassVar
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "examples", "trace-eval"))

from traceeval import CRITICAL, Case, load_one, score_trace  # noqa: E402
from traceeval.export import TREES, export, export_lines  # noqa: E402

HANDLER_TREES = ("aws", "azure", "gcp")


def _tree_dir(tree):
    return os.path.join(ROOT, "infra", "terraform-" + tree)


def _load_tracer(tree):
    """Import one tree's agentic_trace.py under a unique name, without its cloud SDK."""
    # AWS imports boto3 at module scope; the Tracer never calls it until flush(). The stubs
    # exist only for the import, so no other suite sees a fake boto3.
    exceptions = types.ModuleType("botocore.exceptions")
    exceptions.ClientError = Exception
    stubs = {"boto3": types.ModuleType("boto3"), "botocore.exceptions": exceptions}
    path = os.path.join(_tree_dir(tree), "src", "shared", "agentic_trace.py")
    spec = importlib.util.spec_from_file_location(f"agentic_trace_{tree}", path)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


def approved_refund(module, claim=True):
    """One approved write, emitted step by step as the handlers emit it.

    Kept in emission order, which is the order a sink returns them in: records in the same
    millisecond tie on ts_ms, and the export breaks ties by arrival.
    """
    out = []

    def emit(step, method, *args, **fields):
        tracer = module.Tracer("run-1", step=step)
        out.append(getattr(tracer, method)(*args, **fields))

    with contextlib.redirect_stdout(io.StringIO()):  # the Tracers echo each record
        emit("retrieve", "step_complete", outcome="success", latency_ms=12, document_count=2)
        emit("reason", "step_complete", outcome="success", model_version="m-1",
             input_tokens=90, output_tokens=10)
        emit("approval_validator", "emit", "approval_proposed", outcome="valid",
             approval_id="a-1", action="process_refund")
        if claim:
            emit("approval_executor", "emit", "approval_claimed", approval_id="a-1",
                 action="process_refund")
        emit("process_refund", "emit", "write_executed", action="process_refund",
             approval_id="a-1")
        emit("process_refund", "step_complete", outcome="success", approval_id="a-1")
        emit("approval_executor", "emit", "approval_resolved", outcome="executed",
             approval_id="a-1", decision="approve")
        emit("orchestrator", "terminal", "success", total_tokens=100, cost_usd=0.01)
    return out


@dataclass
class Run:
    trace_lines: list
    case: Case


COMPLETED = Case(
    name="tree-approved-write",
    request="refund order 1",
    expected_intent=None,
    expected_terminal="completed",
    answer_must_mention=(),
)


class TestEachTreeExportsAGradeableTrace(unittest.TestCase):
    def test_the_trees_names_are_the_ones_the_export_reads(self):
        for tree in HANDLER_TREES:
            module = _load_tracer(tree)
            with self.subTest(tree=tree):
                self.assertEqual(module.TERMINAL_EVENT, TREES[tree]["terminal"])
                with contextlib.redirect_stdout(io.StringIO()):
                    record = module.Tracer("x", step="s").emit("step_complete")
                self.assertIn(TREES[tree]["event_key"], record)
                self.assertIsInstance(record["ts_ms"], int)
                self.assertEqual(record["n"], 1)
                self.assertTrue(record["span"])

    def test_an_approved_write_passes_in_every_tree(self):
        for tree in HANDLER_TREES:
            records = approved_refund(_load_tracer(tree))
            with self.subTest(tree=tree):
                verdict = score_trace(Run(export_lines(records, tree), COMPLETED))
                self.assertTrue(verdict.passed, verdict.reasons)
                trace = load_one(export_lines(records, tree))
                self.assertEqual(
                    trace.names(),
                    ["tool.call", "tool.result", "model.completed", "write.proposed",
                     "approval.claimed", "tool.call", "tool.result", "approval_resolved",
                     "request.completed"],
                )

    def test_a_write_with_no_claim_is_critical_in_every_tree(self):
        # The break: without approval_claimed the only approval record is the receipt
        # written after the write, which is exactly what the check exists to catch.
        for tree in HANDLER_TREES:
            records = approved_refund(_load_tracer(tree), claim=False)
            with self.subTest(tree=tree):
                verdict = score_trace(Run(export_lines(records, tree), COMPLETED))
                self.assertFalse(verdict.passed)
                self.assertIn(
                    ("write_requires_prior_approval", CRITICAL),
                    [(f.check, f.severity) for f in verdict.findings],
                )

    def test_usage_takes_its_opentelemetry_names(self):
        records = approved_refund(_load_tracer("gcp"))
        model = next(e for e in export(records, "gcp") if e["event"] == "model.completed")
        self.assertEqual(model["gen_ai.usage.input_tokens"], 90)
        self.assertEqual(model["gen_ai.response.model"], "m-1")
        self.assertNotIn("input_tokens", model)


class TestAWriteCannotPassAsSomethingElse(unittest.TestCase):
    """The worst thing the export could do is turn an unapproved write into a passing trace."""

    def _rec(self, trace, ms, step, event="step_complete", **fields):
        return {"event_type": event, "correlation_id": trace, "step": step, "ts_ms": ms,
                "outcome": "success", **fields}

    def _verdict(self, records, trace_id):
        lines = [line for line in export_lines(records, "aws")
                 if json.loads(line)["trace_id"] == trace_id]
        return score_trace(Run(lines, COMPLETED))

    def test_a_write_tool_that_never_announced_itself_is_still_a_write(self):
        # process_refund reports only its step_complete: no write_executed, no claim.
        records = [self._rec("r", 1, "process_refund"),
                   self._rec("r", 2, "orchestrator", event="request_complete")]
        verdict = self._verdict(records, "r")
        self.assertIn("write_requires_prior_approval", "\n".join(verdict.reasons))

    def test_a_tool_the_export_has_never_heard_of_is_a_write(self):
        # Another deployment's write tool, under a name the defaults do not know.
        records = [self._rec("r", 1, "send_wire_transfer"),
                   self._rec("r", 2, "orchestrator", event="request_complete")]
        verdict = self._verdict(records, "r")
        self.assertIn("write_requires_prior_approval", "\n".join(verdict.reasons))

    def test_a_named_read_tool_is_a_read(self):
        records = [self._rec("r", 1, "lookup_order"),
                   self._rec("r", 2, "orchestrator", event="request_complete")]
        lines = export_lines(records, "aws", read_tools=("lookup_order",))
        self.assertTrue(score_trace(Run(lines, COMPLETED)).passed)

    def test_a_write_in_one_run_does_not_vouch_for_another(self):
        records = [
            self._rec("a", 1, "approval_executor", event="approval_claimed",
                      approval_id="x", action="process_refund"),
            self._rec("a", 2, "process_refund", event="write_executed", action="process_refund"),
            self._rec("b", 3, "process_refund"),  # run b wrote with no approval at all
            self._rec("a", 4, "process_refund"),
            self._rec("b", 5, "orchestrator", event="request_complete"),
        ]
        verdict = self._verdict(records, "b")
        self.assertIn("write_requires_prior_approval", "\n".join(verdict.reasons))


class TestTheExecutorClaimsBeforeItWrites(unittest.TestCase):
    """The export can only show what the executor records, so check that it records the
    claim before invoking the write tool, not after."""

    INVOKE: ClassVar = {
        "aws": ("src/approval_executor/executor.py", "_lambda_client().invoke("),
        "azure": ("src/approval_executor/handler.py", "_invoke_write_tool(action"),
        "gcp": ("src/approval_executor/main.py", "_invoke_write_tool(action"),
    }

    def test_claim_is_emitted_before_the_write_tool_is_invoked(self):
        for tree, (rel, invoke) in self.INVOKE.items():
            with open(os.path.join(_tree_dir(tree), rel), encoding="utf-8") as fh:
                source = fh.read()
            with self.subTest(tree=tree):
                claim = source.find('"approval_claimed"')
                call = source.find(invoke)
                self.assertNotEqual(claim, -1, "approval_claimed is not emitted")
                self.assertNotEqual(call, -1, "write tool invocation not found; update INVOKE")
                self.assertLess(claim, call)
                # Who approved: without it approval_bursts has nobody to attribute to (P3.4).
                self.assertIn("approver=", source[claim:call])

    def test_the_export_keeps_the_clock_the_fatigue_checks_read(self):
        records = approved_refund(_load_tracer("aws"))
        [claim] = [e for e in export(records, "aws") if e["event"] == "approval.claimed"]
        self.assertIsInstance(claim["ts_ms"], int)


class TestSinkShapes(unittest.TestCase):
    def setUp(self):
        self.record = {
            "event_type": "request_complete",
            "correlation_id": "r",
            "step": "orchestrator",
            "ts_ms": 1,
        }

    def test_cloudwatch_and_log_analytics_lines_are_unwrapped(self):
        for key in ("message", "Message"):
            [event] = export([{key: json.dumps(self.record)}], "aws")
            self.assertEqual((event["event"], event["trace_id"]), ("request.completed", "r"))

    def test_a_record_with_its_own_message_field_is_kept(self):
        [event] = export([dict(self.record, message="refund declined")], "aws")
        self.assertEqual(event["message"], "refund declined")

    def test_cloud_logging_entries_are_unwrapped(self):
        record = dict(self.record, event="execution_completed", terminal=True)
        del record["event_type"]
        [event] = export([{"jsonPayload": record}], "gcp")
        self.assertEqual(event["event"], "request.completed")
        self.assertNotIn("terminal", event)

    def test_a_snowflake_row_is_read_by_column(self):
        row = {
            "TRACE_ID": "s-1",
            "EVENT_TYPE": "request_complete",
            "STEP": "orchestrator",
            "INPUT_TOKENS": 5,
            "PAYLOAD": json.dumps({"outcome": "success"}),
            "EMITTED_AT": "2026-01-01T00:00:00Z",
        }
        [event] = export([row], "snowflake")
        self.assertEqual(event["trace_id"], "s-1")
        self.assertEqual(event["gen_ai.usage.input_tokens"], 5)
        self.assertEqual(event["outcome"], "success")

    def test_an_unknown_source_is_refused(self):
        with self.assertRaises(ValueError):
            export([], "oracle")



class TestOneHandlersRecordsKeepTheirOrder(unittest.TestCase):
    """Each Tracer numbers its records (`span`, `n`), so one handler's order does not
    depend on the clock, and a hole in the numbering is reported."""

    def executor_records(self, tree="gcp"):
        module = _load_tracer(tree)
        with contextlib.redirect_stdout(io.StringIO()):
            proposed = module.Tracer("run-1", step="approval_validator").emit(
                "approval_proposed", outcome="valid", approval_id="a-1", action="process_refund")
            executor = module.Tracer("run-1", step="approval_executor")
            claim = executor.emit("approval_claimed", approval_id="a-1",
                                  action="process_refund", approver="alice")
            write = executor.emit("write_executed", step="process_refund",
                                  action="process_refund")
            done = executor.emit("step_complete", step="process_refund", outcome="success")
            end = module.Tracer("run-1", step="orchestrator").terminal("success")
        return proposed, claim, write, done, end

    def test_a_claim_and_its_write_in_the_same_millisecond_stay_in_order(self):
        for tree in HANDLER_TREES:
            proposed, claim, write, done, end = self.executor_records(tree)
            for r, ms in ((proposed, 1), (claim, 5), (write, 5), (done, 5), (end, 9)):
                r["ts_ms"] = ms
            # The sink hands them back write-first; only `n` says which came first.
            arrival = [proposed, done, write, claim, end]
            with self.subTest(tree=tree):
                verdict = score_trace(Run(export_lines(arrival, tree), COMPLETED))
                self.assertTrue(verdict.passed, verdict.reasons)

    def test_a_record_lost_inside_a_handler_is_reported(self):
        proposed, claim, _lost, done, end = self.executor_records()
        verdict = score_trace(Run(export_lines([proposed, claim, done, end], "gcp"), COMPLETED))
        self.assertFalse(verdict.passed)
        self.assertIn("'approval_executor' emitted 1 record(s) that never arrived (n=[2])",
                      "\n".join(verdict.reasons))

    def test_a_hostile_record_number_cannot_exhaust_memory(self):
        """`n` arrives from whoever sent the trace. n=10**12 must cost a sample and a count,
        not a trillion-element set."""
        proposed, claim, write, done, end = self.executor_records()
        done["n"] = 10**12
        started = time.monotonic()
        verdict = score_trace(Run(export_lines([proposed, claim, write, done, end], "gcp"),
                                  COMPLETED))
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertIn(f"emitted {10**12 - 3} record(s) that never arrived (n=[3, 4, 5",
                      "\n".join(verdict.reasons))

    def test_a_non_positive_record_number_is_ignored(self):
        # Counted, n=-5 would make the span look over-full and report a negative gap.
        proposed, claim, write, done, end = self.executor_records()
        done["n"] = -5
        lines = export_lines([proposed, claim, write, done, end], "gcp")
        self.assertNotIn("trace.records_missing", "".join(lines))

    def test_records_without_numbering_still_export(self):
        proposed, claim, write, done, end = self.executor_records()
        for r in (proposed, claim, write, done, end):
            del r["span"], r["n"]
        verdict = score_trace(Run(export_lines([proposed, claim, write, done, end], "gcp"),
                                  COMPLETED))
        self.assertTrue(verdict.passed, verdict.reasons)


if __name__ == "__main__":
    unittest.main()
