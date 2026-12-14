# Regulatory mapping: NIST AI RMF, FINOS, ISO/IEC 42001 and the EU AI Act

- **NIST AI RMF 1.0 and FINOS AIGF v3** are mapped control by control in the register, with
  identifiers checked against a local list and tests that fail on a stale reference:
  [`docs/controls.md`](controls.md). That mapping is the maintained one.
- **ISO/IEC 42001 and the EU AI Act** are mapped below, informally, by an engineer, at the level
  of clauses and articles. The identifiers haven't been checked against the standard's or the
  regulation's text the way the NIST and FINOS ones are, nothing here is legal advice, and
  hall-monitor is a reference build on synthetic and public data, not a deployed system. A firm
  would have its own counsel and auditors confirm scope and wording.

## ISO/IEC 42001 (AI management system), clause level

| Clause | What it asks for, briefly | Where hall-monitor has evidence | Status |
|---|---|---|---|
| 4 Context | Scope of the AI system and interested parties | [README](../README.md), the design docs, the [inventory](model-cards.md) | Partial: scope is documented; no stakeholder analysis |
| 5 Leadership | Policy, roles, accountability | A named owner per agent ([`registry/owners.yaml`](../registry/owners.yaml)); owners can stop agents; approvals are reviewed changes | Partial: no AI policy document, no governance body |
| 6 Planning | Risk assessment and treatment, objectives | The [controls register](controls.md) with gaps and not-covered items; the [threat model](threat-model-agentic.md); eval thresholds ([`evals/gate.yaml`](../evals/gate.yaml)) | Partial: risks assessed per control, not in a formal risk register with owners and dates |
| 7 Support | Resources, competence, awareness, documented information | ADRs, runbook, model cards, review log, all in version control | Partial: no training or competence records |
| 8 Operation | Operational control, impact assessment, change control | Hall passes and approvals (HM-01/02), routing in code (HM-04), kill switch (HM-19), the agentic bounds (HM-32), approved budgets and spending caps (HM-34), change control in CI | Built for the controls listed; no AI impact assessment document |
| 9 Performance evaluation | Monitoring, measurement, internal audit, management review | Published evals and a CI gate (HM-12, HM-17), override rate (simulated), audit chain verify (HM-06), independent reviews logged ([review log](review/log.md)) | Partial: no live monitoring or drift tracking; reviews are by agents and the author, no management review |
| 10 Improvement | Nonconformity, corrective action | Every review finding fixed test-first or listed ([review log](review/log.md)) | Built (in-repo); no formal CAPA process |

## EU AI Act

**Which workflows are in scope.** Neither remaining worked example is on the Annex III list as
read here: claims triage for travel insurance (Annex III, point 5(c) names life and health
insurance pricing and risk assessment, which this isn't) and a complaint desk. A firm would
confirm. The HR leave example, retired on 2026-12-01, was the one this page treated as likely
high-risk (Annex III, point 4(b)); its mapping is at the tag
[`four-examples-2026-12-01`](https://github.com/keeplearnin/hall-monitor/tree/four-examples-2026-12-01).
The table below is kept for a firm that puts the same controls on a workflow that is in scope,
such as creditworthiness (point 5(b)) or health insurance risk assessment. It reads the
obligations against the claims workflow, the most complete example. The Act applies its
obligations in stages, and the dates for Annex III systems have been the subject of proposed
amendments, so a firm would confirm which apply and when.

Obligations for a high-risk system, as a provider and a deployer would see them:

| Article | Obligation, briefly | Claims evidence | Status |
|---|---|---|---|
| Art. 4 AI literacy | Staff dealing with AI systems have sufficient AI literacy | — | Gap: organisational; no training records |
| Art. 9 Risk management | A continuous risk-management process | Register gaps, threat model, eval gate, reviews | Partial: not a documented lifecycle process |
| Art. 10 Data governance | Training, validation and test data quality | Synthetic answer keys with logged changes ([`data/synthetic/README.md`](../data/synthetic/README.md)); no model training here | Partial: test data only; no live-data validation |
| Art. 11 Technical documentation | Documentation of the system | ADRs, model cards, controls register, design docs | Partial: not in the Annex IV structure |
| Art. 12 Record-keeping | Automatic logging over the lifetime | Hash-chained audit log of every agent call, supervisor step, routing decision, evidence pack and signed decision, with no claim narrative (HM-06, HM-05, HM-32) | Partial: no retention period set (Art. 19 and Art. 26(6) ask logs be kept at least six months), and the log is one SQLite file with manual anchoring |
| Art. 13 Transparency to deployers | Instructions for use, capabilities and limits | Model cards (what each agent may decide alone, what code forces to a person, evidence), runbook | Partial: written for engineers, not as instructions for use |
| Art. 14 Human oversight | People can understand, monitor, override and stop the system | Every claim the routing rule sends to a person is decided by an adjuster, signed, within their authority (HM-04, HM-05); no agent can lower the route; owners can stop any agent mid-case (HM-19); red-team tests and the offline eval show the supervisor can't bypass it | Partial: the signing keys are public demo keys, so a demo signature proves nothing about who decided; small clean claims are decided automatically; no sign-in on the panel; operator understanding and automation-bias awareness (Art. 14(4)) not addressed |
| Art. 15 Accuracy, robustness, cybersecurity | Appropriate accuracy, resilience to errors and attacks | Fault injection, failure drills, red-team arena, injection defences (a live injection eval on earlier agent versions: 0 of 55 missed attacks worked), the agentic red-team suite | Partial: claims accuracy measured live on synthetic claims only (2026-12-02), on the agents before review 67 batch 2 (the current coverage and critic agents have no passing live run); none on the complaint agents; no live red team |
| Art. 17 Quality management system | A documented QMS | Reviews, CI, change control in the repo | Gap: no QMS |
| Art. 26 Deployer duties | Use per instructions, competent oversight, monitoring, log retention, inform workers' representatives and affected people (26(7), 26(11)) | Oversight roles enforced in code; logs kept | Gap: informing affected people, monitoring and retention are organisational |
| Art. 27 Fundamental-rights impact assessment | Where required for certain deployers | — | Gap: not done |
| Art. 43 and 49 Conformity assessment, registration | Before placing on the market or putting into service | — | Gap: not applicable to a reference build; would be required |
| Art. 72 and 73 Post-market monitoring, serious incidents | A monitoring plan and incident reporting | — | Gap: no live monitoring or incident process |
| Art. 86 Right to explanation | Affected people can get an explanation of a decision | Every routing reason is a code template; the evidence pack holds the values each decision rests on | Partial: no process to give the claimant an explanation |

**Telling the person affected.** Art. 26(11) asks deployers to inform people subject to Annex III
decisions that an AI system is used. Nothing in the claims workflow tells the claimant an AI
prepared the claim. A gap for a real deployment in scope.

## Fairness

The claims and complaint examples have counterfactual checks (name swap for claims, state and ZIP
for complaints, HM-14, HM-28). The claims name swap has no published result yet, and the
complaint check is structural. Neither has an adverse-impact or four-fifths analysis: the
synthetic claims carry no protected attributes to group by. A real deployment would measure
selection rates by group on live outcomes; listed as a gap in the
[readiness checklist](readiness-checklist.md).
