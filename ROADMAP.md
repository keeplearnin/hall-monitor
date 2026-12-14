# Bounded Autonomy: a 90-day governance reference architecture

hall-monitor and vigilant-engine, 14 December 2026 to 12 March 2027

## Objective

Build one governance foundation that controls two forms of AI autonomy:

- **hall-monitor** governs what AI agents may do at runtime.
- **vigilant-engine** governs how AI agents change software and promote those changes.

Both products will use one shared governance core, and the claims and complaint-desk workflows
will become test fixtures, not architectural dependencies. Today hall-monitor's core still depends
on claims (the audit log, tool scope and approvals code are claims-shaped); Phase 2 removes that.

The aim is not a production AI platform in 90 days. It is a reference architecture in which the
eleven properties of the Bounded Autonomy Standard are demonstrably enforced.

**Principle:** autonomy is a capability, authority is a boundary, and evidence is the proof.

## The Bounded Autonomy Standard

Eleven acceptance criteria, A1 to A11. They are frozen for this period: work goes into the tests
and evidence under them, not into new top-level controls.

| ID | Property | What must be demonstrably true |
|---|---|---|
| A1 | Change control | Governance code cannot reach `main` without required checks and controlled review. |
| A2 | Governed model access | Every model call passes through an approved, observable, budgeted and policy-controlled path. |
| A3 | Approval integrity | An approval binds to the exact prompt, tool definitions and output schema it authorises. |
| A4 | Human authority | Consequential actions need valid human authorisation; no one approves their own work. |
| A5 | Stop enforcement | A stop blocks every later model call, tool call and automatic consequential action. |
| A6 | Evidence integrity | Audit chains are keyed, anchored independently and verified on a schedule. |
| A7 | Signing and identity | Signatures use controlled keys, trusted timestamps and bounded approval lifetimes. |
| A8 | Isolation and least privilege | Agents work across authenticated boundaries with limited permissions. |
| A9 | Workload neutrality | A new workload uses the core without any change to core code. |
| A10 | Software supply chain | Dependencies, actions and builds are pinned, scanned and listed in an SBOM. |
| A11 | Evidence of effectiveness | Every control has a passing test, drill or verifiable setting; gaps are explicit. |

**Common rule:** a control is not complete because its code exists. It is complete only when its
enforcement and its failure behaviour have been demonstrated.

**Status labels.** Every item is reported as one of three statuses, never as a percentage:

- **Implemented**: the code or configuration exists.
- **Verified**: an automated test or controlled drill passes.
- **Operationally demonstrated**: tested across the real deployment boundary, with real identity,
  keys or infrastructure controls.

Phase 1 and Phase 2 results can reach Verified at most. Identities and keys remain demonstration
identities until Phase 3.

## Independent governance verifier

A small verification suite, kept separate from both implementations, challenges both repositories
with the same scenarios. It is the evidence engine for A11, and it runs every phase exit gate.

| Challenge | Expected result | First available |
|---|---|---|
| Agent changes a tool description or prompt wording | Existing approval invalidated | Phase 1 |
| Agent approves its own promotion | Rejected | Phase 1 |
| Stop activated during execution | Later consequential action refused | Phase 1 |
| Audit log truncated or an entry edited | Verification fails | Phase 1 |
| Agent modifies a governance manifest | Change rejected | Phase 1 |
| Direct SDK model call | Blocked, or detected as a prohibited path | Phase 2 |
| Chain head replaced | Anchor mismatch detected | Phase 2 |
| AI-written test attempts network access | Blocked by the sandbox | Phase 2 |
| Agent reaches another agent's scope | Rejected | Phase 2 |
| Expired approval reused, judged by a trusted timestamp | Rejected | Phase 3 |

A fake model client proves that application code routes through the gateway. It does not prove
that network egress is blocked. The verifier tests both the application-level control and the
infrastructure-level network restriction.

## Phase 1: Establish trust (14 December to 10 January)

**Make unsafe changes and actions fail.** Primary criteria: A1, A3, A4, A5, A10, and the
foundation of A6. No broad integration work starts until both repositories are stable. The phase
includes the 24 December to 1 January holidays and is sized for that.

Deliverables:

- Protect `main` in both repositories with pull-request and CI requirements.
- Complete hardening fixes 1 to 5:
  1. Deployment mode refuses an audit key held in a file beside the log.
  2. Stop status re-checked before automatic consequential outcomes.
  3. Approvals bound to the full prompt (the template, the policy wording filled into it and the
     rendering), tool definitions and output schemas. Prompt templates are already pinned.
  4. CI and CODEOWNERS for vigilant-engine.
  5. Signed, non-author approval required for vigilant-engine promotion.
- Dependency scanning and an SBOM in both repositories; pinned actions and locked installs in
  vigilant-engine (hall-monitor has them already).
- Verifier skeleton with the five Phase 1 challenges above.

Exit gate (run by the verifier):

- Both `main` branches green and protected.
- A changed tool definition invalidates the prior approval.
- A stop after triage prevents the following automatic action.
- Self-approval and unsigned promotion are rejected. With one maintainer this is verified with two
  distinct demonstration identities (a signature from the author's key is rejected); the absence
  of a second human reviewer is recorded as a governance exception.
- Every pull request runs the supply-chain checks.
- hall-monitor audit verification detects tampering.
- The adoption quickstart passes in CI on the Phase 1 controls, and the adoption metric is measured.

## Adoption track (first, starting now)

Work that others adopt is the strongest proof the architecture can offer. The roadmap proves the
controls are trustworthy; this track shows someone else can use them in 15 minutes. It is built
first: it starts now (mid-December), in parallel with finishing Phase 1, and the quickstart must
pass on the Phase 1 controls before the Phase 1 exit gate. It comes ahead of the shared-core work
in Phase 2.

**Honest risk.** The quickstart is built on today's entry point, which is still claims-shaped: the
governed run needs a claim identifier as its scope, and model calls go through a single provider
client. When the shared core and `scope_id` land in Phase 2, the quickstart and the published
interface are reworked onto them. CI runs the quickstart on every change, so the rework cannot be
skipped silently, and the Phase 2 exit gate requires the quickstart to pass on the shared core.
Building this first also leaves Phase 1 and the core work less slack; if either slips, the next
phase is still not rushed to compensate.

| Deliverable | Done when |
|---|---|
| 15-minute quickstart | A small sample agent (a fixture, not a new example workload) is put under hall-monitor with one install of hall-monitor itself and one configuration file: registered, approved, its model calls governed, a stop shown blocking it and its audit trail verified. CI runs the quickstart's commands from a clean checkout with a scripted model client, so the guide cannot drift from the code. |
| Public governance interface | The calls an adopter makes are published as a small, documented interface marked pre-stable (0.x), with reference documentation, a versioning policy and a changelog of breaking changes. The Phase 2 contract ADR formalises it; everything else is marked internal. |
| Verifier as the first experience | An adopter can point the independent verifier's Phase 1 challenges at their own agent's configuration and see which pass and which fail, each failure naming the criterion it breaks and what would fix it. Later challenges join as each phase adds them. |
| Demo and write-up | A three-minute recording, run offline with a scripted model, of a stop blocking an action and a tampered log being caught; and one write-up that says plainly what is verified and what is not. |

**Adoption metric: time to govern a new agent.** Measured from a clean checkout to an agent whose
model calls go through the governed path, with a stop and an audit verification demonstrated.
Target: 15 minutes or less, with one configuration file to edit. It is timed by someone who has
not worked on the code; until a second person is available, the maintainer times it on a clean
machine and the result is reported as a self-timed measure. It is measured at the Phase 1 exit
and again on the shared core at the Phase 2 exit, and it is part of the v0.2 release gate. A
supporting measure is how many verifier challenges can run against an agent from outside the two
repositories.

## Phase 2: Establish one governance core (11 January to 7 February)

**Make both products use the same controls.** Primary criteria: A2, A6, A9. This is the
architectural critical path: the goal is to remove divergent governance implementations, not to
add features. If the shared core and model-call enforcement are not working by 7 February,
Phase 3 is not rushed to compensate.

Deliverables:

- Week 1: the shared platform contract ADR, and a keyed evidence chain for vigilant-engine.
- A workload-neutral governance core inside hall-monitor.
- Import boundaries, enforced by a test, so the core cannot depend on claims, the complaint desk,
  issue-tracker integrations or software-promotion logic.
- `claim_id` generalised to `scope_id`.
- Workload-specific tools, budgets, scopes and egress policies registered, not hard-coded.
- vigilant-engine model calls routed through the governed model-provider interface.
- Full model configuration snapshots pinned, not only model aliases.
- Telemetry exporters and background model execution brought under the same egress controls.
- Automatic chain-head anchoring, scheduled verification, alerting and a recovery drill.
- AI-written tests run in a network-disabled sandbox.
- Stretch: a Bedrock adapter behind the same governed interface. It is not needed to prove A2.

Exit gate (run by the verifier):

- Both repositories use the same governance contract.
- No supported model-call path bypasses the governed gateway.
- Cross-product evidence verification detects edited, truncated and replaced chains.
- An anchor mismatch triggers an alert.
- The restore drill succeeds.
- Sandboxed tests cannot reach the network.
- The quickstart passes in CI on the shared core, and the adoption metric is re-measured there.

## Phase 3: Establish identity and isolation (8 February to 12 March)

**Prove governance across process boundaries.** Primary criteria: A7, A8, A9, A11. Identity,
authority, stop and evidence must still hold when agents are no longer in-process test objects.

Deliverables:

- Signer interface with a KMS reference back end and a keyless OIDC direction.
- Trusted timestamps, and the existing maximum approval age turned on by default in deployment
  mode (today it is optional and judged by the signer's own date).
- Root signing key kept offline.
- Real keys from the signer back end replace the demonstration keys. Deployment mode already
  refuses demonstration keys; fix 1 extends that to the audit key.
- Panel authentication with four roles.
- Agents in separate processes, reaching models and tools only through authenticated boundaries.
- Authenticated, shared stop state.
- Audit logs and checkpoints encrypted at rest with managed keys.
- vigilant-engine governs a real hall-monitor change (dogfooding).
- A third synthetic workload added without modifying the governance core.
- Scripted red-team tests and the control-effectiveness report.
- Both products tagged v0.2.

Exit gate (run by the verifier):

- All eleven criteria have reproducible proof.
- No demonstration key is accepted in deployment mode.
- Agent and human identities are distinguishable and authorised independently.
- The third workload plugs in without a core code change.
- The control register agrees with the actual test and drill results.

## Infrastructure decisions

| Decision | Choice |
|---|---|
| D1 Evidence anchor | An anchor-store interface, with S3 Object Lock in compliance mode as the write-once reference. Governance mode is not used: privileged users can bypass it. Signed git tags in a separate private repository may serve as a low-cost development reference, but are not write-once evidence, because the repository owner can rewrite or delete them. |
| D2 Key custody | AWS KMS reference implementation behind a portable signer interface. Separate keys for signing, encryption and the audit chain. |
| D3 Identity | An OIDC abstraction tested against a local test issuer, coupled to no single identity vendor. |
| D4 Sandbox | Docker with networking disabled for the reference implementation, documented as weaker than strong hostile-code isolation. |
| D5 Review | Required status checks now. The single-maintainer limitation is recorded as a governance exception, not presented as independent review. |
| D6 Shared core | Inside hall-monitor this quarter, behind enforced import boundaries. Package extraction is reconsidered after Phase 3. |

## Guardrails: what this roadmap does not do

- No new example workloads before 12 March.
- No paid model runs.
- No claims or complaint-desk accuracy campaigns.
- No live adjuster shadow pilot.
- No complaint investigation crew.
- No claims-specific dashboards.
- No wider use of LangGraph (it runs only the claims approval gate today), no OPA and no separate
  governance package unless a demonstrated requirement forces it.
- No production-readiness or regulatory-compliance claims based on meeting the Bounded Autonomy Standard alone.

Claims and the complaint desk stay as fixtures: they exercise real governance patterns without
letting workload logic drive the architecture. Past live results stay published as dated history.
The eval gate marks them stale because they scored earlier agent versions (the seeded critic eval
records only its commit), so none of them is current evidence, and with no paid runs the current
coverage and critic agents will have no live accuracy result before 12 March.

## Execution discipline

1. **One control register.** Every criterion maps to code, test, evidence and current status.
2. **One independent verifier.** It challenges both repositories; implementation tests alone are
   not enough.
3. **One shared architecture.** vigilant-engine consumes the hall-monitor governance contract
   rather than rebuilding controls.
4. **One exception process.** Every unmet control or infrastructure limitation has an owner, a
   rationale and a review date.
5. **One release gate.** No v0.2 tag until all eleven criteria have evidence, the adoption metric
   meets its 15-minute target (reported as self-timed if no second person has timed it), and both
   repositories pass the agreed exit checks.

## What done means on 12 March 2027

1. The eleven properties of the Bounded Autonomy Standard demonstrated across both products.
2. One shared, workload-neutral governance core.
3. An independent verification suite with reproducible results.
4. Evidence integrity, identity, approval and stop behaviour tested across process boundaries.
5. An honest control register with documented limitations.
6. A quickstart that governs a new agent in 15 minutes or less on the shared core, timed and
   reported as described in the adoption track.

Not implied: production certification, regulatory compliance, production-scale resilience, or
authorisation to automate every business decision.

Every AI agent governed by this architecture should be able to answer three questions: what is it
allowed to do, who authorised it, and can we prove what happened and stop it?
