# First deployment

<!-- Generated from the tiers in controls/controls.yaml by `uv run python -m hall_monitor.governance.controls`. Don't edit by hand. -->

hall-monitor's register has 33 controls. A first deployment doesn't need them all: these 10 are the day-one set, what go-live adds, and what to switch on when the system changes. Each links to its full entry, with its code, tests, evidence and gaps, in [the register](controls.md).

## Day one

In place from the first pilot, shadow mode included: the controls that stop a harm that can't be undone, or make a decision provable afterwards.

| Control | What it stops | Published evidence |
|---|---|---|
| [HM-01](controls.md#hm-01) + [HM-02](controls.md#hm-02) Agent registry and approvals | Every agent is listed with its owner, model, tools and data, and runs only on its approved manifest and prompt. | older agent versions only |
| [HM-03](controls.md#hm-03) Tool gateway with allow-list and claim scope | An agent reads only the tools its hall pass allows, and only its own claim's records. | older agent versions only |
| [HM-04](controls.md#hm-04) + [HM-32](controls.md#hm-32) Routing to a person, decided in code | Code, not the model, decides which claims a person must see. | yes |
| [HM-05](controls.md#hm-05) + [HM-13](controls.md#hm-13) Adjuster approval gate | A named adjuster, signing within their limits, owns every payout and denial. | older agent versions only |
| [HM-06](controls.md#hm-06) + [HM-11](controls.md#hm-11) Tamper-evident audit log | Every step is recorded so it can be proved later, and a change to the record shows. | older agent versions only |
| [HM-08](controls.md#hm-08) Failures stop the claim and go to a person | Any failure stops the claim and sends it to a person; nothing invents a value to keep going. | older agent versions only |
| [HM-09](controls.md#hm-09) Prompt-injection defences | Text aimed at the AI is fenced as evidence, and what the detector catches goes to a person. | yes |
| [HM-10](controls.md#hm-10) Identifier redaction and data minimisation | Identifiers no agent needs never reach a model, a log or a trace. | older agent versions only |
| [HM-17](controls.md#hm-17) + [HM-12](controls.md#hm-12) CI checks and the eval gate | Published results are checked against their thresholds on every pull request, and a changed agent, prompt or routing code flags them stale (a warning; only a threshold or tie failure fails the check); since 14 December 2026 main's ruleset requires both CI jobs, so a failing check blocks the merge, though no review is required. | older agent versions only |
| [HM-19](controls.md#hm-19) Kill switch | Any agent can be stopped at once without a deploy; restarting it needs a recorded, signed approval, which reaches main only through a pull request with the required checks (no review is required: one maintainer). | yes |

**Published evidence missing on day one:** none.

**Published evidence only from older agent versions:** HM-01, HM-03, HM-05, HM-06, HM-08, HM-10, HM-17: the results were scored on agent versions approved before the current ones, so they show the mechanism on an earlier system.

Each control's purpose says what it is for. Where it falls short today is in its gaps, in the register; read the two together.

## Before go-live

In place before any AI output affects a real decision (assist or automatic routing), or before a model validation signs off.

| Control | What it stops | Published evidence |
|---|---|---|
| [HM-14](controls.md#hm-14) Counterfactual fairness test | The same claim under another name gets the same outcome; for an insurer, required before AI affects a decision. | none yet (tests only) |
| [HM-15](controls.md#hm-15) Adversarial suite | Planted attacks don't change a payout, a denial or a route. | none yet (tests only) |
| [HM-18](controls.md#hm-18) Synthetic data and documented limits | The data and every published result say what they can't show. | older agent versions only |
| [HM-31](controls.md#hm-31) Failure drills | Failures are drilled, and each one lands with a person. | none yet (tests only) |
| [HM-34](controls.md#hm-34) Approved budgets and spending caps | Model spend has an approved budget per case and caps per day and month. | none yet (tests only) |
| [HM-39](controls.md#hm-39) Staged rollout for claims (shadow, assist, auto) | Before the routing rule pays a claim without a person, adjusters decide every claim blind in shadow mode, and the agreement report shows how often the AI would have been right. | none yet (tests only) |

## When triggered

Switched on when the system changes in the way its trigger names; not needed before.

| When this happens | Switch on |
|---|---|
| Accuracy evals show errors a second agent's review would catch, at a cost worth paying. | [HM-07](controls.md#hm-07) Critic review with revision history |
| Volume makes cost per claim matter, and a cheaper model is measured as good enough. | [HM-16](controls.md#hm-16) Cost per claim and economy model routing |
| Operations, risk or audit need a screen rather than reports. | [HM-20](controls.md#hm-20) Read-only control panel |
| The system could reach a customer, a third party or any network beyond the model API. | [HM-25](controls.md#hm-25) No reply, no send |
| One agent hands part of a case to another. | [HM-29](controls.md#hm-29) + [HM-35](controls.md#hm-35) Delegated passes only narrow |
| The system is live and attackers can adapt to what is blocked. | [HM-30](controls.md#hm-30) Red-team arena |
| Tools are called over a network, or by another team's agent. | [HM-38](controls.md#hm-38) A thin HTTP boundary for tool calls (token, scope, header and body checked) |

## Worked examples only

Part of the second worked example's own rules (the complaint desk); needed only if that workflow is the one deployed.

- [HM-26](controls.md#hm-26) Complaint ingestion from CFPB
- [HM-27](controls.md#hm-27) Complaint triage, routed in code
- [HM-28](controls.md#hm-28) Complaint desk evals, fairness and panel page
- [HM-33](controls.md#hm-33) Complaint submission form outside the read-only panel

What the register doesn't cover, and why, is listed at the end of [the register](controls.md).
