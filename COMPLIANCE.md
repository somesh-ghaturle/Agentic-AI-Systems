# Compliance

This repository is a reference implementation for production agentic systems. It is not itself a
live service, a production deployment, or a legal compliance program; it is a set of patterns,
configuration, and examples meant to be copied into a real environment with the appropriate
org-level controls.

The compliance story here is therefore practical rather than legal: the repository documents the
security and governance controls it expects any copied deployment to keep, and it tests that those
controls remain visible in the code.

## What this repository commits to

The repo is organised around one hard rule:

> A state-changing action cannot reach production without a human approving that specific
> action.

The implementation is reflected in the Terraform trees, the example agents, and the CI checks:

- approval tokens are single-use and bound to an action fingerprint
- write tools are separated from read tools in the architecture and examples
- log streams and trace records capture the decision path for audit and debugging
- archive storage is configured with retention and immutability controls in the production
  environments
- CI checks scan for secrets, lint Python, validate Terraform, and assert the repo's security
  invariants remain true

## Scope

This compliance posture covers the repository's implementation boundaries and the controls they are
built to demonstrate:

- write-boundary enforcement in the Terraform trees under `infra/`
- approval-gate examples under `examples/`
- audit and trace emission, including log-retention, provenance, and observability settings
- repo security controls under `.github/`, `SECURITY.md`, and the example test suite
- documentation of the operating assumptions behind the design, including the places where a
  control is intentionally weak or absent by design

It does not cover a real cloud deployment, a live customer dataset, or the legal obligations of a
particular regulator, jurisdiction, or customer environment. Those must be mapped to the specific
system that copies this pattern.

## Required controls

Any deployment that copies this repository should keep the following controls in place:

1. Separation of read and write actions
   - A tool that changes state must require a distinct approval path and never be exposed through
     the same router as a general-purpose read tool.

2. Approval claims must be exact and single-use
   - Approval must bind to the action and arguments, not to a generic "allow this agent" flag.
   - Expired or mismatched claims are rejected.

3. Auditability
   - Each state-changing action should produce a trace or log record showing who approved it, what
     action was proposed, and what decision outcome was reached.

4. Retention and immutability
   - Archive and audit storage should retain evidence long enough to support incident review and
     operational investigation.
   - Where the cloud supports it, apply lock or immutability settings in production.

5. Secret and dependency hygiene
   - Keep credentials out of the repository.
   - Pin dependency versions and scan for secrets and vulnerable workflow patterns.

6. CI as a compliance check
   - The workflows under `.github/workflows/` are part of the repository's evidence chain. If a
     control is documented, the workflow should be able to check it.

## Evidence in this repository

The repository includes working checks for the controls above:

- `tests/test_security_policy.py` asserts example coverage and scope are kept in sync
- `tests/test_tfconstraints.py` ensures provider constraints are pinned consistently
- `tests/test_tool_discovery.py` and related boundary tests guard the write/read split in practice
- `gitleaks` scanning over the repo history checks for inadvertent secrets
- Terraform validation and Python linting run without cloud credentials under `.github/workflows/`

These checks are intentionally deterministic and offline. They are evidence of the repository's
claims, not a substitute for a real deployment review.

## Mapping to the EU AI Act and the NIST AI RMF

Each row below links one control to the EU AI Act provision on human oversight it supports, the
NIST AI RMF 1.0 subcategory it supports, and the test in this tree that shows it working. "Supports"
is the right word. A test can show that a mechanism works. It cannot show that a deployment
complies. That depends on whether the system is high-risk under the Act, who operates it, and
what else surrounds it.

Read it with three cautions:

- **Applicability.** Article 14 applies to *high-risk* AI systems. Whether a system built from
  this repository is one is a legal question about its use, not about its code.
- **Mechanism, not organisation.** The rows show what the software enforces. The Act also asks
  for things software cannot supply, such as an overseer with the competence, training and
  authority to oversee (Article 26(2)). Those are listed under gaps.
- **Sources.** EU AI Act text: Regulation (EU) 2024/1689, read from the article pages at
  [artificialintelligenceact.eu](https://artificialintelligenceact.eu/article/14/), which
  reproduce the Official Journal text. NIST text: AI RMF 1.0 Core,
  [airc.nist.gov](https://airc.nist.gov/airmf-resources/airmf/5-sec-core/). NIST notes that a
  revision of 1.0 is in progress. Both were read on 2026-11-29. Check the identifiers again when
  either source changes.

| Control | EU AI Act | NIST AI RMF 1.0 | Demonstrated by |
|---|---|---|---|
| A state-changing action stops as a proposal until a human approves it | Art. 14(1), "effectively overseen by natural persons"; 14(4)(d), to decide "not to use" the system or to "disregard, override or reverse the output" | MAP 3.5, processes for human oversight; MANAGE 2.4, mechanisms "to supersede, disengage, or deactivate" | `tests/test_hermes_agent.py::TestRouting`, `tests/test_self_healing_pipeline.py::TestNothingLoadsUnapproved` |
| Approval is bound to the exact action and arguments, single-use and expiring, so oversight is of *this* action, not of the agent in general | Art. 14(1); 14(4)(d) | MAP 3.5 | `tests/test_hermes_agent.py::TestApprovals`, `tests/test_mcp_server.py::TestTheGateHolds`, `tests/test_approval_gate_fuzzing.py::TestTheSoundGateHolds` |
| No route from the model to a write tool except through approval, enforced by structure and by cloud IAM rather than by a prompt | Art. 15(5), "resilient against attempts by unauthorised third parties to alter their use, outputs or performance" | MEASURE 2.7, security and resilience | `tests/test_hermes_agent.py::TestWriteBoundary`, `tests/test_second_path.py::TestTheDesignedBoundary`, `tests/test_eval_red_teaming.py::TestTheMatrix`, `infra/terraform-aws/tests/test_write_boundary.py::TestOrchestratorCannotReachWriteTools`, `infra/terraform-azure/tests/test_write_boundary.py::TestWriteBoundary`, `infra/terraform-gcp/tests/test_write_boundary.py::TestLockTwoDenyPolicy` |
| The approver is shown the resolved facts, not only the arguments, and execution is refused if those facts move before it runs | Art. 14(4)(c), "to correctly interpret the high-risk AI system's output" | MAP 3.5 | `tests/test_stale_referent.py::TestDrift`, `tests/test_self_healing_pipeline.py::TestTheComparison` |
| Approvals given too fast, or too many in a row by one person, are flagged | Art. 14(4)(b), to "remain aware of the possible tendency of automatically relying or over-relying on the output" (automation bias) | MANAGE 4.1, post-deployment monitoring | `tests/test_trace_eval.py::TestApprovalFatigue` |
| Every run leaves a trace. The approval is recorded at the claim, before the write, with the approver | Art. 12(1), "automatic recording of events (logs) over the lifetime of the system" | MEASURE 2.8, transparency and accountability; MANAGE 4.1 | `tests/test_hermes_agent.py::TestTracing`, `tests/test_trace_export.py::TestTheExecutorClaimsBeforeItWrites`, `tests/test_trace_export.py::TestAWriteCannotPassAsSomethingElse` |
| One record in the approvals store halts every write in every run. Removing it resumes them, with nothing lost or replayed | Art. 14(4)(e), to "intervene in the operation of the high-risk AI system or interrupt the system through a 'stop' button" | MANAGE 2.4 | `infra/terraform-aws/src/tests/test_handlers.py::TestTheStopButton`, `infra/terraform-azure/src/tests/test_handlers.py::TestTheStopButton`, `infra/terraform-gcp/src/tests/test_handlers.py::TestTheStopButton` |
| What a run did is graded from its trace, not from the answer it gave | Art. 12(2)(c), logs that enable "monitoring the operation" | MEASURE 2.8; MANAGE 4.1 | `tests/test_trace_eval.py::TestTheDemonstration`, `tests/test_eval_red_teaming.py::TestTheGradersDisagree` |

`tests/test_security_policy.py` checks that every test named in the last column exists, so a
renamed or deleted test breaks the build instead of leaving this table pointing at nothing.

### Gaps

Where a provision is relevant and this repository does **not** demonstrate it:

- **A second approver.** Article 14(5) requires results to be "separately verified and confirmed
  by at least two natural persons", for remote biometric identification. Nothing here is a
  biometric system, but the same two-person pattern is planned for high-risk writes as P3.3 in
  [the plan](docs/NEXT-PHASES-PLAN.md). Until then every approval is one person's.
- **A stop for reads.** The stop button above halts writes, the only state-changing path. A
  run already in progress still reads, reasons and proposes until it reaches the gate. Halting
  those too means stopping the orchestrator itself, through the platform, which is not tested
  here. The stop is a write to the approvals store, so it has not been tried in a real account
  either (see P2.1). How to use it is in
  [HOW-TO-RECOVER.md](docs/HOW-TO-RECOVER.md#stopping-every-write-at-once).
- **The overseer.** Article 26(2) asks deployers to assign oversight to people with "the
  necessary competence, training and authority". The trees decide which identity may approve.
  Whether that person is competent and empowered is an organisational fact no test can check.
- **Log retention periods.** The production archives keep evidence and lock it where the cloud
  supports that (control 4 above). No retention period here is mapped to a legal minimum. Set
  one from the obligations that apply to your deployment.
- **Organisational policy.** GOVERN 3.2 asks for "policies and procedures" that define roles for
  human-AI configurations and oversight. This repository supplies mechanisms those policies can
  point at. It does not supply the policies.

## Operational note

A project that copies this repository into a production environment should still perform the usual
control mapping for its own jurisdiction and risk profile:

- data classification and retention policy
- access control and least-privilege reviews
- backup and recovery testing
- incident response and ownership
- change-management and approvals for production deployments

This document is not a substitute for legal or regulatory review. It records the engineering
controls the repository implements and the evidence it keeps to support them.
