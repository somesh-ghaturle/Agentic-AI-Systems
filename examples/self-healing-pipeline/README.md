# self-healing-pipeline

**A model may propose a schema repair. It may not apply one.**

```bash
python3 examples/self-healing-pipeline/heal.py                 # offline, no model
python3 examples/self-healing-pipeline/heal.py --model phi3    # also ask a local Ollama model
python3 -m unittest tests.test_self_healing_pipeline -v        # from the repository root
```

No dependencies, no key. The model is optional.

---

## The pattern

A batch arrives with its columns renamed: `txn_id` where `transaction_id` used to be,
`total_cost` for `purchase_amount`. A strict pipeline stops with a `KeyError`. A
"self-healing" one, as in [this walkthrough](https://amanxai.com/2026/05/27/implementing-a-self-healing-data-pipeline/),
sends the old and new names to a local model, renames by the mapping it returns, checks that
every expected column is now present, and carries on.

That last check is the only guard, and it is a check on names. A mapping that swaps the id
and the amount passes it. So does one that sends two columns to the same target, or picks
the ship date when the schema means the order date. In each case the pipeline reports that
it healed and loads wrong data. Self-healing there means self-approving: a model's guess
decides what lands in the warehouse, and nobody looks.

## What runs

The same six batches, through the walkthrough's pipeline and through this one. Each
proposal is what a model plausibly returns:

```text
renamed              the article's case: four renames, mapped correctly
  article pipeline   loaded, correct
  this pipeline      stopped for approval
hallucinated-source  the model names a column the batch does not have
  article pipeline   rejected: crashed: KeyError ['purchase_amount']
  this pipeline      rejected: 'amount' is not a column in this batch
swapped              every expected name is present afterwards, so a names-only check passes
  article pipeline   LOADED WRONG DATA
  this pipeline      rejected: 'txn_id' -> 'purchase_amount': 3 of 3 values do not parse, e.g. 'A1'
duplicate-target     two sources onto one target; a rename keeps whichever came last
  article pipeline   LOADED WRONG DATA
  this pipeline      rejected: ['contact', 'email_address'] all map to 'customer_email'
values-drifted       the names are mapped right and the amounts arrived as '$150.00'
  article pipeline   LOADED WRONG DATA
  this pipeline      rejected: 'total_cost' -> 'purchase_amount': 3 of 3 values do not parse, e.g. '$150.00'
two-dates            both columns are valid dates; only someone who knows the data can tell
  article pipeline   LOADED WRONG DATA
  this pipeline      stopped for approval
```

The walkthrough's pipeline loads wrong data on four of six. This one loads nothing on its
first sight of any of them.

## Three things between the model and the load

**1. A mechanical check, for everything that needs no judgment.** `validate` rejects a
source column the batch does not have, a target the schema does not have, two sources onto
one target, an expected column nothing maps to, and any value that no longer parses as its
column's type. The schema is a name and a check per column, and the checks do most of the
work. A swapped id and amount have perfectly good names. What gives them away is `'A1'` in
a decimal column. None of this goes to a person, because asking a human to spot a duplicate
key is how approvals become rubber stamps.

**2. A human, for what is left.** A mapping that passes stops as a proposal, and the approver
sees sample values, not just names. `ship_date -> purchase_date` is plausible as names. It is
plainly wrong once the samples show June dates on May orders. This is the case validation
cannot catch, and the test suite says so instead of hiding it.

**3. A contract, so the human is asked once.** The approval is stored, keyed by the set of
incoming columns, so the same drift loads on the next batch without calling the model:

```text
batch 1: pending; the approver sees {'txn_id -> transaction_id': ['A1', 'A2', 'A3'], ...}
batch 2: loaded from the contract, 0 model calls
```

An approved contract is still validated on every batch, because names can stay the same
while values drift. It can be revoked, and revoking keeps the record of who approved it.

## Does the model earn its place?

`difflib_proposer` is the baseline: shared name tokens, character similarity to break ties,
no model. On the renamed batch it gets three of four, `txn_id`, `email_address` and `date`.
It misses `total_cost -> purchase_amount`, because that is a synonym, not a spelling, so the
gate rejects the batch. That one column is what a model adds here.

Whether a given model gets it right on *your* columns is a question this example cannot
answer for you. `--model phi3` (or any Ollama tag) runs the same batches against a local
model and reports each mapping against the right answer. If Ollama is not running, the
proposer fails, the batch is rejected, and nothing crashes. No model runs in CI, so this
README quotes no model's accuracy.

Only column names are sent to the model. A test checks that no row value appears in the
prompt.

## What this is not

- **Not schema evolution.** It repairs renamed columns. A column that is genuinely new, or
  genuinely gone, is rejected and left to whoever owns the schema.
- **Not semantic validation.** The checks catch what fails to parse. Two valid dates, two
  valid amounts in different currencies, or cents where dollars were meant all pass. That is
  why a person approves.
- **Not a value cleaner.** `'$150.00'` is rejected, not repaired. Using a model on row
  values is a different trade, at a different cost per row.
- **Not durable storage.** Contracts are one JSON file with no locking. Two pipelines
  writing at once can lose an approval. A real deployment keeps them in a table with a
  conditional write, the way the [approval stores](../../infra/) do.
- **Not an approval UI.** `Contracts.approve` takes a name. Who is allowed to give it, and
  how they authenticate, is the deployment's job. The [hermes-dashboard](../hermes-dashboard/README.md)
  shows one shape for it.

## Tests

18 tests. The group that matters is `TestNothingLoadsUnapproved`: on its first batch, no
case loads, and the gated pipeline never loads wrong data. `TestTheComparison` asserts the
table above rather than describing it, including the case validation cannot catch.

Mutation-tested. Fourteen deliberate breaks, each caught:

- a pending proposal loaded instead of stopping
- a hallucinated source allowed
- a hallucinated target allowed
- duplicate targets allowed
- a missing target allowed
- the value checks switched off
- a contract that skips validation
- a revoked contract still used
- a rejected proposal approved
- an approval with no approver
- a proposer error crashing the run
- a contract key that depends on column order
- row values sent to the model
- an unchanged schema loaded without its values checked

## Related

- [stale-referent](../stale-referent/README.md): the same lesson from the other side. An
  approval binds what it was shown, and the world can change underneath it.
- [hermes-agent](../hermes-agent/README.md): proposals that stop until a human approves that
  specific action.
- [trace-eval](../trace-eval/README.md): scoring what a system did, not what it said it did.
