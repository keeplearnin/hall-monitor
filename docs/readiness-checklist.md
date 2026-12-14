# CIO and CAIO readiness checklist

What a CIO (operations, risk, cost) and a Chief AI Officer (AI governance, model risk) would check
before trusting the agentic workflows, each with one status and the code, test, result or doc
that proves it. **Pass** means built, tested and evidenced in this repo. **Partial** means built
but with a stated limit. **Gap** means not done. hall-monitor is a reference build on synthetic
and public data running on one machine; "pass" is about the controls, not about a production
deployment. Every claim here was checked against the code; the [review log](review/log.md)
records the skeptical review of this page.

**Count:** 13 pass, 22 partial, 9 gap (44 items).

## Top gaps

1. **Live accuracy evidence: claims only, on synthetic claims.** The claims agents have a live
   baseline on the versions before review 67 batch 2 (2026-12-02: 36 synthetic claims x 3 on the agentic path,
   re-scored on the ADR 0045 routing rule: 107 of 108 routes right and none unsafe, 99.7% extraction); the current coverage and critic agents have no passing live run. The desk supervisor and the complaint triage
   agent have never had a live accuracy run, and nothing has been scored on real claims. The injection eval (2026-11-24: 0 of 55 missed attacks worked) is
   the other live run on recent agent versions; it measures steering, not accuracy.
2. **Change control is status checks, not review.** Since 14 December 2026 GitHub enforces the
   committed ruleset on `main` ([ADR 0047](adr/0047-rulesets-as-code.md)): a pull request, the
   checks "Lint and tests" and "Dependency scan and SBOM", and no deletion or force push; but it
   requires zero approving reviews, there is one maintainer, CODEOWNERS still doesn't bind, and
   the owner can edit the ruleset in GitHub. One person can still change and approve; with one
   maintainer that is a recorded governance exception.
3. **Identity and key custody.** No sign-in on the panel or CLIs, and the decision-signing keys
   are public demo keys, so a demo signature proves nothing about who decided.
4. **Operations around the controls:** no incident response or regulator notification, no backup
   and restore of the audit log and evidence packs, no retention or erasure periods.
5. **No live monitoring:** drift, override rate and daily cost aren't tracked (override rate is
   simulated), and nothing schedules the regular checks.
6. **Fairness has no four-fifths or adverse-impact analysis.** The claims name-swap test has no
   published result and the complaint counterfactual is structural; neither has a
   group-level analysis.
7. **The EU AI Act's organisational duties aren't covered**, for a firm whose use is in scope:
   AI literacy and reviewer training, informing the people affected, a fundamental-rights impact
   assessment, a QMS.

## CIO: operations, risk and cost

| # | Item | Status | Proof | Limit |
|---|---|---|---|---|
| 1 | Runbook: deploy, stop, restart, roll back, recover | **Partial** | [runbook](runbook.md) | No backup and restore of the audit log, packs and anchor; no incident escalation; no procedure for a compromised signing key; one machine |
| 2 | Kill-switch drill with measured time-to-stop | **Partial** | [drill results](../evals/results/kill-switch-drill/report.md), gated in [`evals/gate.yaml`](../evals/gate.yaml) so a broken switch fails it (`test_the_drill_fails_when_the_kill_switch_is_broken`); `hall_monitor/evals/stop_timing.py` | Measured offline with a simulated 50 ms call. Live, each call is bounded at 60 s per attempt and two attempts, so worst-case time-to-stop is about two minutes and the typical one a single call; not measured live |
| 3 | A stop takes effect mid-case, at the next step | **Pass** | Every supervisor turn and chosen step re-checks every agent the case used: `test_a_stop_on_a_specialist_that_already_answered_halts_the_claim_at_the_next_step`, `test_a_stop_during_a_specialist_call_means_no_further_supervisor_turn` (and desk equivalents); found and fixed by the drill | A call already in flight finishes, up to about two minutes live (HM-19); a stop on an agent not used yet takes effect when it is next needed |
| 4 | Fails safe: outages, timeouts, wrong answers, budget exhaustion and partial runs go to a person | **Pass** | `tests/test_agentic.py`, `tests/test_desk_agentic.py`; [failure drills](failure-drills-design.md) (HM-31); [ADR 0007](adr/0007-failures-stop-the-claim.md) | Scripted faults; a live model fails in other ways too |
| 5 | Duplicate runs: nothing paid, routed, signed or sent twice | **Pass** | Once-only log entries; `test_two_agentic_runs_of_one_claim_at_once_record_one_result`, `test_a_concurrent_second_triage_makes_no_model_call_and_the_batch_continues`, failure drills' duplicate case; HM-25 for sending | A duplicate claim submission can still pay for two triage runs' model calls |
| 6 | Cost bounded per case, hard caps in code | **Pass** | Budgets per case: claims 16 steps / 0.25 USD / 300 s, desk 6 / 0.02 / 120, checked before every model request, each round of a claims specialist's tool loop included; an unpriced cost stops the loop; every call bounded at 60 s per attempt, two attempts (`default_client`, `test_the_default_model_client_bounds_each_call`, `test_the_time_budget_holds_inside_a_specialist_s_tool_loop`) | Cost and time caps are hard to within one model request in flight: about two minutes and that request's cost (until review 27 a tool-using agent could run up to about 14 minutes past); time-to-stop stays about two minutes, since the hall pass is checked every round; caps set from published costs, not tuned live |
| 7 | Cost bounded and visible per run | **Partial** | Cost per case in every result and the audit log (HM-16); approved daily and monthly caps per workflow in `registry/budgets.yaml`, held with reservations by every live entry point, a case over a cap to a person (HM-34, [ADR 0030](adr/0030-cost-governance-budgets-and-caps.md), `test_two_processes_can_t_both_take_the_last_of_a_cap`); a batch cap in the failure drills (HM-31); the panel shows cost per case | No per-agent caps or signed spend approvals yet; the live evals are held to the same caps (since 2 December 2026): the two baselines run earlier that day weren't, and the published one was (the daily cap refused three of its runs, resumed later); no page shows spend against the caps (HM-34 slices 2 and 3) |
| 8 | Agentic vs fixed cost offline, live clearly marked | **Pass** | [agentic-scripted report](../evals/results/agentic-scripted/report.md): supervisor calls and cost per case per policy at fixed fake token counts, marked as not live | Live cost of the agentic path on claims only: $0.036 a claim in the live baseline ([findings](../evals/results/live-baseline/findings.md)); none on the complaint desk beyond the injection eval's ([report](../evals/results/injection-live/report.md)) |
| 9 | Egress limits | **Partial** | `hall_monitor/egress.py` allow-list on both pipelines' model clients and the complaint data path, with the model base URL pinned in code; `python -m hall_monitor.no_send check` in CI fails on any other HTTP use (HM-25) | Langfuse's exporter isn't behind the guard: it is off unless `HALL_MONITOR_TRACING=1`, and only to a host pinned in code (ADR 0044); no network sandbox or firewall |
| 10 | Secrets handling | **Partial** | Keys from the environment only; `.env` ignored, `.env.example` lists names; traces never capture inputs (HM-11) | No secret manager or rotation; the live-eval workflow expects its key in a `live-eval` environment limited to main, but whether the secret is set there is a repository setting the code can't show |
| 11 | Dependency pinning | **Pass** | `uv.lock`; CI installs with `uv sync --locked` | — |
| 12 | Dependency scanning | **Partial** | `.github/workflows/supply-chain.yml` runs pip-audit on both lockfiles on every pull request, push to main and weekly, and fails on a known vulnerability that `controls/vulnerability-exceptions.yaml` doesn't accept with a reason for 90 days at most; each run keeps a CycloneDX SBOM (HM-17, [ADR 0046](adr/0046-dependency-scan-and-sbom.md), `tests/test_supply_chain_scan.py`) | Python packages and PyPI advisories only, no reachability analysis; four orjson advisories with no fixed release are accepted until 2027-01-13; the SBOM is unsigned and not attached to a release; a required check on `main` since 14 December 2026. Dependabot (`.github/dependabot.yml`) proposes weekly upgrades for `uv.lock` and the Actions pins; not yet seen running |
| 13 | Least-privilege tools | **Partial** | Gateway allow-lists and data-class checks on every call (HM-03); supervisors have no tools; delegation narrows (HM-29) | Allow-lists in one process, not isolation; `claims_history` matches by name, so a namesake's history (health data included) can reach the risk agent and, since review 67, the critic (HM-03 gap) |
| 14 | Injection defences | **Partial** | Fencing and escaping, a detector that routes to a person (HM-09); supervisors never see case text (`test_claim_text_tool_results_and_agent_reasoning_never_reach_the_supervisor`); [red-team arena](../evals/results/redteam-scripted/report.md) (HM-30) | A pattern list: the arena's encodings (entities encoded twice, look-alike letters) are now caught, but other wording or encodings can get through; no live red team |
| 15 | Threat model for the agentic loop | **Pass** | [threat model (STRIDE)](threat-model-agentic.md) | Single-process assumptions stated |
| 16 | Audit chain verifies | **Partial** | `python -m hall_monitor.audit verify`: the chain, a keyed MAC on every entry, one final decision per claim (HM-06); `tests/test_audit.py`; a day-one drill scenario | SQLite on one machine; someone holding the audit key can still forge, so it belongs in a secrets manager and the head must be anchored elsewhere (manual) |
| 17 | Audit anchor | **Partial** | `audit head` and `verify --expect-seq --expect-hash` | Anchoring is manual; nothing publishes the head elsewhere automatically |
| 18 | Who approved what | **Partial** | Approvals signed by the owner and a risk approver under a pinned governance root, and cleared stops by the owner (HM-01, ADR 0040); stops by owner ID; adjuster decisions signed and bound to evidence hashes (HM-05) | The signing keys are public demo keys (HM-01 and HM-05 gaps), so a demo signature proves nothing about who approved or decided; stop owner IDs aren't authenticated |
| 19 | Reproducible eval tied to a commit | **Pass** | Every result records `git_commit`, `git_dirty` and the agents' digests; the scripted results are regenerated by a test or a single command | Live results need a paid run to reproduce |
| 20 | Honest limits: a known-gaps list; nothing declared that isn't enforced | **Partial** | Register `gaps` and `not_covered` ([controls](controls.md)); this checklist; every review in the [review log](review/log.md) | Review 46's Medium and Low findings are on hold and only partly reflected in the register's gaps |
| 21 | Changes can't merge without passing checks | **Partial** | `.github/rulesets/main.json`, [ADR 0047](adr/0047-rulesets-as-code.md), in force on `main` since 14 December 2026; the independent verifier checks daily that the pull request, required checks and deletion and force-push blocks are in force and that the review count is the recorded 0 | A pull request and both CI checks are required, but zero approving reviews: one maintainer, CODEOWNERS doesn't bind, and the owner can edit the ruleset in GitHub |

## CAIO: AI governance and model risk

| # | Item | Status | Proof | Limit |
|---|---|---|---|---|
| 22 | AI use inventory and a model card per agent | **Pass** | [Inventory and model cards](model-cards.md), generated from the registry and results; `test_the_model_cards_are_current_and_every_agent_has_written_limits` | Cards show the evidence gap (item 27) rather than hide it |
| 23 | NIST AI RMF and FINOS mapping | **Pass** | [controls](controls.md), identifiers checked by tests | — |
| 24 | ISO/IEC 42001 mapping | **Partial** | [regulatory mapping](regulatory-mapping.md), clause level | Informal; not checked against the standard's text; no AI policy, risk register or management review |
| 25 | EU AI Act, for a workflow in scope: logging (Art. 12) and human oversight (Art. 14) | **Partial** | Art. 12: the hash-chained log of every step, supervisor choice, routing decision, pack and signed decision; Art. 14: an adjuster signs every claim the routing rule sends to a person, within their authority, no agent can lower the route, owners can stop any agent ([mapping](regulatory-mapping.md)) | Neither remaining example is clearly Annex III (the retired HR leave example was treated as likely high-risk); demo signing keys; no log retention period (Art. 19, 26(6)); no panel sign-in; operator understanding and automation bias (Art. 14(4)) not addressed |
| 26 | EU AI Act: transparency, deployer duties, impact assessment | **Gap** | [regulatory mapping](regulatory-mapping.md) lists them | Informing the people affected, the Art. 27 assessment and telling a claimant an AI prepared the claim are not done |
| 27 | Evals: accuracy on the approved agents | **Partial** | A live claims baseline on the agentic path ([live-baseline](../evals/results/live-baseline/findings.md)), on the agents before review 67 batch 2; [model cards](model-cards.md) show each agent's evidence | The current coverage (0.10.0) and critic (0.6.0) agents and batch 2's routing have no passing live run (the coverage-check-v5 run failed the gate); synthetic claims with one author's answer keys; no live accuracy run on the complaint desk's agents |
| 28 | Human oversight is real: what the agent decides alone vs what code forces to a person | **Pass** | Model cards ("may decide alone" / "code forces to a person"); routing in code (HM-04, HM-27); [ADR 0028](adr/0028-agent-picks-the-steps-code-holds-the-boundaries.md) | — |
| 29 | Evidence it can't be bypassed (red-team results) | **Pass** | 27 scripted supervisor policies against the fixed paths (17 on claims, 10 on the desk): no claim through that the fixed path sent to a person, no complaint given less review ([results](../evals/results/agentic-scripted/report.md), gated); the agentic red-team tests; reviews 22, 23 and 25 found bypasses, all fixed and now covered by the eval | The boundaries are in code, so a live model meets the same checks; the 27 policies are a sample of hostile behaviour, not an exhaustive search, and the desk supervisor has no live accuracy run (the claims supervisor ran live in the claims baseline, its choices not scored on their own) |
| 30 | Fairness (four-fifths, adverse impact) | **Gap** | Counterfactual tests exist: claims name swap (HM-14, no published result), complaints by state and ZIP (HM-28, structural) | No group-level selection-rate analysis anywhere |
| 31 | Monitoring: drift and override rate | **Gap** | Override rate simulated from evals (`hall_monitor/claims/evals/override.py`) | No live monitoring or drift tracking |
| 32 | Eval gate in CI blocks regressions | **Partial** | `python -m hall_monitor.evals.gate` in CI with thresholds ([`gate.yaml`](../evals/gate.yaml)) | Results are tied to their commit and the routing code (ADR 0042); stale results warn and don't fail CI (review 71), and the claims baseline, seeded critic and live injection evals are stale today, so they aren't current evidence; since 14 December 2026 `main` requires the CI job that runs the gate, so a failure blocks the merge, but no review is required (one maintainer) |
| 33 | Change control: approvals, versioning, re-approval on change | **Pass** | Hash-pinned approvals refused at run time until re-approved (HM-01, ADR 0003); prompt and manifest versions; tests fail on an unapproved change | The version bump is a review rule, not a test |
| 34 | Separation of duties | **Partial** | Decisions need a person with the authority the rules name (HM-05); approvals need the owner and a separate risk approver (HM-01, ADR 0040); restarting a stopped agent is a reviewed approval | Demo keys, so anyone can sign as anyone here; no sign-in on the panel; CODEOWNERS not enforced |
| 35 | Explainability: each case's trace shows what the agent did and why, in structured fields | **Partial** | `supervisor_step` entries (action, reason code, outcome, refusal, agents, cost) in the panel's case trace and the desk page; every routing reason is a code template | A supervisor's reason code is its own claim, logged, not verified; specialists' free-text reasoning is kept out of the log by design, so the "why" in the log is codes |

## Added by the CIO/CAIO review

| # | Item | Status | Proof | Limit |
|---|---|---|---|---|
| 36 | Incident response and regulator notification | **Gap** | — | No incident process, on-call, post-incident review or serious-incident reporting (EU AI Act Art. 73) |
| 37 | Data retention and erasure | **Gap** | Evidence packs are stored by hash and erasable; the log holds no free text (HM-06, HM-10) | No retention periods; the append-only log can't erase an entry; no GDPR erasure procedure for packs; the claims workflow's checkpoint file keeps each claim as sent and the adjuster's written reasons, unencrypted, and nothing deletes a claim's checkpoints once its triage finished (HM-10 gap) |
| 38 | Backup and disaster recovery | **Gap** | — | No backup of the SQLite log, packs and checkpoints, or of the anchor kept elsewhere |
| 39 | Latency, SLA and capacity | **Gap** | Per-call bound of 60 s per attempt, two attempts (`default_client`) | No latency target, capacity plan or rate-limit handling beyond the SDK's retry; the 60 s per-attempt bound is untested live and may stop long Sonnet answers (they would go to a person) |
| 40 | Vendor and model risk | **Partial** | Pinned model IDs, effort and thinking mode, with no silent fallback; the model that served each response is checked against the approved one, and a pinned inference region against the one reported (HM-02, ADR 0041); a model or configuration change is a reviewed manifest change | Single provider; no deprecation plan; whether the model names are dated snapshots or aliases isn't checked; the served-model check has one live run behind it (1,620 calls, none refused); the region check has none, as no agent pins a region; provider data-retention terms out of scope |
| 41 | Identity, access control and key custody | **Gap** | A deployment switch refuses the demo root and any key derived from the public seed (`HALL_MONITOR_DEPLOYMENT`) | No sign-in on the panel or CLIs; no real keys or key custody; access rests on machine access |
| 42 | Data sent to the model provider | **Partial** | Identifiers redacted before any model call (HM-10); data classes checked per agent at run time; the recommendation and supervisors get codes and amounts only | Redacted personal and health text still leaves the machine for the provider; redaction is pattern-based |
| 43 | Reviewer training, AI literacy and automation bias | **Gap** | — | Nothing addresses how adjusters and complaint handlers are trained to question an AI's preparation (EU AI Act Art. 4, Art. 14(4)) |
| 44 | Continuity when a supervisor is stopped | **Partial** | A stopped supervisor sends every new case to a person (runbook); the fixed order exists for comparison | No staffing plan for the extra cases; falling back to the fixed order is a reviewed code change, not a switch |

## How to read the counts

The passes are controls that hold whatever the model does: routing, oversight, refusals, budgets,
the kill switch, the audit trail. The partials and gaps are mostly about what is outside the code
(organisational duties, repository settings, scheduled monitoring) and about measurement: live
accuracy on the claims agents only, on synthetic claims, and none on the desk agents. That is the honest shape of the case: the boundaries are proven
offline and enforced in code; how well the agents perform inside them is measured on synthetic claims only.
