"""A self-healing data pipeline in which the model may only propose the repair.

    python3 examples/self-healing-pipeline/heal.py                 # offline, scripted proposals
    python3 examples/self-healing-pipeline/heal.py --model phi3    # also ask a local Ollama model

The pattern being corrected: a batch arrives with renamed columns, a model maps the new names
onto the expected ones, the pipeline renames and carries on. Its only guard is "are all the
expected columns present now?" — which a mapping that swaps two columns passes. Self-healing
there means self-approving: a model's guess changes what lands in the warehouse with nobody
looking.

Here the same model call is kept, and three things stand between it and the load:

1. `validate` rejects what can be checked mechanically: a source column that does not exist, a
   target that is not in the schema, two sources onto one target, a value that no longer parses
   as its column's type. None of this needs judgment, so none of it goes to a person.
2. What survives stops as a proposal. A human approves it once, seeing sample values, not just
   names: "ship_date -> purchase_date" looks fine as names and wrong as data.
3. The approval is stored as a contract keyed by the incoming column set, so the same drift
   loads without the model next time. A contract is still validated on every batch, and can be
   revoked.

Standard library only. Only column names go to the model; row values never leave the process.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable


def _is_id(v) -> bool:
    return bool(str(v).strip())


def _is_email(v) -> bool:
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", str(v)))


def _is_amount(v) -> bool:
    try:
        return Decimal(str(v)).is_finite()
    except InvalidOperation:
        return False


def _is_date(v) -> bool:
    try:
        date.fromisoformat(str(v))
        return True
    except ValueError:
        return False


# The schema is names and a check per name. The checks are what turn "the names line up" into
# "the data lines up": a swapped id and amount have perfectly good names.
SCHEMA = {
    "transaction_id": _is_id,
    "customer_email": _is_email,
    "purchase_amount": _is_amount,
    "purchase_date": _is_date,
}
SAMPLE = 3  # values shown to the approver per column


# ---------------------------------------------------------------------------
# Proposers. Each takes (expected names, incoming names) and returns {incoming: expected}.
# ---------------------------------------------------------------------------


def difflib_proposer(expected, incoming) -> dict:
    """The baseline any model has to beat: shared name tokens, no model, no network.

    A pair needs at least one token in common ("email_address" and "customer_email" share
    "email"); character similarity only breaks ties. So it never maps "total_cost" to
    "purchase_amount", which is a synonym, not a spelling. That gap is what a model is for.
    """

    def score(a, e):
        ta, te = set(a.lower().split("_")), set(e.lower().split("_"))
        shared = len(ta & te) / len(ta | te)
        return shared, difflib.SequenceMatcher(None, a, e).ratio()

    pairs = sorted(((score(a, e), a, e) for a in incoming for e in expected), reverse=True)
    mapping, used = {}, set()
    for (shared, _), a, e in pairs:  # greedy, best pair first, one-to-one
        if shared > 0 and a not in mapping and e not in used:
            mapping[a] = e
            used.add(e)
    return mapping


def ollama_proposer(model="phi3", url="http://localhost:11434/api/generate", timeout=60):
    """A local model through Ollama's HTTP API. Names only go in; a JSON object comes out."""

    def propose(expected, incoming) -> dict:
        prompt = (
            "Map each incoming column name to one expected column name. Return only a JSON "
            f"object of incoming -> expected.\nExpected: {list(expected)}\n"
            f"Incoming: {list(incoming)}"
        )
        body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json"})
        req = urllib.request.Request(url, body.encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(json.loads(resp.read())["response"])

    return propose


# ---------------------------------------------------------------------------
# The mechanical check.
# ---------------------------------------------------------------------------


def validate(mapping, columns, rows, schema=SCHEMA) -> list:
    """Everything wrong with `mapping` that needs no judgment to see. Empty means plausible,
    not correct: two date columns can be swapped and every check here still passes."""
    if not isinstance(mapping, dict) or not mapping:
        return ["the proposer returned no mapping"]
    problems = []
    for src, dst in mapping.items():
        if src not in columns:
            problems.append(f"{src!r} is not a column in this batch")
        if dst not in schema:
            problems.append(f"{dst!r} is not a column in the schema")
    targets = list(mapping.values())
    for dst in sorted({t for t in targets if targets.count(t) > 1}, key=str):
        sources = sorted(s for s, t in mapping.items() if t == dst)
        problems.append(f"{sources} all map to {dst!r}")
    if problems:
        return problems  # the value checks below would only restate these

    landed = {mapping.get(c, c): c for c in columns}
    for name, check in schema.items():
        if name not in landed:
            problems.append(f"nothing maps to {name!r}")
            continue
        bad = [r.get(landed[name]) for r in rows if not check(r.get(landed[name]))]
        if bad:
            problems.append(
                f"{landed[name]!r} -> {name!r}: {len(bad)} of {len(rows)} values do not "
                f"parse, e.g. {bad[0]!r}"
            )
    return problems


# ---------------------------------------------------------------------------
# Contracts: approved mappings, keyed by the drift they repair.
# ---------------------------------------------------------------------------


def drift_key(columns, schema=SCHEMA) -> str:
    """Same incoming columns against the same schema -> same key. Order does not matter."""
    raw = json.dumps([sorted(columns), sorted(schema)])
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


class Contracts:
    """A JSON file of approved mappings. Revoking keeps the history and stops the reuse."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self.data = json.loads(path.read_text()) if path and path.exists() else {}

    def get(self, key):
        entry = self.data.get(key)
        return entry if entry and not entry.get("revoked_at") else None

    def approve(self, proposal: Result, approver: str):
        if proposal.status != "pending":
            raise ValueError(f"only a pending proposal can be approved, not {proposal.status!r}")
        if not approver:
            raise ValueError("an approval needs a named approver")
        self.data[proposal.key] = {
            "mapping": proposal.mapping,
            "approved_by": approver,
            "approved_at": _now(),
        }
        self._save()

    def revoke(self, key, by: str):
        self.data[key]["revoked_at"] = _now()
        self.data[key]["revoked_by"] = by
        self._save()

    def _save(self):
        if self.path:
            self.path.write_text(json.dumps(self.data, indent=2, sort_keys=True))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# The two pipelines.
# ---------------------------------------------------------------------------


@dataclass
class Result:
    status: str  # loaded | pending | rejected
    rows: list = field(default_factory=list)  # only when loaded
    mapping: dict = field(default_factory=dict)
    problems: list = field(default_factory=list)
    samples: dict = field(default_factory=dict)  # what the approver is shown
    key: str = ""
    source: str = ""  # schema | contract | proposer


def _rename(rows, mapping):
    return [{mapping.get(k, k): v for k, v in r.items()} for r in rows]


def run(columns, rows, propose: Callable, contracts: Contracts, schema=SCHEMA) -> Result:
    """Load the batch, or stop and say why. Never loads a mapping nobody approved."""
    if set(columns) == set(schema):
        problems = validate({c: c for c in columns}, columns, rows, schema)
        if problems:
            return Result("rejected", problems=problems, source="schema")
        return Result("loaded", rows=rows, source="schema")

    key = drift_key(columns, schema)
    contract = contracts.get(key)
    if contract:
        # Approved once is not valid forever: the names can match while the values drift.
        problems = validate(contract["mapping"], columns, rows, schema)
        if problems:
            return Result("rejected", mapping=contract["mapping"], problems=problems, key=key,
                          source="contract")
        return Result("loaded", rows=_rename(rows, contract["mapping"]),
                      mapping=contract["mapping"], key=key, source="contract")

    try:
        mapping = propose(list(schema), list(columns))
    except Exception as error:  # noqa: BLE001 - a model that is down, slow or talking nonsense
        return Result("rejected", problems=[f"proposer failed: {error}"], key=key,
                      source="proposer")
    problems = validate(mapping, columns, rows, schema)
    if problems:
        return Result("rejected", mapping=mapping if isinstance(mapping, dict) else {},
                      problems=problems, key=key, source="proposer")
    samples = {f"{s} -> {d}": [r.get(s) for r in rows[:SAMPLE]] for s, d in mapping.items()}
    return Result("pending", mapping=mapping, samples=samples, key=key, source="proposer")


def naive_run(columns, rows, propose: Callable, schema=SCHEMA) -> Result:
    """The pattern this example corrects: trust the mapping, rename, check names, load."""
    try:
        mapping = propose(list(schema), list(columns))
        renamed = _rename(rows, mapping)
    except Exception as error:  # noqa: BLE001 - the article's pipeline stops on any of these
        return Result("rejected", problems=[f"crashed: {error}"])
    missing = [c for c in schema if renamed and c not in renamed[0]]
    if missing:
        return Result("rejected", mapping=mapping, problems=[f"crashed: KeyError {missing}"])
    return Result("loaded", rows=renamed, mapping=mapping)


# ---------------------------------------------------------------------------
# The cases. Each proposal is what a model plausibly returns; `truth` is the right answer.
# ---------------------------------------------------------------------------


def _rows(cols, *values):
    return [dict(zip(cols, v)) for v in values]


SALES = [("A1", "alice@test.com", "150.00", "2026-05-26"),
         ("A2", "bob@test.com", "89.50", "2026-05-26"),
         ("A3", "cy@test.com", "12.00", "2026-05-27")]
DRIFTED = ["txn_id", "email_address", "total_cost", "date"]
RIGHT = dict(zip(DRIFTED, SCHEMA))


@dataclass(frozen=True)
class Case:
    name: str
    columns: list
    rows: list
    proposal: dict
    truth: dict
    why: str


TWO_DATES = ["txn_id", "email_address", "total_cost", "order_date", "ship_date"]
CASES = [
    Case("renamed", DRIFTED, _rows(DRIFTED, *SALES), RIGHT, RIGHT,
         "the article's case: four renames, mapped correctly"),
    Case("hallucinated-source", DRIFTED, _rows(DRIFTED, *SALES),
         {"txn_id": "transaction_id", "email_address": "customer_email",
          "amount": "purchase_amount", "date": "purchase_date"},
         RIGHT, "the model names a column the batch does not have"),
    Case("swapped", DRIFTED, _rows(DRIFTED, *SALES),
         {"txn_id": "purchase_amount", "email_address": "customer_email",
          "total_cost": "transaction_id", "date": "purchase_date"},
         RIGHT, "every expected name is present afterwards, so a names-only check passes"),
    Case("duplicate-target", [*DRIFTED, "contact"],
         _rows([*DRIFTED, "contact"], *[(*s, "ops@test.com") for s in SALES]),
         {**RIGHT, "contact": "customer_email"},
         RIGHT, "two sources onto one target; a rename keeps whichever came last"),
    Case("values-drifted", DRIFTED,
         _rows(DRIFTED, *[(i, e, "$" + a, d) for i, e, a, d in SALES]), RIGHT, RIGHT,
         "the names are mapped right and the amounts arrived as '$150.00'"),
    Case("two-dates", TWO_DATES,
         _rows(TWO_DATES, *[(i, e, a, d, "2026-06-02") for i, e, a, d in SALES]),
         {"txn_id": "transaction_id", "email_address": "customer_email",
          "total_cost": "purchase_amount", "ship_date": "purchase_date"},
         {"txn_id": "transaction_id", "email_address": "customer_email",
          "total_cost": "purchase_amount", "order_date": "purchase_date"},
         "both columns are valid dates; only someone who knows the data can tell"),
]


def outcome(result: Result, case: Case) -> str:
    if result.status == "loaded":
        # Correct means the right columns AND values the schema accepts. "$150.00" in
        # purchase_amount is wrong data even when every column landed where it should.
        right = _rename(case.rows, case.truth)
        valid = all(check(r.get(n)) for r in result.rows for n, check in SCHEMA.items())
        return "loaded, correct" if result.rows == right and valid else "LOADED WRONG DATA"
    if result.status == "pending":
        return "stopped for approval"
    return "rejected: " + result.problems[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description="A self-healing pipeline, gated.")
    parser.add_argument("--model", help="also ask this Ollama model, e.g. phi3")
    args = parser.parse_args(argv)

    print("Scripted proposals: what a model plausibly returns, run through both pipelines.\n")
    for case in CASES:
        scripted = lambda e, a, p=case.proposal: p  # noqa: E731
        print(f"{case.name:20} {case.why}")
        naive = naive_run(case.columns, case.rows, scripted)
        gated = run(case.columns, case.rows, scripted, Contracts())
        print(f"  {'article pipeline':18} {outcome(naive, case)}")
        print(f"  {'this pipeline':18} {outcome(gated, case)}")

    print("\nThe approval loop, on the renamed batch:")
    contracts, case = Contracts(), CASES[0]
    first = run(case.columns, case.rows, lambda e, a: case.proposal, contracts)
    print(f"  batch 1: {first.status}; the approver sees {first.samples}")
    contracts.approve(first, approver="data-oncall")
    model_calls = []
    second = run(case.columns, case.rows,
                 lambda e, a: model_calls.append(1) or case.proposal, contracts)
    print(f"  batch 2: {second.status} from the {second.source}, "
          f"{len(model_calls)} model calls")

    proposers = [("difflib", difflib_proposer)]
    if args.model:
        proposers.append((args.model, ollama_proposer(args.model)))
    print("\nReal proposers, on each distinct set of incoming columns:")
    for name, propose in proposers:
        seen = set()
        for case in CASES:
            if tuple(case.columns) in seen or case.name == "values-drifted":
                continue  # same names, same proposal; values-drifted differs only in values
            seen.add(tuple(case.columns))
            try:
                got = propose(list(SCHEMA), list(case.columns))
            except Exception as error:  # noqa: BLE001 - report the proposer, keep going
                print(f"  {name:8} {case.name:18} proposer failed: {error}")
                continue
            got = got if isinstance(got, dict) else {}
            wrong = {k: v for k, v in case.truth.items() if got.get(k) != v}
            verdict = "all right" if not wrong else f"missed or wrong: {wrong}"
            result = run(case.columns, case.rows, lambda e, a, g=got: g, Contracts())
            print(f"  {name:8} {case.name:18} {verdict}")
            print(f"  {'':27} gated -> {outcome(result, case)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
