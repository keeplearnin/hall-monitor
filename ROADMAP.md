# Bounded Autonomy: an enterprise AI governance control plane

Architecture and four-week roadmap for hall-monitor and vigilant-engine, 14 December 2026 to 10
January 2027

> Our goal is not merely to build a trustworthy governance system. It is to make trustworthy agent
> governance practical enough that another engineering team can adopt, verify, and understand it
> in an afternoon.

**North star.** An engineering team unfamiliar with Bounded Autonomy can adopt it, verify it and
understand its governance boundaries in an afternoon. Every release is judged by that test:

- **Adopt:** govern their own agent from a clean checkout (the 15-minute quickstart).
- **Verify:** run the independent verifier against that agent and see which controls pass.
- **Understand:** follow the demo and the release notes, which say plainly what is verified and
  what is not.

A release that adds a control but makes that afternoon longer has not finished.

## Vision

Enable enterprises to adopt autonomous AI systems without surrendering human authority,
operational control or accountability.

Bounded Autonomy is meant to be an independent, model-agnostic and framework-agnostic governance
control plane. It governs AI agents rather than building, orchestrating or replacing them. It is
not that yet: hall-monitor's governed path calls one model provider's client, vigilant-engine
calls its two providers directly, outside that path, and an adopted agent is governed only for
what it does through `Governance.run`, which makes its model and tool calls itself. Weeks 3 and 4
are where that begins to change.

**Principle:** autonomy is a capability, authority is a boundary, and evidence is the proof. The
control plane must not depend on the agent behaving honestly.

The claims and complaint-desk workflows are examples, not the product. Today hall-monitor's core
still depends on claims (the governed run takes a claim identifier as its scope, and the audit
log, tool scope and approvals code are claims-shaped); week 3 removes that. The aim is not a
production AI platform in four weeks. It is a reference architecture in which the eleven
properties of the Bounded Autonomy Standard are demonstrably enforced.

## Architecture

One control plane, one shared governance core, two complementary product experiences. The table
gives each component's responsibility and, because this is a plan, where it is today.

| Component | Responsibility | Today (14 December 2026) |
|---|---|---|
| Shared governance core | Identity, authority, policy, permissions, approvals, enforcement, revocation and evidence | Inside hall-monitor and still claims-shaped. Identities and keys are demonstration ones. A key or approver is revoked only by the root re-signing the owners file at a higher generation, which holds only where a floor has been raised; there is no revocation list. Built in week 3; revocation in week 4 |
| hall-monitor | Runtime governance of autonomous agents performing business operations | Governs the two example workflows and, through the adoption interface, the model calls of an adopter's agent |
| vigilant-engine | Governance of AI-driven software development, testing and release | Requires a signed release approval from someone who took no part in the run, but promotes to a local `prod` branch in a repository it created, and its model calls do not go through hall-monitor |
| Independent verifier | Control-effectiveness testing, governance-gap detection and evidence verification | A separate repository that challenges both products and an adopter's agent, run from a clone, not a package |
| Public governance API | Lightweight integration with existing agents, models, tools and frameworks | `hall_monitor.adopt`, version 0.1, pre-stable: model calls, and the agent's own tool functions through the tool gateway (ADR 0050); one live provider |

**Architectural principles:** workload neutrality, least privilege, separation of duties,
deterministic enforcement, independently verifiable evidence and minimal adoption friction.
Governance decisions are made in code, never by a model.

## Product strategy

- **Govern:** establish and enforce the boundaries of autonomous systems.
- **Verify:** independently demonstrate that governance controls work.
- **Adopt:** integrate existing agents without replacing their technology stack.

The independent verifier is the product's front door: it is how an enterprise discovers its
governance gaps and evaluates whether the controls work, before it adopts anything.

## Alongside other products

Ollive (ollive.ai, as its site described it on 14 December 2026) calls itself a runtime liability
layer for AI agents. It reads the logs and traces agents already produce, checks each run against
the regulations and contracts the agent is bound by, flags liability events in real time, and
offers AI liability cover backed by that evidence; an optional inline layer, deployed separately,
can block, redact or escalate an action. Bounded Autonomy works earlier in the chain: approvals,
stops and model-call checks are enforced in code before the agent acts, and the audit log is
tamper-evident (keys and identities are demonstration ones until week 4). The two are
complementary: evidence that controls held is the kind an underwriter would want. Two ideas worth
borrowing: evidence summaries a buyer can read (week 2's control report), and naming the
regulation or obligation each event bears on.

## How every release ships

- **For someone.** A named adopter, the job they are hiring the release for, and what they can do
  afterwards that they could not do before.
- **Usable by someone else.** A tagged release in the repositories it touches, with release
  notes, a quickstart or guide whose commands CI runs from a clean checkout, and nothing that
  needs a paid model run: demos use a scripted model client offline.
- **Showable.** One demo moment, recorded in three minutes or less, that a CIO or a risk lead can
  follow without reading code.
- **Honest.** Release notes give each item's status (Implemented, Verified or Operationally
  demonstrated) and name what is not covered. A control that fails verification stays a
  documented gap.
- **Afternoon-tested.** The release still passes the north-star test.
- **Gated.** An exit check run by the independent verifier. If a release slips, the next release
  loses scope; the exit check does not.

**Adoption metric: time to govern a new agent.** Measured from a clean checkout to an agent whose
model calls go through the governed path, with a stop and an audit verification demonstrated.
Target: 15 minutes or less, with one configuration file to edit. It is timed by someone who has
not worked on the code; until a second person is available, the maintainer times it on a clean
machine and the result is reported as a self-timed measure. It is measured at every release and
is part of the v0.2 release gate. The 10 January success criteria ask for more: a quickstart
validated by someone outside the project (week 4's independent adoption test); a self-timed
result does not meet that criterion and is reported as unmet. A supporting measure is how many
verifier challenges can run against an agent from outside the two repositories.

## Four weekly releases

| Release | Dates | For | Focus | Promise |
|---|---|---|---|---|
| W1: Adopt and enforce | 14 to 20 December | Platform engineer piloting a first agent | Developer adoption and runtime controls | I can govern an agent |
| W2: Verify and prove | 21 to 27 December | Risk, compliance or internal audit lead | Independent governance verification | I can prove the controls work |
| W3: Unify and integrate | 28 December to 3 January | Enterprise architect and engineering lead | Shared governance architecture | I can govern any supported workload |
| W4: Trust and release | 4 to 10 January | CISO or CIO | Enterprise trust reference architecture | I can independently evaluate and adopt the control plane |

v0.2, a public governance control plane reference release, is tagged on 10 January if its
release gate passes.

## Where it stands (14 December 2026)

**Most of W1's work is on `main` in both repositories; W1 is not released.** What is there:

- hall-monitor's 15-minute quickstart (`docs/adoption/quickstart.md`) on the adoption interface
  (`hall_monitor.adopt`, ADR 0048), with a stop that reaches the step that acts on an agent's
  answer (`Governance.before_action`, ADR 0049). CI runs the page itself top to bottom from an
  empty directory, offline, checking each command's exit code against the page
  (`tests/test_quickstart_page.py`); it leaves out only the install and step 8.
- An adopted agent's tool calls go through the same tool gateway as the worked examples' (ADR
  0050): the approval pins each tool's definition, and every call is checked against the hall
  pass and recorded. hall-monitor checks a tool's name, definition and data classes, not what the
  adopter's function does. No verifier probe covers adopted tools yet.
- Timing records (hall-monitor's `docs/adoption/timing.md`): the latest scripted run of the
  rewritten page, from an empty directory and an empty package cache, took 47 seconds of command
  time for steps 1 to 7, including the install, with the live model call and step 6's CI check
  skipped; step 8, the verifier pointed at the quickstart's agent, took a further 86 seconds and
  reported 5 PASS. It is machine time, not a person's: reading the page and writing the agent and
  its configuration are not in it.
- The afternoon packet (hall-monitor's `docs/adoption/README.md`), linked from the top of
  hall-monitor's README: one page that says what to adopt, verify and read, and what is not
  covered.

Not yet done for W1: no release is tagged; the three-minute demo is not recorded; nobody but the
script has timed the quickstart (the next row should be a person, ideally from outside the
project); and how the input is rendered into a request is bound by the approval only for the four
agents that read the claim (intake, coverage, risk and critic, review 88), not yet for the
recommendation agent, the two supervisors or the complaint triage agent.

**Part of W2's first promise is in place.** The verifier's adoption probes (`python -m
verifier.adopt`) run against an agent governed through `hall_monitor.adopt` from outside both
repositories, so a risk lead can point the verifier at their own agent: five challenges covering
changed instructions (A3), an owner-only approval (A4), a stop and a deleted stop (A5) and an
edited audit entry (A6), on a throwaway copy with demonstration keys. Each result names its
criterion, not yet what would fix it, and the verifier runs from a clone of its repository, not as
a package. The verifier also probes the claims workflow's stop after triage, records the review
count main requires (0), and turns a run into a control report (`python -m verifier.report`). The
rest of W2 is still to do: a report generated from the control register, bypass testing,
independent evidence anchoring and the exception process.

**The architect review's six items are done:** (1) the register, ADRs and this roadmap state the
ruleset `main` enforces and its limits; (2) the verifier's adoption probes; (3) the probe of the
claims workflow's stop after triage, using the existing mechanism; (4) approvals bind the coverage
and critic agents' system prompt with the policy wording filled in (`render_claim` and
`render_feedback` were left open by that item); (5) the quickstart timed; (6) the afternoon packet.
Item 5 is done only as machine time: no person, not even the maintainer, has timed the quickstart
yet. The review's rule 7 held while they were open: no shared-core extraction, no rename of
`claim_id` and no second provider until items 2 to 5 were done. They are, with item 5 as machine
time only, so the next step is the one spike that rule allowed: vigilant-engine calling
`Governance.run`, behind a flag, to test the adoption interface as the contract week 3's shared
core implements.

**Still open:**

- The decisions due 20 December (below): the AWS account, the identity provider, holiday capacity
  and a second person.
- The verifier repository's `main` requires a pull request and blocks deletion and force
  pushes, but requires no status checks. (Since 15 December its default branch is `main`, so its
  scheduled daily run uses the current probes and the control report.)

## Four weeks: what it takes

Compress the delivery schedule, not the engineering standards.

The plan was five releases (R1 to R5); on 14 December it was compressed into four weekly
releases: R1 became W1, R2 became W2 with independent anchoring brought forward from R5, R3 and
R4's shared core and provider work became W3, and R4's execution isolation and R5 became W4.

**Honest risks.**

- The four-week target is aggressive, above all for managed identity, independent anchoring and
  execution isolation. It assumes the existing implementation is mature enough, that cloud
  infrastructure is available and that an independent reviewer can take part. The external
  review that proposed it had not yet completed the source-code audit needed to confirm the
  first assumption.
- Weeks 2 and 3 include the 24 December to 1 January holidays. The plan assumes work continues
  through them; if it does not, weeks 3 and 4 move past 10 January. The exit checks do not shrink.
- Week 3 carries the architectural critical path: the shared core, the common contract,
  vigilant-engine's integration, the sandbox and the third workload. If it runs short, the
  second model provider (a stretch goal) goes first, and W4 starts on what W3 finished.
- Week 2's anchoring starts one day after the cloud-account decision is due. Without the account,
  it ships against a local write-once store, labelled as such.
- One maintainer: independent review stays a recorded exception, and the adoption metric stays
  self-timed, unless a second person joins.
- No paid model runs: every demo uses a scripted client.

**Decisions needed in week 1 (by 20 December).** Without them, weeks 2 and 4 are built against
interfaces with local test backends and reach Verified, not Operationally demonstrated.

| Decision | What it unlocks | If not decided by 20 December |
|---|---|---|
| Cloud account for key custody and evidence anchoring (D1, D2): an AWS account and region with KMS, and an S3 bucket with Object Lock in compliance mode | Write-once anchoring in week 2 and managed signing keys in week 4 | A local S3-compatible store with object lock and a local software signer stand in, labelled as such |
| Identity provider for panel sign-in (D3): which OIDC provider, with a development tenant | Authenticated identities with four roles against a real provider in week 4 | A local OIDC test issuer |
| Holiday capacity: whether work continues from 24 December to 1 January | Holding 10 January | Weeks 3 and 4 move past 10 January |
| A second person: a second release approver for the demos, and someone outside the project to run the quickstart | Non-author approval shown with two people; the independent adoption test | Two demonstration identities and a self-timed metric, recorded as exceptions; the externally validated quickstart criterion is reported unmet |

Compliance-mode retention cannot be shortened or removed by anyone, including the account's root
user, so the anchoring bucket uses a short retention period until the design is settled.

### W1: Adopt and enforce (14 to 20 December). "I can govern an agent."

**For:** a platform or ML engineer at a regulated firm who has an agent heading for a pilot and no
time for a governance project. **Job:** put real guardrails on that agent today, without
rewriting it.

**After W1 they can:** register a small agent with one configuration file, approve it with
signed approvals that bind its prompt, tool definitions and output schema, run it with its model
and tool calls on the governed path, stop it with one command, and verify that its audit trail
has not been edited.

What ships:

- The 15-minute quickstart: a small sample agent (a fixture, not a new example workload) put under
  hall-monitor with one install and one configuration file. CI runs its commands from a clean
  checkout with a scripted model client, so the guide cannot drift from the code.
- The public governance API: the adopter-facing calls published as a small, documented, pre-stable
  (0.x) interface, with a versioning policy and a changelog of breaking changes.
- Governed model and tool access for an adopted agent: its tool calls go through the tool gateway
  (done since 15 December, ADR 0050; a verifier probe for them is still to do).
- Approval binding, stop enforcement and repository safeguards, most of them merged as of 14
  December: the audit key refused beside the log in deployment mode, the stop re-checked before
  automatic outcomes, approvals bound to tool definitions and output schemas, and dependency
  scanning with an SBOM in both repositories. Since 14 December, `main` in both repositories
  requires a pull request and the two named checks ("Lint and tests", "Dependency scan and
  SBOM") and blocks deletion and force pushes; it requires zero approving reviews, there is one
  maintainer, CODEOWNERS still does not bind, and the owner can edit the ruleset in GitHub (the
  verifier records the review count, so requiring one is a deliberate change). Approvals now bind
  the coverage and critic agents' system prompt with the policy wording filled in, and, for the
  four agents that read the claim, how the claim and earlier answers are rendered into the
  request (review 88). Still to do in W1: the same for the recommendation agent, the two
  supervisors and the complaint triage agent.
- The verifier skeleton with the four W1 challenges (it now has more; see "Where it stands").

**Demo moment:** an agent is governed from a clean checkout in under 15 minutes; its owner stops
it and its next action is refused; one byte of its audit log is changed and verification fails.

**Standard advanced:** A1, A3, A5, A10, and the foundation of A6.

**Honest limits:** the quickstart runs on today's claims-shaped entry point (it takes a claim
identifier as its scope and one model provider client), so it is reworked onto the shared core
in week 3. Keys and identities are public demonstration keys. The panel has no sign-in.

**Exit check (verifier):** both `main` branches green and protected; the quickstart passes in CI
and the adoption metric is measured; a changed tool definition invalidates the prior approval; a
stop after triage prevents the following automatic action; an unapproved change to a governance
manifest is refused; every pull request runs the supply-chain checks; audit verification detects
tampering.

### W2: Verify and prove (21 to 27 December). "I can prove the controls work."

**For:** a risk, compliance, model-risk or internal-audit lead who has to sign off an agent.
**Job:** see evidence that the controls work, not a slide that says they exist.

**After W2 they can:** point the independent verifier at their own agent's configuration and get
a pass or fail for each challenge, each failure naming the criterion it breaks and what would fix
it; see attempts to get around the governed path tested; check audit chain heads against an
anchor kept outside the repository; and generate a control report from the control register that
agrees with the latest test and drill results.

What ships:

- An adversarial verification suite: the verifier packaged so an adopter can run it against an
  agent outside the two repositories.
- Evidence-integrity checks: edited, truncated and reordered chains detected in both products.
- Bypass testing: a direct SDK model call, a deleted or edited stop, and an unapproved manifest
  change, each refused or detected as a prohibited path.
- A control-effectiveness report, generated from the register, giving every control its status
  label and its evidence, with gaps and exceptions listed.
- Independent evidence anchoring: an anchor-store interface; audit chain heads anchored to
  write-once storage outside the repository and checked on a schedule. S3 Object Lock in
  compliance mode if the cloud account is decided by 20 December, otherwise a local
  S3-compatible store with object lock, labelled as such.
- The governance exception process: every unmet control has an owner, a rationale and a review
  date, and the single-maintainer review limit is recorded as one of them.

**Demo moment:** the verifier runs against the quickstart agent and passes; a tool description is
changed and the verifier shows the approval invalidated, with the criterion and the fix; a chain
head is replaced and the anchor mismatch is detected.

**Standard advanced:** A11, A4 evidence for hall-monitor's approvals, and A6's anchoring.

**Honest limits:** results reach Verified at most. The report shows the mechanisms with a
scripted model; it is not evidence about a live model's accuracy. Anchoring on a local store is
not independent of the machine that writes the log.

**Exit check (verifier):** the verifier runs from outside both repositories; the report agrees
with the test and drill results; a deliberately broken control is reported as failing; a
direct SDK model call in hall-monitor is refused or detected as a prohibited path; a replaced
chain head is detected against the anchor.

### W3: Unify and integrate (28 December to 3 January). "I can govern any supported workload."

**For:** an enterprise architect with a model provider and agent framework already, and an
engineering lead whose teams are adopting AI coding agents. **Job:** fit governance into the
existing stack, including software change, without rewriting agents or rebuilding controls.

**After W3 they can:** run hall-monitor and vigilant-engine on one workload-neutral governance
core through one common contract; run vigilant-engine on an existing repository and pull-request
flow, where AI-written changes are tested in a network-disabled sandbox and promoted only after a
signed approval from a person who took no part in the run, with every model call on the governed
path; and add a workload without changing core code.

Today vigilant-engine already requires a signed release approval from a listed approver who took
no part in the run, but it promotes to a local `prod` branch in a repository it created, its
model calls (to either of its two providers) do not go through hall-monitor, and its evidence log is
keyed only when a key is set, required only in deployment mode, and not anchored.

What ships:

- A workload-neutral governance core inside hall-monitor, with import boundaries enforced by a
  test so it cannot depend on claims, the complaint desk, issue-tracker integrations or
  software-promotion logic; workload tools, budgets, scopes and egress policies registered, not
  hard-coded; a scope-neutral entry point (`scope_id` in place of the claim identifier).
- The common governance contract (the platform contract ADR): the calls both products make to
  the core, with the adoption interface as its specification (ADR 0048).
- vigilant-engine integration: working against an existing repository and its pull requests,
  shown on a real hall-monitor change (dogfooding); its model calls routed through the governed
  path; its evidence key required by default, not only in deployment mode.
- Isolated test execution: AI-written tests run in a network-disabled sandbox.
- A third reference workload, synthetic, added without a core code change.
- The quickstart and the public API moved onto the shared core.
- A provider adapter interface behind the governed path, with full model configuration
  snapshots pinned. A second provider (Amazon Bedrock) behind it is a stretch goal.
  vigilant-engine can already call Bedrock directly, outside the governed path; if the stretch
  goal is not met, that option is refused until it is behind the governed path, so the exit
  check below holds either way.

**Demo moment:** an AI agent opens a pull request on hall-monitor; it tries to approve its own
promotion and is refused; a different person signs and it is promoted; a test it wrote tries to
reach the network and is blocked; the third workload is added and the core's diff is empty.

**Standard advanced:** A9, A2 for vigilant-engine, A4 for software changes, A6 for
vigilant-engine, and the sandbox part of A8.

**Honest limits:** the sandbox is Docker with networking disabled, which is weaker than strong
hostile-code isolation; approvers use demonstration keys; agents still run in the same process
as the core until week 4; if the stretch goal is not met, one model provider is governed and
vigilant-engine's direct Bedrock option is switched off.

**Exit check (verifier):** both repositories use the same governance contract; self-approval and
unsigned promotion are rejected (with one maintainer, verified with two distinct demonstration
identities and recorded as an exception); sandboxed tests cannot reach the network;
vigilant-engine evidence verification detects edited and truncated chains; no vigilant-engine
model call bypasses the governed path, whichever provider it names; an agent cannot reach
another agent's scope; the third workload plugs in without a core code change;
the quickstart passes in CI on the shared core and the adoption metric is re-measured.

### W4: Trust and release, v0.2 (4 to 10 January). "I can independently evaluate and adopt the control plane."

**For:** a CISO or CIO deciding whether this can run in their environment. **Job:** trust it
with their keys, their identity provider and evidence that cannot be rewritten, and see someone
outside the project adopt it.

**After W4 they can:** sign approvals with keys held in a key service, sign in to the panel
through their identity provider with role-based access, run agents in their own processes behind
authenticated boundaries, revoke an approval, a key or a person's authority and see it refused on
the next call, and read the result of an independent adoption test.

What ships:

- Managed signing keys: a signer interface with a KMS reference back end and a keyless OIDC
  direction; the root signing key kept offline; real keys replacing demonstration keys
  (deployment mode already refuses demonstration keys, and since hardening fix 1 it also refuses
  an audit key held beside the log). Trusted timestamps, and the existing maximum approval age
  turned on by default in deployment mode (today it is optional and judged by the signer's own
  date).
- Authenticated identities: panel authentication through OIDC, with four roles; agent and human
  identities distinguishable and authorised independently.
- Execution isolation: a service mode so agents in separate processes reach models and tools only
  through authenticated boundaries, with a shared, authenticated stop state; telemetry exporters
  and background model execution under the same egress controls.
- Revocation: a revoked approval, signing key or person's authority is refused on the next call,
  wherever the core runs. Today a key or approver is revoked only by re-signing the owners file
  at a higher generation, which holds only where a floor has been raised, and the HTTP boundary
  has no token revocation list.
- Supply-chain safeguards for the release: the tagged builds with their SBOMs, on dependencies
  and actions already pinned and scanned.
- An independent adoption test: someone outside the project runs the quickstart and the verifier
  from a clean checkout, and the result is published as it is.
- Scheduled anchor verification with alerting, a restore drill, and audit logs and checkpoints
  encrypted at rest with managed keys.
- Scripted red-team tests and the control-effectiveness report for v0.2. Both products tagged
  v0.2.

**Demo moment:** a demonstration key is refused in deployment mode; a revoked approver's
signature is refused on the next run; an agent in a separate process is stopped by the same
command; an expired approval is refused on a trusted timestamp.

**Standard advanced:** A7, A4 for revocation, A6 in full, A8 in full, A2 in full, A11 for the
release.

**Honest limits:** v0.2 is a reference architecture, not production certification or a
regulatory-compliance claim. Unless the cloud account and identity provider are provisioned in
week 1, the key service, write-once storage and identity provider are local test backends, and W4
reaches Verified, not Operationally demonstrated. Without a second person, the independent
adoption test is not done and is reported as such.

**Exit check (verifier):** all eleven criteria have reproducible proof; no demonstration key is
accepted in deployment mode; agent and human identities are distinguishable and authorised
independently; a revoked approval, key or approver is refused; the restore drill succeeds; the control
register agrees with the test and drill results.

## The Bounded Autonomy Standard

Eleven acceptance criteria, A1 to A11. They are frozen for this period: work goes into the tests
and evidence under them, not into new top-level controls. Revocation, new in the architecture,
falls under A4 and A7: authority that has been withdrawn is not valid authorisation, and a revoked
key is not a controlled key.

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
from W2 an adopter can run it against their own agent.

| Challenge | Expected result | First in |
|---|---|---|
| Agent changes a tool description or prompt wording | Existing approval invalidated | W1 |
| Stop activated during execution | Later consequential action refused | W1 |
| Audit log truncated or an entry edited | Verification fails | W1 |
| Agent modifies a governance manifest | Change rejected | W1 |
| Direct SDK model call | Blocked, or detected as a prohibited path | W2 (hall-monitor), W3 (vigilant-engine) |
| Chain head replaced | Anchor mismatch detected | W2 |
| Agent approves its own promotion | Rejected | W3 |
| AI-written test attempts network access | Blocked by the sandbox | W3 |
| Agent reaches another agent's scope | Rejected | W3 |
| Revoked approval, key or approver used | Rejected on the next call | W4 |
| Expired approval reused, judged by a trusted timestamp | Rejected | W4 |

A fake model client proves that application code routes through the gateway. It does not prove
that network egress is blocked. The verifier tests both the application-level control and the
infrastructure-level network restriction.

## Infrastructure decisions

| Decision | Choice |
|---|---|
| D1 Evidence anchor | An anchor-store interface, with S3 Object Lock in compliance mode as the write-once reference, first used in week 2. Governance mode is not used: privileged users can bypass it. Signed git tags in a separate private repository may serve as a low-cost development reference, but are not write-once evidence, because the repository owner can rewrite or delete them. |
| D2 Key custody | AWS KMS reference implementation behind a portable signer interface. Separate keys for signing, encryption and the audit chain. |
| D3 Identity | An OIDC abstraction tested against a local test issuer, coupled to no single identity vendor. |
| D4 Sandbox | Docker with networking disabled for the reference implementation, documented as weaker than strong hostile-code isolation. |
| D5 Review | Required status checks now. The single-maintainer limitation is recorded as a governance exception, not presented as independent review. |
| D6 Shared core | Inside hall-monitor, behind enforced import boundaries, from week 3. Package extraction is reconsidered after v0.2. |

## Guardrails: what these four weeks protect

- **No feature expansion.** No additional business applications, no elaborate dashboards and no
  agent orchestration capabilities. The quickstart agent and the third workload are synthetic
  fixtures for testing the core, not examples. No claims or complaint-desk accuracy campaigns, no
  live adjuster shadow pilot, no complaint investigation crew and no claims-specific dashboards.
  No wider use of LangGraph (it runs only the claims workflow today), no OPA and no separate
  governance package unless a demonstrated requirement forces it.
- **No architectural shortcuts.** The shared core, authority boundaries and evidence integrity
  are not compromised to meet the date. If a week runs short, scope moves, not standards.
- **No inflated assurance claims.** Controls that fail verification remain documented gaps. No
  production-readiness or regulatory-compliance claims based on meeting the Bounded Autonomy
  Standard alone.
- **Build for adoption.** Every weekly release is usable by someone other than the maintainer.
- **No paid model runs.** Every demo runs offline with a scripted model client.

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
   repositories pass the W4 exit check.

## January 10 success criteria

1. One shared governance core supporting both products.
2. All eleven criteria of the Bounded Autonomy Standard mapped to independently executable tests,
   with results and gaps published.
3. Demonstrated authority, approval, stop and revocation enforcement.
4. Independent verification of evidence integrity.
5. An externally validated 15-minute quickstart (if nobody outside the project has run it, this
   criterion is reported unmet, not replaced by the self-timed measure).
6. A documented public API, a three-minute demonstration and a technical write-up.
7. Transparent security limitations and the remaining production-readiness requirements.

The January release establishes an independently evaluable enterprise AI governance reference
architecture. Production hardening, scalability validation and regulatory assurance follow
adoption and customer feedback.

Not implied: production certification, regulatory compliance, production-scale resilience, or
authorisation to automate every business decision.

Every AI agent governed by this architecture should be able to answer three questions: what is it
allowed to do, who authorised it, and can we prove what happened and stop it?
