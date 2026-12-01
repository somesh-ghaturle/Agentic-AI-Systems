# Next phases plan

The work list after the 2026-11-16 review. The "fix now" and "can be better" items and phase 2
are finished and recorded here with what was done. Phase 3 is mostly done. **The next plan of
action is the table of 15-day batches under [Order](#order)**. A scheduled task works through
it and opens one draft PR per batch. Items that need a key or a cloud account are listed there
too, unscheduled.
[ENHANCEMENT-PLAN.md](ENHANCEMENT-PLAN.md) is the record of earlier work and
[ROADMAP.md](../ROADMAP.md) is the direction.

**Status values.** `Done` — changed and checked. `Open` — not started. `Declined` — looked at
and deliberately not done, with the reason.

**Scope of the review.** Repository structure, the root documents, CI, Dependabot, the
Dockerfiles, and the GitHub settings. The Terraform modules and the architecture chapters were
not read line by line, so nothing here is a finding about the infrastructure code itself.

## Fix now

| ID | Item | Status |
| --- | --- | --- |
| F1 | Protect `main` | Done |
| F2 | Dependabot coverage gaps | Done |
| F3 | Published image runs as root, with no SBOM or provenance | Done |
| F4 | `uv.lock` is an empty stub | Done |
| F5 | ROADMAP says 5 decision records, there are 4 | Done |
| F6 | `REPOSITORY-DISCREPANCIES.md` reads as current but is stale | Done |
| F7 | No GitHub Release and no changelog | Done |
| F8 | Discussions are advertised but disabled | Done |
| F9 | The `rag-langchain` image did not build | Done |

### F1 — Protect `main`

The repository's thesis is that no change lands without an approval, and `main` accepted a
direct push. A ruleset named `protect-main` now requires a pull request, and blocks force
pushes and deletion of the branch.

It also requires the `gate` check since P2.9. One thing it deliberately does not require, and
one it could not require at first:

- **An approving review.** GitHub does not let an author approve their own pull request, so one
  required approval would block every merge while there is one maintainer.
  [`CODEOWNERS`](../.github/CODEOWNERS) is in place for the day a second reviewer exists.
- **Status checks.** `checks.yml` has path filters, and a required check that never starts
  leaves a pull request waiting forever. A change that touches only `.github/dependabot.yml`
  or `CODEOWNERS` matches no filter and would be unmergeable. Requiring checks safely needed
  one job that always runs, which is what P2.9 added.

### F2 — Dependabot coverage gaps

[`dependabot.yml`](../.github/dependabot.yml) now also watches:

- Terraform providers in the Azure modules, the Snowflake tree and the hybrid POC. The old
  comment said the Azure modules declared no `required_providers`; all twelve do now.
- The two npm manifests: `examples/hermes-dashboard/frontend` and `scripts/diagram-gif`.
- `tests/requirements.txt`, grouped with the service it mirrors.

**Declined at the time: a Docker entry.** The base images were bare `python:3.x-slim` tags,
which float on patch releases, so Dependabot would only have proposed minor bumps that have to
be refused. Pinning by digest was the real fix; P2.6 did that and added the entry with it.

### F3 — Published image

[`services/trace-eval-service/Dockerfile`](../services/trace-eval-service/Dockerfile) now runs
as uid 10001, and so do the `rag-langchain` and `starter-agent` example images.
[`publish-image.yml`](../.github/workflows/publish-image.yml) attaches an SBOM and a build
provenance attestation on push.

Checked on 2026-11-16 by building all five images in the tree. The service image answered
`/healthz` as uid 10001; `starter-agent` ran as `nobody`; `rag-langchain` built its index and
answered a query as uid 10001. `e2e-agent` and `edge-agent` were built and not changed.

### F4 — `uv.lock`

Deleted. It was three lines, declared `requires-python >=3.10` against a 3.9 floor, and locked
nothing, while the README called it the locked dev environment. Ruff is pinned in
`checks.yml` and the test dependencies in `tests/requirements.txt`.

### F5 — Decision record count

`ROADMAP.md` now says 4, and [`docs_counts.py`](../.github/scripts/docs_counts.py) checks the
number against `docs/DECISION-LOGS/`, so it cannot drift again.

### F6 — Stale audit

`REPOSITORY-DISCREPANCIES.md` carries a historical banner, the same treatment `REPO-AUDIT.md`
has, and the README no longer describes it as current.

### F7 — Release and changelog

[`CHANGELOG.md`](../CHANGELOG.md) covers `0.1.0` and `0.2.0`. `v0.2.0` is tagged from the
merge of this change, which also publishes the image, and both tags have a GitHub Release.

### F8 — Discussions

Enabled. The README's discussion prompts now have somewhere to go.

### F9 — The `rag-langchain` image did not build

Found while checking F3, and already broken on `main`. The Dockerfile used `python:3.11-slim`
and a Dependabot bump had moved the `numpy` pin to a version that needs 3.12, so
`pip install` failed. Nothing noticed, because `example-deps.yml` installs the pins on 3.12 and
no job builds the image. The Dockerfile now uses 3.12, and P2.7 added the job
that builds every image.

## Can be better

| ID | Item | Status |
| --- | --- | --- |
| B1 | README length: move the CI section out | Done |
| B2 | OWASP link pointed at the web Top Ten | Done |
| B3 | No pull request template, CODEOWNERS, or root `CLAUDE.md` | Done |
| B4 | Model defaults span generations | Done — verified and kept |
| B5 | GIF weight in git | Addressed by P2.4, which kept the GIFs and says why |
| B6 | External links are never checked | Done |
| B7 | Local branch clean-up | Done |

### B1 — README length

The CI section moved to [CI.md](CI.md); the README keeps a four-line summary. The count
checks that pointed at the README now point at `CI.md`.

### B4 — Model defaults

AWS and GCP default to `claude-opus-5`, Snowflake to `claude-sonnet-4-5`, Azure to `gpt-4o`
version `2024-11-20`. Both older defaults were checked against the vendors' documentation on
2026-11-16 and kept:

- **Snowflake.** `claude-sonnet-4-5` is listed for `AI_COMPLETE` and has no deprecation
  notice. Run `SHOW CORTEX BASE MODELS` in the target account before an apply, since the
  catalog differs by region.
- **Azure.** Microsoft's lifecycle page retires `gpt-4o` version `2024-11-20` on 2027-04-14
  and names `gpt-5.1` as the replacement. It works today and has an end date, which makes it
  P2.8 and not a change to make blind: the vendor choice is governed by
  [ADR 0002](DECISION-LOGS/0002-azure-openai-vs-claude.md).

The dates are recorded beside the allowlist in `tests/test_model_pins.py`, where the next
person to change a pin will read them.

### B6 — External links

[`external_links.py`](../.github/scripts/external_links.py) reports links that return 404 or
410, or whose host does not resolve. `external-links.yml` runs it weekly and opens an issue;
it never gates a pull request, which keeps the reason `linkcheck.py` excludes external URLs.
Its first run found two dead links in the README, both now fixed.

### B7 — Local branches

Local branches already merged into `main` were deleted with `git branch -d`, which refuses
anything unmerged. Remote branches were left alone.

## Phase 2 — make it adoptable

Done on 2026-11-16, except one item that is deferred because it needs a cloud account. The gap
this phase was aimed at was not correctness: nothing showed a tree had ever been accepted by a
cloud, state had nowhere safe to live, and the diagrams could only be seen as GIFs.

| ID | Item | Status |
| --- | --- | --- |
| P2.1 | Evidence of one real apply | **Deferred.** Workflow, environment and ADR are ready; running it needs a cloud account |
| P2.2 | Remote state bootstrap | Done |
| P2.3 | Azure execution-state recovery | Done |
| P2.4 | GitHub Pages for the interactive diagrams | Done |
| P2.5 | Release `v0.2.0` | Done under F7 |
| P2.6 | Pin container base images by digest | Done |
| P2.7 | Build the example images in CI | Done |
| P2.8 | Move Azure off `gpt-4o` before 2027-04-14 | Done |
| P2.9 | One always-run CI job, then require it on `main` | Done |

**What "done" means here.** Every change was checked with the tools CI runs: `terraform
validate` on the roots touched, `tflint`, `checkov`, `conftest`, and the test suites. **Nothing
was planned or applied against a real AWS, Azure, GCP or Snowflake account**, because no
credentials were available. The Terraform in P2.2, P2.3 and P2.8 is therefore validated and
not proven, which is the same standing as the rest of the trees and the reason P2.1 exists.

### P2.1 — Evidence of one real apply

[`plan.yml`](../.github/workflows/plan.yml) runs `terraform plan` on one AWS environment root,
by hand, through OIDC with a read-only role, and uploads the output.
[ADR 0005](DECISION-LOGS/0005-opt-in-plan-with-oidc.md) records why the "no plan in CI" rule
was narrowed: OIDC stores no secret, so the objection that a secret expires no longer holds,
while the objection that a check must not depend on an account still does. The workflow is
never a required check and never runs on a pull request. `apply` stays a human step.

**Deferred on 2026-11-17, by the maintainer's choice not to open a cloud account for it.**
Everything inside the repository is ready, so picking this up later is only the four steps
below; nothing needs rebuilding. For whoever picks it up: a plan creates nothing, and an OIDC
provider, an IAM role and the read-only calls a plan makes are not billed, so the expected cost
is zero, but the account itself needs a payment method on file.

While deferred, the repository makes no claim that any tree plans, and nothing else depends on
this item. ADR 0005's reopen condition — a year with the account never configured — is the
point at which to decide whether to keep `plan.yml` or remove it.

The steps, when it is picked up:

1. In a sandbox AWS account — one with nothing in it worth reading, since `ReadOnlyAccess`
   can read object contents — add GitHub as an OIDC identity provider.
2. Create a role with the AWS-managed `ReadOnlyAccess` policy, trusted only for the subject
   `repo:somesh-ghaturle@47133595/Agentic-AI-Systems@1320326483:environment:plan`. This
   repository emits GitHub's immutable subject claim, which includes the numeric owner and
   repository IDs. An earlier version of this step gave the short
   `repo:somesh-ghaturle/Agentic-AI-Systems:...` form, which would have been refused.
3. In the repository, set the variables `AWS_PLAN_ROLE_ARN` and `AWS_PLAN_REGION`. The `plan`
   environment already exists and only deploys from `main`, which is what stops a branch
   from reaching the role by editing the workflow.
4. Run the `plan` workflow from the Actions tab, on `main`.

Until that run exists the repository still cannot show that a tree plans. A plan is also not an
apply: quota and create-time limits only appear on apply, which remains out of scope for CI.

### P2.2 — Remote state bootstrap

`infra/terraform-aws/bootstrap/`, `infra/terraform-azure/bootstrap/` and
`infra/terraform-gcp/bootstrap/` each create the versioned, private bucket or storage account an
environment's backend block points at, and print that block filled in. Each is a root of its
own, applied once, so no environment root can destroy the store holding its own state. The
three are in the `validate` matrix, the `tflint` sweep and Dependabot.

- **AWS** — one S3 bucket: versioned, encrypted, public access blocked, TLS-only, 90 days of old
  versions. Locking uses the S3 backend's lock file, which needs Terraform 1.10 or newer; the
  environment sketches now say `use_lockfile` where they said `dynamodb_table`.
- **Azure** — a resource group, a storage account with blob versioning and soft delete on and
  shared keys off, the `tfstate` container, and a data role for whoever applies it.
- **GCP** — one bucket: versioned, uniform access, public access prevented, 30 generations kept.
- **Snowflake** — no bootstrap, because Snowflake offers nothing a backend can use. Its deploy
  guide says to use the bootstrap of whichever cloud hosts the account.

The environment roots still ship on local state; switching is pasting the printed block and
running `terraform init -migrate-state`. That is deliberate: a committed backend block names a
bucket that exists in one account only.

### P2.3 — Azure execution-state recovery

`modules/state` is now a Cosmos DB account with one container where it was a Storage Table.
Table Storage has no soft delete, no versioning and no point-in-time restore, so the old table
had no recovery path in any environment. Cosmos adds continuous backup: on in prod, off in dev
and staging, because it cannot be disabled once enabled.
[HOW-TO-RECOVER.md](HOW-TO-RECOVER.md) has the restore command.

The first version of this change used the Cosmos Table API, to keep the old data model. A
security review of the commit pointed out that it left account keys enabled on a publicly
reachable account. Keys can only be switched off on a NoSQL account, so the module uses the
NoSQL API and sets `local_authentication_enabled = false`. Nothing had written to the old
table, so there was no client to stay compatible with.

Four things worth knowing:

- **No handler reads or writes this container.** That was already true of the table. The Logic
  App keeps its own run state, and the store is wired to the tools by environment variable for
  the handlers a copier adds: `STATE_COSMOS_ENDPOINT`, `STATE_DATABASE` and `STATE_CONTAINER`
  replace `STATE_STORAGE_ACCOUNT` and `STATE_TABLE_NAME`. A tool that uses it needs a Cosmos
  data-plane role assignment, which nothing grants yet.
- **The approvals account still has keys enabled.** Its comment says the attribute that
  disables them was deprecated with no pinned replacement. The replacement is
  `local_authentication_enabled`, and it validates on the provider version this tree pins. It
  was not changed here: that account is the audit trail behind the write boundary, the
  handlers reach it with a managed identity while `.checkov.yaml` says a connection string is
  still in use, and the two need reconciling before a key is switched off. That is P3.6,
  now done.
- **The account is publicly reachable by default**, like the approvals account and for the
  same recorded reason: this tree has no private endpoints, and `.checkov.yaml` says so by
  name. `public_network_access_enabled = false` is an input; with keys off, identity is the
  control either way.
- **Zone redundancy was not carried over.** Prod's storage account was ZRS. Whether a
  serverless Cosmos account can be zone-redundant in a given region was not verified, so the
  module does not set it.
- **It is a replacement, not a migration.** Applying this to an environment that already has
  the old table destroys that table. Nothing in this tree wrote to it, so nothing is lost
  unless a copier's own handlers did.

The two diagrams that labelled the store were updated and re-rendered.

### P2.4 — GitHub Pages

[`pages.yml`](../.github/workflows/pages.yml) publishes the interactive viewers to
<https://somesh-ghaturle.github.io/Agentic-AI-Systems/>, with an index. Each of the 49 embedded
GIFs now has a link to its live viewer under it, `embed.py` adds that link for new diagrams,
and the repository homepage points at the site.

**Changed from the plan: the GIFs stay.** The plan said to remove all but two. Removing them
would not shrink the repository, since they remain in history, and it would cost the inline
picture a reader scrolling a document relies on. The growth that matters is future re-renders,
and those are now optional: a diagram can change on the site without a new GIF.

### P2.6 — Base images pinned by digest

All five Dockerfiles pin `python:3.x-slim` by digest, and Dependabot has a `docker` entry that
moves the digest. Minor and major Python bumps are ignored there, because the minor each image
names is a documented floor.

### P2.7 — Example images built in CI

`example-deps.yml` builds every Dockerfile and asserts the image does not run as root. This is
the check that would have caught F9.

### P2.8 — Azure model

The default moved from `gpt-4o` `2024-11-20` to `gpt-5.1` `2025-11-13`, the replacement Microsoft
names. This is an amendment to ADR 0002 and not a new record, because the vendor decision is
unchanged. The handler's call shape needed no change: it already sent `max_completion_tokens`
and no sampling parameters. Checked against Microsoft's documentation, not a live deployment;
the one thing not confirmed is whether the handler's default API version `2024-10-21` is
accepted for this model. ADR 0002's amendment says how to override it.

Found on the way: all three Azure `terraform.tfvars.example` files set
`MODEL_DEPLOYMENT = "gpt-4o"` on the `reason` tool. A per-tool value overrides the one the root
wires from the model module, the deployment is named `reasoning`, and a handler calling a
deployment that does not exist gets a 404. The override is removed. The same files also said
the tree had no handler source, which stopped being true when `src/` was added.

### P2.9 — The required check

[`gate.yml`](../.github/workflows/gate.yml) runs on every pull request, waits for every other
check on the commit, and fails unless all of them passed or were skipped. The `protect-main`
ruleset requires it. The other workflows keep their path filters, so nothing waits on a check
that never starts.

It runs from the copy of the workflow on `main`, not the one in the pull request, so a change
cannot rewrite the gate it is judged by. A security review of the first version prompted that
and two other hardenings: it fails on any conclusion it does not recognise, and it looks twice
before believing every check is done.

One limit remains. A pull request whose checks all take longer than a minute to *start* could
be passed before they appear. The double look narrows that window and does not close it.
Closing it means listing the checks each path is expected to trigger, which is a list that
would drift from the workflows it describes.

Verified after merge: `gate` ran on the next pull request (#79) and passed after the other
checks finished, and the ruleset was then changed to require it.

### Found after phase 2 — provider updates had been failing for two months

Checking the first runs after the merge turned up a Dependabot failure on the Terraform entry.
It was not new: every run since 2026-09-26 had failed with "Previous version was not provided
for: hashicorp/google", so no provider had been bumped in two months while the entry looked
configured. The first failure came right after the module-level lock files were deleted. A
module directory has a constraint and no lock file, and that is enough to make the whole
grouped update error.

The entry now lists only roots — every `envs/*` and the three bootstraps — which is where the
lock files are. Routine releases only change lock files, because every constraint is
`~> major.minor`. A new major still needs a human to move roots and modules together, and
`tfconstraints.py` blocks a half-done one. **Confirmed (checked 2026-11-30):** the last run
with module directories listed failed on 2026-11-17. The run after the change, the same day,
succeeded, and provider updates have arrived since (#82).

## Phase 3 — go deeper on the theme

| ID | Item | Why | Status |
| --- | --- | --- | --- |
| P3.1 | One trace schema across the trees | Lets `trace-eval` grade real traces from any deployed tree | Done |
| P3.2 | A larger evaluation set | Seven hand-written cases show a method, not a result | **Open.** Needs a model API key |
| P3.3 | Two-person approval | Strengthens the human gate for the highest-risk writes | **Open.** Signed off 2026-11-30; scheduled as batches B1 and B2 under [Order](#order) |
| P3.4 | Approval fatigue | A gate that is clicked through is not a gate | Done |
| P3.5 | Compliance mapping | Makes the evidence model usable in a regulated review | Done |
| P3.6 | Switch off account keys on the Azure approvals account | The audit trail should not have a key path nothing needs | Done |
| P3.7 | Migrating from one cloud to another | A team that changes cloud should not open a window where a write runs unapproved | **Open.** Scheduled as batch B4 under [Order](#order) |

**P3.1 — Trace schema.** Trace field names differ per tree today because each provider's
queries match different ones. Define one schema (the OpenTelemetry GenAI conventions are the
obvious starting point), add a thin per-tree export that maps onto it, and point
`trace_eval_service` at the result. This is the item that connects the examples to the
infrastructure.

*Done (2026-11-29).* The schema is the one trace-eval already grades: `trace_id`, `seq`,
`event`. Usage fields take OpenTelemetry GenAI names. The trees keep their own names, because
their alerts match them literally, and `examples/trace-eval/traceeval/export.py` maps each
tree onto the schema. `trace_eval_service` takes a `source` field and runs the export before
scoring. `tests/test_trace_export.py` drives each tree's real Tracer through it.

Connecting the two exposed two gaps in the trees, and both are fixed:

- **No claim-time event.** The executors record the approval only in `approval_resolved`,
  which is written after the write runs. Graded, every correct run failed
  `write_requires_prior_approval`: the approval looked like a receipt, not an authorization.
  All three executors now emit `approval_claimed` at the claim, before they invoke the write
  tool. A static test checks that order.
- **Only second-resolution timestamps.** A claim and its write routinely land in the same
  second. Every record now carries `ts_ms` as well. The field is additive, and no alert reads
  it.

trace-eval's terminal-state inference also had to change. It counted any trace with a
proposal as pending; a tree's approved run has both a proposal and a completion, so it now
counts as completed.

Broken on purpose, each was caught: a renamed GCP terminal event, `ts_ms` removed from Azure,
the AWS claim emit deleted, a run with no claim, a write tool mapped as a read, and a write in
one run vouching for an unapproved write in another. Tool access fails closed: only
named read tools are reads. Since 2026-11-30 each Tracer numbers its own records (`span`,
`n`). One handler's records keep their order through a same-millisecond tie, and a hole in
the numbering is a `trace_is_intact` error. Four breaks of that logic were each caught.
Still open: order between handlers relies on each host's clock, and losing a span's last
record, or a whole handler, goes unseen. Not run against a real deployment (see P2.1).

**P3.2 — Evaluation set.** Add an opt-in script that records traces from a real model and
scores them, kept out of CI because it needs a key. Keep the "no benchmark numbers" stance:
publish the cases and the method, not a score.

**P3.3 and P3.4 — The human side of the gate.** A second approver for writes above a declared
risk tier, enforced by the same store primitive that makes the claim single-use. Then an
example of what approval fatigue looks like in the trace — many approvals in a short window,
approvals faster than the proposal can be read — and how to detect it. Neither adds an
automatic approval path; both make the existing one harder to hollow out.

*P3.4 done (2026-11-29). P3.3 is still open: it changes `modules/approval` and needs
sign-off.* trace-eval has two new warnings. `approval_had_time_to_be_read` flags a claim
made under ten seconds after its proposal. It times the claim from the proposal with the
same fingerprint. `approval_bursts` reads many runs at once and flags one approver
claiming more than ten approvals in ten minutes. A reclaimed approval counts once, and
claims with no approver are skipped rather than pooled. All three executors now put the
approver's `user_id` on `approval_claimed`, and the export keeps `ts_ms`.
[`examples/trace-eval/fatigue.py`](../examples/trace-eval/fatigue.py) shows the pattern:
eighteen runs that all pass, with the afternoon's fourteen rubber stamps flagged both run by
run and as one burst. Broken on purpose, each was caught: the floor inverted, the
fingerprint match dropped, a reclaim double-counted, unknown approvers pooled, one finding
per claim instead of per burst, the limit off by one, the check unregistered, `ts_ms`
dropped by the export, and `approver` removed from the GCP executor. The thresholds are
starting points, not measurements. When P3.3 declares risk tiers, the floor should scale
with the tier. Not run against a real deployment (see P2.1).

**P3.5 — Compliance mapping.** Extend [COMPLIANCE.md](../COMPLIANCE.md) with a table from each
control to the EU AI Act human-oversight article and the NIST AI RMF function it supports, and
to the test in this tree that demonstrates it.

*Done (2026-11-30).* [COMPLIANCE.md](../COMPLIANCE.md) has a table of seven controls. Each
row names the EU AI Act provision it supports (Articles 12, 14 and 15) and the NIST AI RMF 1.0
subcategory (MAP 3.5, MEASURE 2.7 and 2.8, MANAGE 2.4 and 4.1). The wording was checked
against the article pages and NIST's AI RMF Core page. Each row also names the tests that
demonstrate the control. `TestComplianceMapPointsAtRealTests` fails if a named test does not
exist; it went red with one name misspelled. A gaps list says what is not demonstrated: a
second approver (P3.3), a system-wide stop, the overseer's competence, legal retention
periods, and organisational policy. Article 26(6)'s retention period is not quoted, because
its text could not be checked verbatim. "Supports", not "complies": whether Article 14
applies at all depends on whether the system is high-risk, which is a question about its use.

*Follow-up (2026-11-30).* The "no system-wide stop" gap is closed for writes. A record with the
id `WRITES_HALTED` in the approvals store makes every executor refuse to claim, so no write
tool runs. Deleting it resumes. This is the eighth row of the table, mapped to Art. 14(4)(e)
and MANAGE 2.4. `TestTheStopButton` in each tree's handler suite covers it. Three breaks per
tree were each caught: the check skipped, the halt record claimable as an approval, and the
halt untraced. The id is not `__halt__`, because Firestore reserves ids of that shape.
Halting reads, and trying the stop in a real account, are still open.

**P3.6 — Approvals account keys.** `modules/approval` leaves key-based authentication on,
with a comment saying the provider attribute was deprecated. `local_authentication_enabled`
is the replacement and `modules/state` already uses it. Before setting it: confirm every
caller uses a managed identity (`shared/cosmos_io.py` does), remove the stale connection-string
note and the two matching skips from `.checkov.yaml`, and run the Azure handler and boundary
suites. Small, but it touches the store behind the write boundary, so it gets its own change.

*Done (2026-11-26).* The only client is `shared/cosmos_io.py`, which uses the function app's
managed identity; nothing in the tree reads an account key or connection string. Both Cosmos
accounts now set `local_authentication_enabled = false` and
`access_key_metadata_writes_enabled = false`. The second setting removed the `CKV_AZURE_132`
skip. `CKV_AZURE_140` stays skipped, for a different reason: checkov 3.3.13 checks only
`local_authentication_disabled`, the deprecated attribute, so it fails accounts that are
configured correctly. The skip's comment now says that, and should be checked again when
the checkov pin is raised. The stale "Cosmos local auth" item is gone from the Azure
HOW-TO-DEPLOY. Because checkov cannot guard the setting, `TestNoCosmosKeys` in the Azure
boundary suite does. It went red with the approvals account's keys switched back on.
Not applied to a real account (see P2.1).

**P3.7 — Cloud-to-cloud migration.** Someone running one tree may decide to migrate to another,
say AWS to GCP. [MIGRATION-GUIDE.md](MIGRATION-GUIDE.md) covers retrofitting an existing
agent, not migrating between trees. The risk is the cutover: two stores, two sets of IAM, and
approvals that exist in one and not the other. Add a "Migrating between clouds" section that
gives:

- **A map of each lock across the trees.** For the approval store primitive, the tool IAM, the
  halt record and the trace fields, name the file that implements it in each tree. Snowflake
  is mapped too, but it has no handlers, so its column says so.
- **A cutover order that never leaves writes ungated.** Deploy the target tree, with
  `WRITES_HALTED` already set. Set `WRITES_HALTED` on the source. Let pending approvals expire
  instead of copying them, because an approval is bound to one store's single-use claim and a
  copied record could be claimed a second time. Check the target's boundary suite and stop
  button, then lift the halt on the target only. Decommission the source last.
- **What does not carry over.** Terraform state does not move between providers: the target
  is a fresh apply, done by a human. The audit trail stays in the source, which is kept for
  its retention period. trace-eval can grade both sides, because `export.py` already maps
  every tree onto one schema.
- **A check.** A test that each file named in the map exists, so the map cannot drift. Break
  it once with a renamed file and watch it go red.

Offline, and it does not change any tree. Not run against a real migration (see P2.1).

**Found while mapping traces for P3.1: Azure wiring (fixed, 2026-11-29).** Three function
apps served a different path from the URL their module published. The validator served
`/api/approval_validator` but was called at `/api/validate`. The executor served
`/api/approval_executor` but was called at `/api/execute`. The trace emitter served
`/api/emit_trace` but was called at `/api/trace`. The routes now match the URLs, which leaves
`modules/approval` untouched. Separately, the workflow's success record sent `cost_usd` and
`total_tokens` as top-level fields, and `emit_trace` dropped them, so the daily cost alert
had nothing to sum. That record now sends the model step's response under `decision`. Its
outcomes `approved` and `rejected_by_validator` became `success` and `rejected`; before, they
were stored as `other:`. `src/tests/test_wiring.py` checks all three seams. It failed five
ways against the old code. Not run against a real deployment (see P2.1).

**Declined: a Kubernetes or fifth-cloud tree.** It adds a tree to keep at parity without
teaching a property the existing four do not.

## Order

P3.1, P3.4, P3.5 and P3.6 are done, along with the stop button and per-handler trace
numbering. What is left runs as **scheduled batches, one every 15 days** (the 1st and 15th of
each month). A cloud task takes the first batch below that is not marked Done, does it on a
branch, and opens a **draft** PR. A human reviews and merges. The task never merges, never
applies, and never edits `modules/approval`, the tool IAM, `modules/security` or
`.github/workflows/`. Where a batch needs one of those changed, the PR carries the proposed
diff under **NEEDS HUMAN APPROVAL** for a person to make.

When a batch's PR merges, mark it Done in the table, with the PR number. If a batch is too big
for one reviewable PR, the task does a first slice, says what is left, and the batch stays open.

### Scheduled batches

| Batch | Run | Work | Status |
| --- | --- | --- | --- |
| B1 | 2026-12-01 | **P3.3, part 1: two-person approval in the handlers.** Add a risk tier to each proposal, taken from the tool's declared tier and stored on the approval record by the validator. A high-tier record needs approvals from two *different* approvers before the claim succeeds, enforced by the same store primitive that makes the claim single-use: a DynamoDB condition expression, a Cosmos ETag, a Firestore transaction. A second approval from the same approver is refused. Tests in each tree's handler suite, including the breaks. Any Terraform the tier needs (an app setting or variable in `modules/approval`) goes under NEEDS HUMAN APPROVAL | Open |
| B2 | 2026-12-15 | **P3.3, part 2, and the tier-aware fatigue floor.** Put the tier on `write.proposed` in the trace export. Scale `approval_had_time_to_be_read`'s floor by tier (item 6 of the 2026-11-30 review). Add the two-person row to COMPLIANCE.md (the Art. 14(5) pattern), and update the gaps list, THREAT-MODEL.md and the CHANGELOG | Open |
| B3 | 2027-01-01 | **Maintenance sweep.** Re-measure checkov from outside the repo root, compare it with the `.checkov.yaml` header, and drop skips that match nothing. Check whether the pinned checkov still misreads `CKV_AZURE_140`; if a newer release reads `local_authentication_enabled`, propose the pin bump under NEEDS HUMAN APPROVAL, since the pin lives in a workflow. Sweep docs for claims recent PRs made stale, the way PR #90 did | Open |
| B4 | 2027-01-15 | **P3.7: cloud-to-cloud migration.** Add the "Migrating between clouds" section to MIGRATION-GUIDE.md: the lock-by-lock map across the trees, the halt-first cutover order, what does not carry over, and the test that keeps the map's file paths real (with the break). No tree changes | Open |
| B5 | 2027-02-01 and every run after | **Recurring sweep.** The B3 checks, plus any new `ponytail:` comment or "Still open" note in this file that can now be closed offline. If nothing qualifies, open no PR and say why | Recurring |

### Not scheduled, because each needs something the task cannot have

- **P3.2**, a model API key, for an opt-in script kept out of CI.
- **P2.1**, a sandbox cloud account. Nothing in phase 3 waits on it.
- **Azure items that need a subscription**: globally unique names and private endpoints
  (Azure HOW-TO-DEPLOY, "Remaining work").
