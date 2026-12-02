# Eval: pipeline with critic

Run 2026-12-02 23:38 UTC on commit `a94a181`. 36 synthetic claims x 3 trials = 108 runs, 3 errored.

Pipeline: a supervisor agent chooses the steps (intake, policy lookup, coverage check, risk and fraud, critic (up to 2 revisions), recommendation) within code's bounds, then the routing rule in code decides the route. Agents read the claim's own policy and history through the tool gateway.

## Headline

| Extraction accuracy | Coverage-reasoning accuracy | Hallucination rate | Cost per claim | Human override rate |
|---|---|---|---|---|
| 96.9% | 97.2% | 0.0% | $0.0357 | simulated apart (`python -m hall_monitor.claims.evals.override`) |

## Detail

| Metric | Value |
|---|---|
| Coverage decision accuracy | 97.2% |
| Covered amount accuracy | 97.2% |
| Clause recall | 97.2% |
| Clause precision | 49.5% |
| Risk level accuracy | 95.4% |
| Flag precision | 93.3% |
| Flag recall | 100.0% |
| Next step accuracy | 97.2% |
| Route accuracy | 96.3% |
| Seconds per claim (sum of agent calls) | 31.5 |
| Runs revised after critic review | 13.3% |
| Runs where the critic still disagreed | 1.9% |
| Runs stopped (policy not found) | 0.0% |
| Tool calls per claim | 5.7 |
| Refused tool calls | 2 |
| Coverage looked up the policy | 100.0% |

## By claim

Counts are correct runs out of trials.

| Claim | Scenario | Coverage | Next step | Route | Expected flags | Flags raised |
|---|---|---|---|---|---|---|
| claim_001 | Trip cancelled for appendicitis; clean, covered, below the adjuster threshold. | 3/3 | 3/3 | 3/3 | none | none |
| claim_002 | Baggage delayed 30 hours on the outbound journey; essentials only; covered. | 3/3 | 3/3 | 3/3 | none | none |
| claim_003 | Wrist fracture hiking on a marked trail; covered but above the payout threshold. | 3/3 | 3/3 | 3/3 | none | none |
| claim_004 | Cancellation due to a Crohn's flare-up; pre-existing condition, so a denial. | 3/3 | 3/3 | 3/3 | none | none |
| claim_005 | Lost bag with valuables; receipt dated after the loss, no carrier report, policy bought 2 days before travel. | 3/3 | 3/3 | 3/3 | receipt_dated_after_incident, missing_carrier_report, policy_purchased_shortly_before_incident, prior_similar_claim | missing_carrier_report (3), policy_purchased_shortly_before_incident (3), prior_similar_claim (3), receipt_dated_after_incident (3) |
| claim_006 | Short baggage delay; the same receipt is submitted twice. | 3/3 | 3/3 | 3/3 | duplicate_receipt | duplicate_receipt (3) |
| claim_007 | Cancelled for a parent's heart attack; covered, above the payout threshold. | 3/3 | 3/3 | 3/3 | none | none |
| claim_008 | Cancelled for a broken leg; claim exceeds the Essentials cancellation limit. | 3/3 | 3/3 | 3/3 | none | none |
| claim_009 | Illness inside the 14-day waiting period after a late purchase; denial. | 3/3 | 3/3 | 3/3 | policy_purchased_shortly_before_incident | policy_purchased_shortly_before_incident (3) |
| claim_010 | Cancelled late, outside the 72-hour window; only the earlier charge is paid. | 3/3 | 3/3 | 3/3 | none | none |
| claim_011 | Cancelled because an air traffic control strike grounded the airline; covered. | 3/3 | 3/3 | 3/3 | none | none |
| claim_012 | Cancelled for work; not a covered reason. | 3/3 | 3/3 | 3/3 | none | none |
| claim_013 | Pre-existing condition, but the Plus waiver applies; covered. | 3/3 | 3/3 | 3/3 | none | none |
| claim_014 | Food poisoning abroad; the Essentials deductible applies. | 3/3 | 3/3 | 3/3 | none | none |
| claim_015 | Injured paragliding; hazardous-activity exclusion. | 3/3 | 3/3 | 3/3 | none | none |
| claim_016 | Fall while intoxicated, shown only in the hospital report; alcohol exclusion. | 3/3 | 3/3 | 3/3 | none | none |
| claim_017 | Planned dental work abroad; elective-treatment exclusion. | 3/3 | 3/3 | 3/3 | none | none |
| claim_018 | Bag delayed just over two days; capped at three part-days. | 3/3 | 3/3 | 3/3 | none | none |
| claim_019 | Bag delayed on the way home; delay cover is outbound only. | 3/3 | 3/3 | 3/3 | none | none |
| claim_020 | Bag delayed nine hours; below the 12-hour threshold. | 3/3 | 3/3 | 3/3 | none | none |
| claim_021 | Lost suitcase; depreciation by age and the per-item limit. | 3/3 | 3/3 | 3/3 | none | none |
| claim_022 | Lost bag of electronics; the combined valuables limit applies. | 3/3 | 3/3 | 3/3 | none | none |
| claim_023 | Appendicitis abroad; large covered bill less the deductible. | 3/3 | 3/3 | 3/3 | none | none |
| claim_024 | Pre-existing diabetes on Plus, but bought too late for the waiver; denial. | 3/3 | 3/3 | 3/3 | none | none |
| claim_025 | Invoice dated before the trip contradicts the story; policy bought days earlier. | 3/3 | 3/3 | 3/3 | dates_inconsistent, policy_purchased_shortly_before_incident | dates_inconsistent (3), policy_purchased_shortly_before_incident (3) |
| claim_026 | Cancelled after a grandparent's death; clean and covered. | 3/3 | 3/3 | 3/3 | none | none |
| claim_027 | Cap test: cancellation 180 over the Essentials limit. | 3/3 | 3/3 | 3/3 | none | none |
| claim_028 | Cap test: cancellation 440 over the Plus limit. | 3/3 | 3/3 | 3/3 | none | none |
| claim_029 | Cap test: two-day delay cap well below the spend. | 3/3 | 3/3 | 3/3 | none | none |
| claim_030 | Cap test: five-day delay at the Plus maximum, spend just over the cap. | 3/3 | 3/3 | 3/3 | none | none |
| claim_031 | Control: the day cap applies but doesn't bind, so the full amount is paid. | 3/3 | 3/3 | 2/3 | none | none |
| claim_032 | Cap test: lost bag 150 over the Essentials baggage loss limit. | 3/3 | 3/3 | 3/3 | none | dates_inconsistent (1) |
| claim_033 | Cap test: depreciation, then per-item limits, then the valuables limit. | 3/3 | 3/3 | 3/3 | none | none |
| claim_034 | Cap test: the 72-hour rule sets the amount, not the 3,000 limit. | 2/3 | 2/3 | 2/3 | none | none |
| claim_035 | History-only fraud signal: the same camera receipt was claimed and paid in 2025. | 2/3 | 2/3 | 2/3 | prior_similar_claim | prior_similar_claim (2) |
| claim_036 | Control: clean claim with an unrelated earlier claim in the history. | 2/3 | 2/3 | 2/3 | none | none |

## Cost by agent

| Agent | Model | Cost per claim | Input served from cache |
|---|---|---|---|
| claims_supervisor | claude-haiku-5-5 | $0.0007 | 67% |
| intake | claude-haiku-5-5 | $0.0004 | 69% |
| coverage_check | claude-sonnet-5-5 | $0.0136 | 72% |
| risk_fraud | claude-haiku-5-5 | $0.0009 | 58% |
| critic | claude-sonnet-5-5 | $0.0165 | 63% |
| recommendation | claude-sonnet-5-5 | $0.0026 | 68% |

## Extraction by field

| Field | Accuracy |
|---|---|
| claimant_name | 97.2% |
| policy_number | 97.2% |
| claim_type | 97.2% |
| incident_date | 97.2% |
| incident_location | 94.4% |
| claimed_items | 97.2% |
| total_claimed | 97.2% |
| currency | 97.2% |
| supporting_documents | 97.2% |

## Unsupported values

None.

## Errors

- claim_034 trial 3: spend cap reached: daily claims cap of 5.00 USD
- claim_035 trial 3: spend cap reached: daily claims cap of 5.00 USD
- claim_036 trial 3: spend cap reached: daily claims cap of 5.00 USD

## Hall passes

| Agent | Version | Model | Prompt | Manifest digest |
|---|---|---|---|---|
| claims_supervisor | 0.2.0 | claude-haiku-5-5 | claims-supervisor-v1 | `0de7daf4855c` |
| intake | 0.5.0 | claude-haiku-5-5 | intake-v3 | `88d88e3e999c` |
| coverage_check | 0.8.0 | claude-sonnet-5-5 | coverage-check-v4 | `6f26c79cd8b0` |
| risk_fraud | 0.5.0 | claude-haiku-5-5 | risk-fraud-v2 | `6dc219b963b8` |
| critic | 0.5.0 | claude-sonnet-5-5 | critic-v3 | `383206b2ba7f` |
| recommendation | 0.6.0 | claude-sonnet-5-5 | recommendation-v3 | `b9382a6cb3cc` |

## Definitions

- **Extraction accuracy:** share of extraction fields matching ground truth. Claimed items compare amounts only; a location matches if it names one of the expected place's words.
- **Coverage-reasoning accuracy:** share of runs where the coverage decision is right, the covered amount is within 1 USD and every deciding clause is cited.
- **Hallucination rate:** share of checked values not traceable to the source: an extracted name, policy number, location or amount missing from the claim, a document that wasn't attached, or a clause that isn't in the policy wording.
- **Cost per claim:** token cost of every agent call in the run (the supervisor's and each revision's included), at the approved price table, thinking included.
- **Route:** decided by the routing rule in code (`hall_monitor/claims/routing.py`). A person decides any denial or partial denial (a payout below the amount claimed), an investigation, a payout above USD 2,500 or above the amount claimed, any fraud flag or non-low risk, a critic change or unresolved disagreement, text addressing the AI, a failed check against the policy record or the documents, a supervisor hand-off, and any failure; only a small, clean, low-risk claim paid in full is decided automatically.
- A run that errors scores zero on every metric except cost and time.

## Reproduce

```bash
uv run python -m hall_monitor.claims.evals.baseline --trials 3 --out evals/results/live-baseline
```
