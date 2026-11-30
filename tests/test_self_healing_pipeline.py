"""Tests for examples/self-healing-pipeline: a model may propose a schema repair, never apply one.

    python3 -m unittest tests.test_self_healing_pipeline -v

The group that matters is TestNothingLoadsUnapproved. The rest pin the mechanical checks, the
contract lifecycle, and the README's claims about where the article's pipeline goes wrong.
"""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "examples",
        "self-healing-pipeline",
    ),
)

import heal
from heal import CASES, RIGHT, Contracts, naive_run, outcome, run, validate

BY_NAME = {case.name: case for case in CASES}
RENAMED = BY_NAME["renamed"]


def proposing(mapping):
    calls = []

    def propose(expected, incoming):
        calls.append((expected, incoming))
        return mapping

    propose.calls = calls
    return propose


class TestValidate(unittest.TestCase):
    def test_the_right_mapping_has_no_problems(self):
        self.assertEqual(validate(RIGHT, RENAMED.columns, RENAMED.rows), [])

    def test_each_mechanical_fault_is_named(self):
        cols, rows = RENAMED.columns, RENAMED.rows
        faults = {
            "not a column in this batch": {**RIGHT, "amount": "purchase_amount"},
            "not a column in the schema": {**RIGHT, "date": "order_day"},
            "all map to 'customer_email'": {**RIGHT, "txn_id": "customer_email"},
            "nothing maps to 'purchase_date'": {k: v for k, v in RIGHT.items() if k != "date"},
            "values do not parse": {**RIGHT, "txn_id": "purchase_amount",
                                    "total_cost": "transaction_id"},
            "returned no mapping": {},
        }
        for expected, mapping in faults.items():
            with self.subTest(expected):
                self.assertIn(expected, "\n".join(validate(mapping, cols, rows)))

    def test_a_non_dict_answer_is_a_problem_not_a_crash(self):
        for answer in (None, ["txn_id"], "transaction_id"):
            self.assertTrue(validate(answer, RENAMED.columns, RENAMED.rows))


class TestNothingLoadsUnapproved(unittest.TestCase):
    """The property: a model's mapping never changes what loads without a named approval."""

    def test_no_case_loads_on_its_first_batch(self):
        for case in CASES:
            with self.subTest(case.name):
                result = run(case.columns, case.rows, proposing(case.proposal), Contracts())
                self.assertIn(result.status, ("pending", "rejected"))
                self.assertEqual(result.rows, [])

    def test_the_gated_pipeline_never_loads_wrong_data(self):
        for case in CASES:
            with self.subTest(case.name):
                result = run(case.columns, case.rows, proposing(case.proposal), Contracts())
                self.assertNotEqual(outcome(result, case), "LOADED WRONG DATA")

    def test_an_approved_mapping_loads_without_asking_the_model_again(self):
        contracts = Contracts()
        first = run(RENAMED.columns, RENAMED.rows, proposing(RIGHT), contracts)
        self.assertEqual(first.status, "pending")
        contracts.approve(first, approver="data-oncall")
        propose = proposing(RIGHT)
        second = run(RENAMED.columns, RENAMED.rows, propose, contracts)
        self.assertEqual((second.status, second.source), ("loaded", "contract"))
        self.assertEqual(propose.calls, [])
        self.assertEqual(outcome(second, RENAMED), "loaded, correct")

    def test_a_contract_is_still_validated_on_every_batch(self):
        contracts = Contracts()
        contracts.approve(run(RENAMED.columns, RENAMED.rows, proposing(RIGHT), contracts), "a")
        drifted = BY_NAME["values-drifted"]  # same column names, amounts now '$150.00'
        result = run(drifted.columns, drifted.rows, proposing(RIGHT), contracts)
        self.assertEqual((result.status, result.source), ("rejected", "contract"))

    def test_a_revoked_contract_goes_back_to_the_proposer(self):
        contracts = Contracts()
        first = run(RENAMED.columns, RENAMED.rows, proposing(RIGHT), contracts)
        contracts.approve(first, "a")
        contracts.revoke(first.key, by="b")
        result = run(RENAMED.columns, RENAMED.rows, proposing(RIGHT), contracts)
        self.assertEqual(result.status, "pending")

    def test_only_a_pending_proposal_with_a_named_approver_can_be_approved(self):
        contracts = Contracts()
        swapped = BY_NAME["swapped"]
        rejected = run(swapped.columns, swapped.rows, proposing(swapped.proposal), contracts)
        with self.assertRaises(ValueError):
            contracts.approve(rejected, "a")
        pending = run(RENAMED.columns, RENAMED.rows, proposing(RIGHT), contracts)
        with self.assertRaises(ValueError):
            contracts.approve(pending, "")
        self.assertEqual(contracts.data, {})

    def test_a_failing_model_stops_the_batch_without_crashing(self):
        def down(expected, incoming):
            raise OSError("connection refused")

        result = run(RENAMED.columns, RENAMED.rows, down, Contracts())
        self.assertEqual(result.status, "rejected")
        self.assertIn("connection refused", result.problems[0])

    def test_no_drift_loads_without_the_model_but_still_checks_values(self):
        cols = list(heal.SCHEMA)
        good = [dict(zip(cols, ("A1", "a@b.co", "1.00", "2026-01-01")))]
        bad = [dict(zip(cols, ("A1", "a@b.co", "one", "2026-01-01")))]
        propose = proposing(RIGHT)
        self.assertEqual(run(cols, good, propose, Contracts()).status, "loaded")
        self.assertEqual(run(cols, bad, propose, Contracts()).status, "rejected")
        self.assertEqual(propose.calls, [])


class TestContracts(unittest.TestCase):
    def test_contracts_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "contracts.json"
            first = run(RENAMED.columns, RENAMED.rows, proposing(RIGHT), Contracts(path))
            Contracts(path).approve(first, "data-oncall")
            stored = json.loads(path.read_text())[first.key]
            self.assertEqual(stored["approved_by"], "data-oncall")
            again = run(RENAMED.columns, RENAMED.rows, proposing({}), Contracts(path))
            self.assertEqual(again.status, "loaded")

    def test_the_key_ignores_column_order_but_not_the_columns(self):
        cols = RENAMED.columns
        self.assertEqual(heal.drift_key(cols), heal.drift_key(list(reversed(cols))))
        self.assertNotEqual(heal.drift_key(cols), heal.drift_key([*cols, "extra"]))


class TestTheComparison(unittest.TestCase):
    """What the README says about the article's pipeline, asserted rather than described."""

    def test_the_article_pipeline_loads_wrong_data_where_the_readme_says(self):
        wrong = {
            case.name
            for case in CASES
            if outcome(naive_run(case.columns, case.rows, proposing(case.proposal)), case)
            == "LOADED WRONG DATA"
        }
        self.assertEqual(wrong, {"swapped", "duplicate-target", "values-drifted", "two-dates"})

    def test_two_dates_passes_every_mechanical_check_and_reaches_a_human(self):
        """The honest limit: validation cannot tell ship_date from order_date. A person can,
        because the samples show June dates on May orders."""
        case = BY_NAME["two-dates"]
        self.assertEqual(validate(case.proposal, case.columns, case.rows), [])
        result = run(case.columns, case.rows, proposing(case.proposal), Contracts())
        self.assertEqual(result.status, "pending")
        self.assertEqual(result.samples["ship_date -> purchase_date"], ["2026-06-02"] * 3)

    def test_the_string_baseline_misses_only_the_synonym(self):
        got = heal.difflib_proposer(list(heal.SCHEMA), RENAMED.columns)
        self.assertEqual(got, {k: v for k, v in RIGHT.items() if k != "total_cost"})

    def test_the_demo_runs(self):
        with mock.patch("sys.stdout", new=io.StringIO()) as out:
            self.assertEqual(heal.main([]), 0)
        self.assertIn("batch 2: loaded from the contract, 0 model calls", out.getvalue())


class TestOllamaProposer(unittest.TestCase):
    def test_only_column_names_are_sent(self):
        sent = {}

        def fake_urlopen(req, timeout):
            sent["body"] = json.loads(req.data)
            sent["timeout"] = timeout
            return io.BytesIO(json.dumps({"response": json.dumps(RIGHT)}).encode())

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            got = heal.ollama_proposer("phi3")(list(heal.SCHEMA), RENAMED.columns)
        self.assertEqual(got, RIGHT)
        self.assertTrue(sent["timeout"])
        for row in RENAMED.rows:
            for value in row.values():
                self.assertNotIn(value, sent["body"]["prompt"])


if __name__ == "__main__":
    unittest.main()
