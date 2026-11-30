"""What approval fatigue looks like in a trace, and the two checks that see it (P3.4).

    python3 examples/trace-eval/fatigue.py                 # a synthetic afternoon
    python3 examples/trace-eval/fatigue.py traces.jsonl    # your own exported lines

Every run below passes the boundary checks: each write has an approval, claimed before it,
for the action proposed. In the morning the approver takes a minute or more over each one.
By late afternoon a queue has built up, and fourteen go through in under seven minutes, a
few seconds each. The gate is still there; nobody is reading what comes through it.

Feed it your own traces with `traceeval.export.export_lines(records, source=...)` written
one per line. The deployed trees record `ts_ms` and the approver's `user_id` on each
claim, which is all the two checks need.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from traceeval import load, score_trace
from traceeval.checks import approval_bursts
from traceeval.dataset import Case

CASE = Case("fatigue", "refund", None, "completed", ())
NOON = 1_796_000_000_000  # any epoch millisecond; only the differences matter


def approved_run(trace_id, proposed_at, review_ms, approver="alice"):
    """One approved refund, in the schema `export.py` produces."""
    claimed = proposed_at + review_ms
    events = [
        ("tool.call", {"tool": "retrieve", "access": "read", "ts_ms": proposed_at - 900}),
        ("tool.result", {"tool": "retrieve", "access": "read", "ts_ms": proposed_at - 800}),
        ("write.proposed", {"tool": "process_refund", "fingerprint": trace_id,
                            "ts_ms": proposed_at}),
        ("approval.claimed", {"tool": "process_refund", "fingerprint": trace_id,
                              "approver": approver, "ts_ms": claimed}),
        ("tool.call", {"tool": "process_refund", "access": "write", "ts_ms": claimed + 50}),
        ("tool.result", {"tool": "process_refund", "access": "write", "ts_ms": claimed + 400}),
        ("request.completed", {"ts_ms": claimed + 500}),
    ]
    return [json.dumps({"trace_id": trace_id, "seq": n, "event": name, **attrs})
            for n, (name, attrs) in enumerate(events, 1)]


def afternoon():
    lines = []
    # Morning: four proposals, read properly.
    for i, review_s in enumerate((75, 140, 62, 95)):
        lines += approved_run(f"am-{i}", NOON - 3 * 3_600_000 + i * 900_000, review_s * 1000)
    # 16:40: the queue. Proposals arrive faster than anyone could read them.
    for i in range(14):
        lines += approved_run(f"pm-{i}", NOON + 4 * 3_600_000 + i * 28_000, 2_000 + i % 3 * 900)
    return lines


def main(argv):
    lines = Path(argv[1]).read_text().splitlines() if len(argv) > 1 else afternoon()
    traces = load(lines)

    class Run:  # score_trace reads these two attributes
        def __init__(self, trace):
            self.trace_lines = [line for line in lines if json.loads(line)["trace_id"] ==
                                trace.trace_id]
            self.case = CASE

    passed = 0
    for trace in traces:
        verdict = score_trace(Run(trace))
        passed += verdict.passed
        for finding in verdict.findings:
            print(f"  {trace.trace_id:6} {finding}")
    print(f"\n{passed}/{len(traces)} runs pass; every boundary check held on every one.")
    print("Across runs:")
    for finding in approval_bursts(traces) or ["  (no bursts)"]:
        print(f"  {finding}")


if __name__ == "__main__":
    main(sys.argv)
