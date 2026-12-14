# Bounded Autonomy: a four-week governance reference architecture

hall-monitor and vigilant-engine, 14 December 2026 to 10 January 2027

> Our goal is not merely to build a trustworthy governance system. It is to make trustworthy agent
> governance practical enough that another engineering team can adopt, verify, and understand it
> in an afternoon.

**North-star test.** Every release is judged by one question: can an engineering team that has
never seen this code adopt it, verify it and understand it in an afternoon?

- **Adopt:** govern their own agent from a clean checkout (the 15-minute quickstart).
- **Verify:** run the independent verifier against that agent and see which controls pass.
- **Understand:** follow the demo and the release notes, which say plainly what is verified and
  what is not.

A release that adds a control but makes that afternoon longer has not finished.

## Objective

Ship governance for AI agents that a team can adopt, see working and trust, one release at a
time. Two products share the work:

- **hall-monitor** governs what AI agents may do at runtime.
- **vigilant-engine** governs how AI agents change software and promote those changes.

The roadmap is a sequence of five releases. Each one is built for a named adopter and a job they
need done, ships something they can run, and ends in a demo moment and an exit check. Underneath,
every release advances the Bounded Autonomy Standard, so the order is set by what an adopter can
use next, and the proof is set by the standard.

The claims and complaint-desk workflows are examples, not the product. Today hall-monitor's core
still depends on claims (the governed run takes a claim identifier as its scope, and the audit
log, tool scope and approvals code are claims-shaped); R4 removes that. The aim is not a
production AI platform in four weeks. It is a reference architecture in which the eleven properties
of the standard are demonstrably enforced.

**Principle:** autonomy is a capability, authority is a boundary, and evidence is the proof.

## How every release ships

- **For someone.** A named adopter, the job they are hiring the release for, and what they can do
  afterwards that they could not do before.
- **Runnable.** A tagged release in the repositories it touches, with release notes, a quickstart
  or guide whose commands CI runs from a clean checkout, and nothing that needs a paid model run:
  demos use a scripted model client offline.
- **Showable.** One demo moment, recorded in three minutes or less, that a CIO or a risk lead can
  follow without reading code.
- **Honest.** Release notes give each item's status (Implemented, Verified or Operationally
  demonstrated) and name what is not covered.
- **Afternoon-tested.** The release still passes the north-star test.
- **Gated.** An exit check run by the independent verifier. If a release slips, the next release
  loses scope; the exit check does not.

**Adoption metric: time to govern a new agent.** Measured from a clean checkout to an agent whose
model calls go through the governed path, with a stop and an audit verification demonstrated.
Target: 15 minutes or less, with one configuration file to edit. It is timed by someone who has
not worked on the code; until a second person is available, the maintainer times it on a clean
machine and the result is reported as a self-timed measure. It is measured at every release and
is part of the v0.2 release gate. A supporting measure is how many verifier challenges can run
against an agent from outside the two repositories.

## The five releases

| Release | Dates | For | Promise |
|---|---|---|---|
| R1 | Week 1: 14 to 20 December | Platform engineer piloting a first agent | Govern your first agent in 15 minutes |
| R2 | Week 2: 21 to 27 December | Risk, compliance or internal audit lead | Prove the controls work |
| R3 | Week 3: 28 December to 3 January | Engineering lead adopting AI coding agents | Govern AI code changes |
| R4 | Week 4: 4 to 10 January | Enterprise architect | Bring your own model and agent framework |
| R5 | Week 4: 4 to 10 January | CISO or CIO | Enterprise-ready trust (v0.2) |

## Where it stands (14 December 2026)

**Most of R1's work is on `main` in both repositories; R1 is not released.** What is there:

- hall-monitor's 15-minute quickstart (`docs/adoption/quickstart.md`) on the adoption interface
  (`hall_monitor.adopt`, ADR 0048), with a stop that reaches the step that acts on an agent's
  answer (`Governance.before_action`, ADR 0049). CI runs the quickstart's command-line steps
  offline against the shipped example configuration (`tests/test_adopt.py`); the page itself is not
  run from a clean checkout (the install, step 5's snippet and step 8 are not), and the timing run
  found two places it had drifted.
- A first timing record (hall-monitor's `docs/adoption/timing.md`): a scripted run of steps 1 to 7
  took 33 seconds of command time, including the install, with the live model call and step 6's CI
  check skipped. It is machine time, not a person's: reading the page and writing the agent and its
  configuration are not in it. Step 8, the verifier pointed at the quickstart's agent, took a
  further 52 seconds and reported 5 PASS.
- The afternoon packet (hall-monitor's `docs/adoption/README.md`), linked from the top of
  hall-monitor's README: one page that says what to adopt, verify and read, and what is not
  covered.

Not yet done for R1: no release is tagged; the three-minute demo is not recorded; nobody but the
script has timed the quickstart (the next row should be a person, ideally from outside the
project); and how the claim and earlier answers are rendered into a request (`render_claim`,
`render_feedback`) is not bound by the approval.

**Part of R2's first promise is in place.** The verifier's adoption probes (`python -m
verifier.adopt`) run against an agent governed through `hall_monitor.adopt` from outside both
repositories, so a risk lead can point the verifier at their own agent: five challenges covering
changed instructions (A3), an owner-only approval (A4), a stop and a deleted stop (A5) and an
edited audit entry (A6), on a throwaway copy with demonstration keys. Each result names its
criterion, not yet what would fix it, and the verifier runs from a clone of its repository, not as
a package. The verifier also probes the claims workflow's stop after triage, records the review
count main requires (0), and turns a run into a control report (`python -m verifier.report`). The
rest of R2 is still to do: a report generated from the control register, and the exception process.

**The architect review's six items are done:** (1) the register, ADRs and this roadmap state the
ruleset `main` enforces and its limits; (2) the verifier's adoption probes; (3) the probe of the
claims workflow's stop after triage, using the existing mechanism; (4) approvals bind the coverage
and critic agents' system prompt with the policy wording filled in (`render_claim` and
`render_feedback` were left open by that item); (5) the quickstart timed; (6) the afternoon packet.
Item 5 is done only as machine time: no person, not even the maintainer, has timed the quickstart
yet. The review's rule 7 held while they were open: no shared-core extraction, no rename of
`claim_id` and no second provider until items 2 to 5 were done. They are, with item 5 as machine
time only, so the next step is the one spike that rule allowed: vigilant-engine calling
`Governance.run`, behind a flag, to test the adoption interface as the contract R4's shared core
implements.

**Still open:**

- The decisions due 20 December (below): the AWS account, the identity provider, holiday capacity
  and a second person.
- The verifier repository's settings: its default branch is still an older working branch, not
  `main`, so its scheduled daily run uses that branch's code, which has none of the probes added
  since (adoption, mid-run stop, stop after triage, review count) and no control report (all of
  them run on every change to the verifier's `main` and on demand); and it has no ruleset on
  `main`.

## Four weeks: what it takes

The five releases fit four weeks only as weekly releases, with R4 and R5 sharing the last week:
R1 in week 1, R2 in week 2, R3 in week 3, and R4 and R5 in week 4, with v0.2 tagged on 10
January if its release gate passes.

**Honest risks.**

- Weeks 2 and 3 include the 24 December to 1 January holidays. The plan assumes work continues
  through them; if it does not, R4 and R5 move past 10 January. The exit checks do not shrink.
- Week 4 carries both the shared core (R4, the architectural critical path) and enterprise trust
  (R5). If the week runs short, R5 ships against local backends or slips, and v0.2 is not tagged
  until the release gate passes.
- One maintainer: independent review stays a recorded exception, and the adoption metric stays
  self-timed, unless a second person joins.
- No paid model runs: the second-provider demo in R4 uses a scripted client; a live call to the
  second provider is out of scope.

**Decisions needed in week 1 (by 20 December).** Without them, R5 is built against interfaces
with local test backends and reaches Verified, not Operationally demonstrated.

| Decision | What it unlocks | If not decided by 20 December |
|---|---|---|
| Cloud account for key custody and evidence anchoring (D1, D2): an AWS account and region with KMS, and an S3 bucket with Object Lock in compliance mode | Real signing keys and write-once anchoring in R5 | A local software signer and a local S3-compatible store with object lock stand in, labelled as such |
| Identity provider for panel sign-in (D3): which OIDC provider, with a development tenant | Panel sign-in with four roles against a real provider in R5 | A local OIDC test issuer |
| Holiday capacity: whether work continues from 24 December to 1 January | Holding 10 January | R4 and R5 move past 10 January |
| A second person: a second release approver for the demos, and someone to time the quickstart | Non-author approval shown with two people; independently timed metric | Two demonstration identities and a self-timed metric, recorded as exceptions |

Compliance-mode retention cannot be shortened or removed by anyone, including the account's root
user, so the anchoring bucket uses a short retention period until the design is settled.


### R1: Govern your first agent in 15 minutes (week 1: 14 to 20 December)

**For:** a platform or ML engineer at a regulated firm who has an agent heading for a pilot and no
time for a governance project. **Job:** put real guardrails on that agent today, without
rewriting it.

**After R1 they can:** register a small agent with one configuration file, approve it with
signed approvals that bind its prompt, tool definitions and output schema, run it with its model
calls on the governed path, stop it with one command, and verify that its audit trail has not
been edited.

What ships:

- The 15-minute quickstart: a small sample agent (a fixture, not a new example workload) put under
  hall-monitor with one install and one configuration file. CI runs its commands from a clean
  checkout with a scripted model client, so the guide cannot drift from the code.
- The adopter-facing calls published as a small, documented, pre-stable (0.x) interface, with a
  versioning policy and a changelog of breaking changes.
- The trust layer under it, most of it merged as of 14 December: the audit key refused beside the
  log in deployment mode, the stop re-checked before automatic outcomes, approvals bound to tool
  definitions and output schemas, and dependency scanning with an SBOM in both repositories.
  Since 14 December, `main` in both repositories requires a pull request and the two named checks
  ("Lint and tests", "Dependency scan and SBOM") and blocks deletion and force pushes; it requires
  zero approving reviews, there is one maintainer, CODEOWNERS still does not bind, and the owner
  can edit the ruleset in GitHub (the verifier records the review count, so requiring one is a
  deliberate change). Approvals now bind the coverage and critic agents' system prompt with the
  policy wording filled in. Still to do in R1: how the claim and earlier answers are rendered
  into the request (`render_claim`, `render_feedback`) is not yet bound by the approval.
- The verifier skeleton with the four R1 challenges (it now has more; see "Where it stands").

**Demo moment:** an agent is governed from a clean checkout in under 15 minutes; its owner stops
it and its next action is refused; one byte of its audit log is changed and verification fails.

**Standard advanced:** A1, A3, A5, A10, and the foundation of A6.

**Honest limits:** the quickstart runs on today's claims-shaped entry point (it takes a claim
identifier as its scope and one model provider client), so it is reworked onto the shared core
in R4. Keys and identities are public demonstration keys. The panel has no sign-in.

**Exit check (verifier):** both `main` branches green and protected; the quickstart passes in CI
and the adoption metric is measured; a changed tool definition invalidates the prior approval; a
stop after triage prevents the following automatic action; an unapproved change to a governance
manifest is refused; every pull request runs the supply-chain checks; audit verification detects
tampering.

### R2: Prove the controls work (week 2: 21 to 27 December)

**For:** a risk, compliance, model-risk or internal-audit lead who has to sign off an agent.
**Job:** see evidence that the controls work, not a slide that says they exist.

**After R2 they can:** point the independent verifier at their own agent's configuration and get
a pass or fail for each challenge, each failure naming the criterion it breaks and what would fix
it; and generate a control report from the control register that agrees with the latest test and
drill results.

What ships:

- The verifier packaged so an adopter can run it against an agent outside the two repositories.
- A control-effectiveness report, generated from the register, giving every control its status
  label and its evidence, with gaps and exceptions listed.
- The governance exception process: every unmet control has an owner, a rationale and a review
  date, and the single-maintainer review limit is recorded as one of them.

**Demo moment:** the verifier runs against the quickstart agent and passes; a tool description is
changed and the verifier shows the approval invalidated, with the criterion and the fix.

**Standard advanced:** A11, and A4 evidence for hall-monitor's approvals.

**Honest limits:** results reach Verified at most. The report shows the mechanisms with a
scripted model; it is not evidence about a live model's accuracy.

**Exit check (verifier):** the verifier runs from outside both repositories; the report agrees
with the test and drill results; a deliberately broken control is reported as failing.

### R3: Govern AI code changes (week 3: 28 December to 3 January)

**For:** an engineering lead whose teams are adopting AI coding agents. **Job:** let agents
change code without letting them get around change control.

**After R3 they can:** run vigilant-engine on an existing repository and pull-request flow,
where AI-written changes are tested in a network-disabled sandbox and promoted only after a
signed approval from a person who took no part in the run, with every model call and every step
on a keyed evidence chain.

Today vigilant-engine already requires a signed release approval from a listed approver who took
no part in the run, but it promotes to a local `prod` branch in a repository it created, its
model calls (to either of its two providers) do not go through hall-monitor, and its evidence log is
keyed only when a key is set, required only in deployment mode, and not anchored.

What ships:

- vigilant-engine working against an existing repository and its pull requests, shown on a real
  hall-monitor change (dogfooding).
- vigilant-engine model calls routed through the governed model-call path, using a scope-neutral
  entry point (`scope_id` in place of the claim identifier) that R4 builds the shared core on.
- The vigilant-engine evidence key required by default, not only in deployment mode.
- AI-written tests run in a network-disabled sandbox.
- The platform contract ADR: the calls both products make to the governance core.

**Demo moment:** an AI agent opens a pull request on hall-monitor; it tries to approve its own
promotion and is refused; a different person signs and it is promoted; a test it wrote tries to
reach the network and is blocked.

**Standard advanced:** A4 for software changes, A2 for vigilant-engine, A6 for vigilant-engine,
and the sandbox part of A8.

**Honest limits:** the shared core is not yet workload-neutral; the sandbox is Docker with
networking disabled, which is weaker than strong hostile-code isolation; approvers use
demonstration keys.

**Exit check (verifier):** self-approval and unsigned promotion are rejected (with one
maintainer, verified with two distinct demonstration identities and recorded as an exception);
sandboxed tests cannot reach the network; vigilant-engine evidence verification detects edited
and truncated chains; no vigilant-engine model call bypasses the governed path.

### R4: Bring your own model and agent framework (week 4: 4 to 10 January)

**For:** an enterprise architect who has a model provider and an agent framework already.
**Job:** fit governance into the existing stack without rewriting agents.

**After R4 they can:** choose a supported model provider by configuration, run agents in their
own processes and still have stop, approval and audit hold, and add a workload without changing
core code.

What ships:

- A workload-neutral governance core inside hall-monitor, with import boundaries enforced by a
  test so it cannot depend on claims, the complaint desk, issue-tracker integrations or
  software-promotion logic; workload tools, budgets, scopes and egress policies registered, not
  hard-coded.
- A provider adapter interface with a second provider (Amazon Bedrock) behind the same governed
  path. vigilant-engine can already call Bedrock directly; R4 brings that under governance.
- A service mode so agents in separate processes reach models and tools only through
  authenticated boundaries, with a shared, authenticated stop state.
- Full model configuration snapshots pinned, and telemetry exporters and background model
  execution under the same egress controls.
- A third synthetic workload added without a core code change.
- The quickstart and the public interface moved onto the shared core.

**Demo moment:** the same governed agent switches provider by changing one configuration line;
an agent in a separate process is stopped by the same command; the third workload is added and
the core's diff is empty.

**Standard advanced:** A2 in full, A9, and the process-boundary part of A8.

**Honest limits:** identities are still demonstration identities until R5.

**Exit check (verifier):** both repositories use the same governance contract; no supported
model-call path bypasses the governed gateway; an agent cannot reach another agent's scope; the
third workload plugs in without a core code change; the quickstart passes in CI on the shared
core and the adoption metric is re-measured.

### R5: Enterprise-ready trust, v0.2 (week 4: 4 to 10 January)

**For:** a CISO or CIO deciding whether this can run in their environment. **Job:** trust it
with their keys, their identity provider and evidence that cannot be rewritten.

**After R5 they can:** sign approvals with keys held in a key service, sign in to the panel
through their identity provider with role-based access, and anchor audit chain heads in
write-once storage that is checked on a schedule.

What ships:

- A signer interface with a KMS reference back end and a keyless OIDC direction; the root signing
  key kept offline; real keys replacing demonstration keys (deployment mode already refuses
  demonstration keys, and since hardening fix 1 it also refuses an audit key held beside the log).
- Trusted timestamps, and the existing maximum approval age turned on by default in deployment
  mode (today it is optional and judged by the signer's own date).
- Panel authentication through OIDC, with four roles.
- Automatic chain-head anchoring to write-once storage, scheduled verification, alerting, and a
  restore drill; audit logs and checkpoints encrypted at rest with managed keys.
- Scripted red-team tests and the control-effectiveness report for v0.2. Both products tagged
  v0.2.

**Demo moment:** a demonstration key is refused in deployment mode; a chain head is replaced and
the anchor mismatch raises an alert; an expired approval is refused on a trusted timestamp.

**Standard advanced:** A7, A6 in full, A8 in full, A11 for the release.

**Honest limits:** v0.2 is a reference architecture, not production certification or a
regulatory-compliance claim. Unless the cloud account and identity provider are provisioned in
week 1, the key service, write-once storage and identity provider are local test backends, and R5
reaches Verified, not Operationally demonstrated.

**Exit check (verifier):** all eleven criteria have reproducible proof; no demonstration key is
accepted in deployment mode; agent and human identities are distinguishable and authorised
independently; the restore drill succeeds; the control register agrees with the test and drill
results.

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

Without the infrastructure decisions above, every result reaches Verified at most, and identities
and keys stay demonstration identities.

## Independent governance verifier

A small verification suite, kept separate from both implementations, challenges both repositories
with the same scenarios. It is the evidence engine for A11, it runs every release's exit check, and
from R2 an adopter can run it against their own agent.

| Challenge | Expected result | First in |
|---|---|---|
| Agent changes a tool description or prompt wording | Existing approval invalidated | R1 |
| Agent approves its own promotion | Rejected | R3 |
| Stop activated during execution | Later consequential action refused | R1 |
| Audit log truncated or an entry edited | Verification fails | R1 |
| Agent modifies a governance manifest | Change rejected | R1 |
| Direct SDK model call | Blocked, or detected as a prohibited path | R3 (vigilant-engine), R4 (both) |
| Chain head replaced | Anchor mismatch detected | R5 |
| AI-written test attempts network access | Blocked by the sandbox | R3 |
| Agent reaches another agent's scope | Rejected | R4 |
| Expired approval reused, judged by a trusted timestamp | Rejected | R5 |

A fake model client proves that application code routes through the gateway. It does not prove
that network egress is blocked. The verifier tests both the application-level control and the
infrastructure-level network restriction.

## Infrastructure decisions

| Decision | Choice |
|---|---|
| D1 Evidence anchor | An anchor-store interface, with S3 Object Lock in compliance mode as the write-once reference. Governance mode is not used: privileged users can bypass it. Signed git tags in a separate private repository may serve as a low-cost development reference, but are not write-once evidence, because the repository owner can rewrite or delete them. |
| D2 Key custody | AWS KMS reference implementation behind a portable signer interface. Separate keys for signing, encryption and the audit chain. |
| D3 Identity | An OIDC abstraction tested against a local test issuer, coupled to no single identity vendor. |
| D4 Sandbox | Docker with networking disabled for the reference implementation, documented as weaker than strong hostile-code isolation. |
| D5 Review | Required status checks now. The single-maintainer limitation is recorded as a governance exception, not presented as independent review. |
| D6 Shared core | Inside hall-monitor this quarter, behind enforced import boundaries. Package extraction is reconsidered after R5. |

## Guardrails: what this roadmap does not do

- No new example workloads before 10 January. The quickstart agent and the third workload are
  synthetic fixtures for testing the core, not examples.
- No paid model runs. Every demo runs offline with a scripted model client.
- No claims or complaint-desk accuracy campaigns.
- No live adjuster shadow pilot.
- No complaint investigation crew.
- No claims-specific dashboards.
- No wider use of LangGraph (it runs only the claims workflow today), no OPA and no separate
  governance package unless a demonstrated requirement forces it.
- No production-readiness or regulatory-compliance claims based on meeting the Bounded Autonomy
  Standard alone.

Past live results stay published as dated history. The eval gate marks them stale because they
scored earlier agent versions (the seeded critic eval records only its commit), so none of them is
current evidence, and with no paid runs the current coverage and critic agents will have no live
accuracy result before 10 January.

## Execution discipline

1. **One control register.** Every criterion maps to code, test, evidence and current status.
2. **One independent verifier.** It challenges both repositories at every release; implementation
   tests alone are not enough.
3. **One shared architecture.** vigilant-engine consumes the hall-monitor governance contract
   rather than rebuilding controls.
4. **One exception process.** Every unmet control or infrastructure limitation has an owner, a
   rationale and a review date.
5. **One release gate.** No v0.2 tag until all eleven criteria have evidence, the adoption metric
   meets its 15-minute target (reported as self-timed if no second person has timed it), and both
   repositories pass the R5 exit check.

## What done means on 10 January 2027

1. Five releases shipped, each with a runnable guide, a recorded demo and a passed exit check.
2. The eleven properties of the Bounded Autonomy Standard demonstrated across both products.
3. One shared, workload-neutral governance core, with a second model provider behind it.
4. An independent verification suite that an adopter can run against their own agent.
5. Evidence integrity, identity, approval and stop behaviour tested across process boundaries.
6. An honest control register with documented limitations.
7. A quickstart that governs a new agent in 15 minutes or less on the shared core, timed and
   reported as described above.

Not implied: production certification, regulatory compliance, production-scale resilience, or
authorisation to automate every business decision.

Every AI agent governed by this architecture should be able to answer three questions: what is it
allowed to do, who authorised it, and can we prove what happened and stop it?
