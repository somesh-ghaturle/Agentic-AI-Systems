# The seams between the HCL and the handlers, which neither side's tests can see alone.
#
# Each function app serves `/api/<route>`, where <route> is what its function_app.py passes
# to @app.route. The modules publish URLs that callers use. When the two disagree the deploy
# succeeds, every health check passes, and every call is a 404. The validator, the executor
# and the trace emitter all disagreed until this file existed: the Logic App called
# /api/validate on an app serving /api/approval_validator, so no proposal could reach a
# human. The emitter's records went nowhere either, so no alert could fire on any of it.
#
# Read statically, so it needs no Azure SDK and no deployment.
#
#     python3 -m unittest discover -s infra/terraform-azure/src/tests

import os
import re
import unittest

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TREE = os.path.dirname(SRC)


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


def route(package):
    match = re.search(r'@app\.route\(route="([^"]+)"', _read(SRC, package, "function_app.py"))
    return match.group(1)


def published_path(module, output):
    text = _read(TREE, "modules", module, "outputs.tf")
    block = re.search(r'output\s+"' + output + r'"\s*\{(.*?)\n\}', text, re.S).group(1)
    return re.search(r'/api/([^"$}]+)"', block).group(1)


class TestEveryPublishedUrlIsServed(unittest.TestCase):
    PAIRS = (
        ("approval", "validator_url", "approval_validator"),
        ("approval", "executor_url", "approval_executor"),
        ("observability", "trace_emitter_url", "emit_trace"),
    )

    def test_each_url_path_is_the_route_its_app_serves(self):
        for module, output, package in self.PAIRS:
            with self.subTest(output=output):
                self.assertEqual(published_path(module, output), route(package))

    def test_tool_urls_are_api_slash_tool_name(self):
        # modules/tools publishes /api/${name} for every tool, keyed by the package name.
        self.assertIn("/api/${name}", _read(TREE, "modules", "tools", "outputs.tf"))
        for package in ("retrieve", "reason", "process_refund"):
            with self.subTest(tool=package):
                self.assertEqual(route(package), package)


class TestTheWorkflowsTraceRecordsSurviveEmitTrace(unittest.TestCase):
    def setUp(self):
        self.workflow = _read(TREE, "modules", "orchestration", "main.tf")
        handler = _read(SRC, "emit_trace", "handler.py")
        known = re.search(r"KNOWN_OUTCOMES = frozenset\(\{([^}]*)\}\)", handler).group(1)
        self.known = set(re.findall(r'"([^"]+)"', known))

    def test_every_outcome_the_workflow_sends_is_a_known_one(self):
        sent = set(re.findall(r'^\s*outcome\s*=\s*"([^"]+)"', self.workflow, re.M))
        self.assertTrue(sent, "no outcomes found in the workflow; the reader is broken")
        self.assertEqual(sent - self.known, set(), "stored as other:<value> by emit_trace")

    def test_success_sends_usage_where_emit_trace_reads_it(self):
        body = re.search(r"RecordSuccess = merge\(.*?runAfter", self.workflow, re.S).group(0)
        self.assertRegex(body, r"decision\s*=\s*\"@body\('Reason'\)\"")
        # Top-level usage is dropped by emit_trace.normalize; sending it there is the bug.
        self.assertNotRegex(body, re.compile(r"^\s*(cost_usd|total_tokens)\s*=", re.M))


if __name__ == "__main__":
    unittest.main()
