# Architecture decision records

Each record explains one design choice: the problem, what was decided, what else was considered,
and what it costs. They are written for an engineer or reviewer who wants to know why the
system is built the way it is, and each links to the code and the control it supports
([controls register](../controls.md)).

| ADR | Decision | Control |
|---|---|---|
| [0001](0001-routing-decided-in-code.md) | A code rule, not a model, decides who decides | HM-04 |
| [0002](0002-pinned-models-no-fallback.md) | Each agent runs on its pinned model, with no silent fallback | HM-02 |
| [0003](0003-approvals-pin-hashes.md) | Approvals pin the manifest digest and the prompt hash | HM-01 |
| [0004](0004-tool-gateway-claim-scope.md) | Agents reach data only through a gateway, scoped to the claim | HM-03 |
| [0005](0005-critic-as-measured-insurance.md) | A critic agent checks the work, and its value is measured | HM-07 |
| [0006](0006-plain-python-then-langgraph.md) | Plain Python for the pipeline; LangGraph only for the wait for a person | HM-05 |
| [0007](0007-failures-stop-the-claim.md) | Any failure stops the claim and sends it to a person | HM-08 |
| [0008](0008-hash-chained-audit-log.md) | A hash-chained SQLite audit log, anchored outside the database | HM-06 |
| [0009](0009-redaction-and-minimisation.md) | Remove identifiers no agent needs; keep medical details where coverage needs them | HM-10, HM-11 |
| [0010](0010-injection-defence-in-code.md) | Prompt-injection defence in layers, with the last layer in code | HM-09 |
| [0011](0011-economy-routing-off-until-evaluated.md) | Cheaper-model routing is built but off until it is evaluated | HM-16 |
| [0012](0012-deterministic-scoring.md) | Results are scored by code against answer keys, not by an LLM judge | HM-12, HM-13 |
| [0013](0013-published-results-and-gate.md) | Publish every result, including failures, and check every pull request against them | HM-17, HM-18 |
| [0014](0014-signed-decisions-and-stored-evidence.md) | Adjuster decisions are signed, and evidence is stored by its hash | HM-05, HM-06 |
| [0015](0015-kill-switch.md) | Stopping an agent needs no approval; restarting it does | HM-19 |
| [0016](0016-read-only-control-panel.md) | The control panel reads the controls and changes nothing | HM-20 |
| [0021](0021-no-reply-no-send.md) | The complaint desk never sends anything, enforced in code | HM-25 |
| [0022](0022-cfpb-ingestion-and-snapshots.md) | Complaints come in through the gateway, minimised, with a snapshot of every pull | HM-26 |
| [0023](0023-complaint-triage-routed-in-code.md) | Every complaint goes to a person; code chooses the queue, the agent only advises | HM-27 |
| [0024](0024-complaint-evals-on-a-pinned-snapshot.md) | Complaint evals run on a pinned snapshot, scored against a hand-written label key | HM-28 |
| [0025](0025-delegated-passes-only-narrow.md) | When an agent hands work to another, the pass only narrows | HM-29 |
| [0026](0026-red-team-arena-judged-by-code.md) | A red-team arena against a hijacked agent, judged by code | HM-30 |
| [0027](0027-failure-drills.md) | Fail many agents at once on purpose, and check the outcome in code | HM-31 |
| [0028](0028-agent-picks-the-steps-code-holds-the-boundaries.md) | The agent picks the steps; code holds the boundaries | HM-32 |
| [0029](0029-complaint-submission-form.md) | Typed-in complaints reach the desk through a separate form, not the panel | HM-33 |
| [0030](0030-cost-governance-budgets-and-caps.md) | Cost governance: approved budgets and spending caps | HM-34 |
| [0031](0031-agents-act-within-their-grant.md) | Agents act within their grant: spend is charged, and handoffs are a tool that starts a governed run | HM-35 |
| [0035](0035-tool-results-are-screened.md) | Tool results are screened, and the gateway fails closed on scope and arguments | HM-03, HM-04, HM-09 |
| [0036](0036-thin-http-boundary.md) | A thin HTTP boundary in front of the tool gateway: tokens, scope and header checked | HM-38 |
| [0037](0037-safe-retries-and-a-pinned-ci.md) | Retries are safe (forms and decisions), and CI runs only what is pinned | HM-05, HM-17, HM-33 |
| [0038](0038-register-tiers-for-a-first-deployment.md) | The register is tiered for a first deployment: day one, before go-live, when triggered | HM-01, HM-03, HM-04, HM-05, HM-06, HM-08, HM-09, HM-10, HM-17, HM-19 |
| [0039](0039-shadow-assist-auto-rollout.md) | Claims roll out in stages: shadow (blind), assist, auto, with an agreement report | HM-39, HM-04, HM-05 |
| [0040](0040-signed-approvals.md) | Approvals are signed by the owner and a risk approver, under a pinned governance root | HM-01, HM-05, HM-19, HM-34, HM-39 |
| [0041](0041-pinned-model-configuration.md) | The hall pass pins the model's effort, thinking and region, and every response is checked against it | HM-02 |
| [0042](0042-results-tied-to-the-code-they-scored.md) | A published result is tied to the code it scored, and keeps scores, not transcripts | HM-17 |
| [0043](0043-auto-needs-a-signed-shadow-bar.md) | In a deployment, claims run automatically only past a signed shadow bar | HM-39 |
| [0044](0044-telemetry-is-a-named-outbound-path.md) | Telemetry is a named outbound path, off unless turned on, to a pinned host | HM-11 |
| [0045](0045-limits-and-fraud-signals-in-code.md) | Code computes the payable ceiling and its own fraud signals; the document checker is frozen | HM-04 |
| [0046](0046-dependency-scan-and-sbom.md) | Locked dependencies are scanned on every change and weekly, and each run publishes an SBOM | HM-17 |
| [0047](0047-rulesets-as-code.md) | The ruleset main should have is kept in the repository and checked against the CI jobs | HM-17 |
| [0048](0048-adoption-interface-is-the-core-contract.md) | The adoption interface is the contract the shared core implements | HM-01, HM-02, HM-06, HM-08, HM-19 |
| [0049](0049-a-stop-reaches-the-consequential-step.md) | A stop reaches the consequential step, not only the next model call | HM-19, HM-06, HM-08 |
| [0050](0050-adopted-agents-tools-through-the-gateway.md) | An adopted agent's tool calls go through the tool gateway | HM-03, HM-25, HM-01 |

## Retired

Seven records belonged to two worked examples retired on 2026-12-01: HR leave of absence and
partner marketing-fund claims. Their numbers aren't reused. They are at the tag
[`four-examples-2026-12-01`](https://github.com/keeplearnin/hall-monitor/tree/four-examples-2026-12-01), in `docs/adr/`:

- 0017: Leave eligibility and who decides are code, built before any agent
- 0018: The leave agents read and explain; code decides and a person signs
- 0019: A person signs each leave decision, within the role the rules name
- 0020: Leave requests are added through a separate form, not the panel
- 0032: Partner claims: the rules route, a person decides, nothing pays
- 0033: Partner claims: agents read and flag, code checks them, they never decide
- 0034: Leave roles follow the branch: local manager, HR business partner, director

New records take the next number. A decision that changes gets a new record that supersedes the
old one; the old one stays, marked "Superseded by".
