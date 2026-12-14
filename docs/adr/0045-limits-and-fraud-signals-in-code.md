# ADR 0045: Code computes the payable ceiling and its own fraud signals; the document checker is frozen

- **Status:** Accepted
- **Control:** [HM-04](../controls.md#hm-04), extending [ADR 0001](0001-routing-decided-in-code.md)

## Context

An architect's review found two places where automatic payment trusted one agent alone:

1. **Policy limits.** The routing rule checked the coverage agent's payout against the amount
   claimed and $2,500, but never against the schedule of benefits. A coverage step that ignored a
   limit (the Essentials medical deductible, a baggage delay's daily amount, the per-item loss
   limit) and paid the whole claim within those bounds went through automatically. A test pinned
   it as a known limit.
2. **Fraud.** Code routed on the risk agent's flags but found none itself, so a risk step that
   missed a policy bought days before the incident, or a receipt filed twice, left nothing
   between the claim and automatic payment.

The review also found the routing rule mixed two jobs: the decision (a short list of conditions
an auditor reads) and several hundred lines of document reading (names, dates, currency marks),
so a regular-expression change looked like a change to the rule, and nothing showed what it did
to the claims.

## Decision

The rule reads three code checks, each in its own module:

- **The schedule of benefits** ([`claims/benefits.py`](../../hall_monitor/claims/benefits.py)).
  The policy wording's schedule is a table in code, and a test reads the wording and compares.
  From the plan (the policy record), the claim type and items (the intake's, traced to the
  documents) and, for a baggage delay, the arrival and delivery times on the carrier's report,
  code computes the most the policy can pay on this claim alone (the schedule is per person per
  trip, and code doesn't see earlier claims on the same trip): the trip cancellation or medical limit, less the
  Essentials deductible; the daily delay amount for each full or part day past 12 hours, up to the
  maximum days; each lost item at most the per-item limit, up to the baggage loss limit. A claim
  whose ceiling is below the amount claimed goes to a person, and so does a payout above the
  ceiling, or a claim whose ceiling code can't compute (a carrier report without one readable
  arrival and delivery time). On all 36 synthetic claims the ceiling is never below the answer
  key's payout, and the six that should pay automatically still do.
- **Fraud signals code finds itself**
  ([`claims/fraud_signals.py`](../../hall_monitor/claims/fraud_signals.py)): the policy bought 14
  days or fewer before the incident date, the claim submitted 90 days or more after it by the UTC
  date (clause 6.1 allows 90; counting day 90 keeps a time zone from hiding a late claim; the
  rule needs the submission date and goes to a person without it), and a receipt or invoice
  number written more than once, or the same two document lines with money on them twice (an
  unnumbered receipt attached twice). The risk agent's duplicate definition is narrower (same
  number, date and amount); code's errs towards review. The senior-adjuster rule reads code's
  flags as it reads the agent's: they are kept as codes on the routing decision, not only as
  reason text. On the synthetic claims code never raises one the answer key doesn't.
- **The document checker** ([`claims/documents.py`](../../hall_monitor/claims/documents.py)),
  moved out of the rule unchanged (the review compared both versions on 2,208 variants: the same
  reasons every time, only their order differs). One entry point, `check_documents`, reports what
  the documents do and don't support. Its findings are pinned in
  `tests/golden/document_findings.json`, with a `CHECKER_VERSION`: on the 36 claims and 10
  adversarial cases as the answer key reads them, and on each claim with a wrong extraction
  (another claimant, the date shifted or missing, another customer's policy, an inflated item or
  total, an item dropped), 293 cases in all. A change to what it reports, loosening included,
  fails a test until the file is regenerated, and the writer refuses changed findings under the
  same version, so the change arrives as a reviewed diff.

The eval gate's routing code set (ADR 0042) includes the three modules, so the claims baseline
goes stale until it is re-scored on them (since review 71 that warns rather than failing CI). A file added to the set since a result's
commit now makes that result stale; before, the gate reported its commit as missing.

## Amendment: review 67, batch 2

- **A duplicate of an earlier claim's documents is one of code's fraud flags.** The workflow's
  duplicate check (`duplicate_documents`) now adds `duplicate_receipt` to the routing decision's
  `code_flags`, so paying the same receipts again needs a senior adjuster, not only a person. The
  check is scored on the workflow's default agentic path by the day-one drill (a refiled claim
  waits for a person, and a junior adjuster's payment is refused); the claims baseline still
  passes no audit log, so its route figures don't include it.
- **The ceiling reaches the adjuster gate.** The routing decision carries the ceiling
  (`payable_ceiling_usd`) when code could compute it for a claim in USD, also when the agentic
  supervisor ended with steps missing and the rule didn't run. Paying above it needs a senior
  adjuster and a written reason, even when the payout matches the AI's: a senior may, in case
  code's ceiling is wrong, but the schedule is the contract.
- **Code's fraud signals read the claim as sent.** The agents read the redacted claim, and so do
  the document and amount checks, whose reasons list figures. The fraud signals, whose reasons
  are flag names only, read the original, so a receipt number shaped like a phone number, which
  redaction removes, is still seen twice. (The branch first gave every check the original; its
  review found an account number written like an amount then reached the routing reasons and
  the audit log, review 69.)
- **Code's findings are kept apart from the agents' conclusions.** The routing decision lists
  the reasons code's own checks found (`code_findings`); a blind evidence pack in shadow mode
  keeps them, with code's flags, so the adjuster still sees a duplicate, a claimant who isn't the
  insured or a limit the claim is over ([ADR 0039](0039-shadow-assist-auto-rollout.md)).
- **Not yet scored live.** The published claims baseline is the run before this amendment, so it
  is stale and the eval gate warns on it (review 71; it failed before). A run on 3 December routed 108 of 108 right but failed the
  gate on coverage reasoning, through the coverage prompt that ran with it
  ([findings](../../evals/results/live-baseline-coverage-v5/findings.md)); coverage-check-v6,
  written from that run's three misses to fix them, hasn't been run. It merged without a passing run (review 70).

## What stays with the agents

Said in each module and in HM-04's gaps:

- **Judgement on the amount.** The 72-hour rule and the waiting period for a cancellation,
  depreciation and the valuables limit for a loss, reasonable and customary charges, and every
  exclusion. A coverage step that ignores one of these and pays the whole claim, within the
  ceiling and $2,500, still routes automatically: `claim_010` (a late cancellation that pays
  1,070 of 1,520) is pinned as the known limit.
- **The incident date.** Both date signals read the intake's date, which the rule only checks the
  documents show somewhere. An intake that picks a later date the documents also show (the
  departure date) defeats the purchase and late-claim signals, as it already could the
  coverage-period check.
- **Earlier claims on the same trip.** The ceiling is per claim; the schedule is per person per
  trip.
- **The claim type.** It is the intake's reading. A medical claim labelled a trip cancellation is
  held to the cancellation limit, not the deductible.
- **The rest of fraud.** A receipt dated after a loss, a missing carrier report, inconsistent
  amounts or dates, and an earlier claim in the history for the same item or event. `claim_035`
  (a camera receipt claimed and paid in 2025, shown only in the history) is pinned: code doesn't
  read the history.
- **The delay times come from the document format these synthetic carrier reports use.** A
  deployment would read the carrier's own record; a report written another way sends the claim to
  a person.
- **A bundled line.** A lost-baggage line holding several articles ("Shirts 600") is held to the
  per-item limit as one item, so a genuine claim like it goes to a person.

## Alternatives considered

- **Have code compute the payout outright.** Rejected: most of what decides a payout is
  judgement (exclusions, the 72-hour rule, depreciation). A ceiling is what code can stand behind.
- **Give code the claims history for the prior-claim signal.** Deferred: the history carries
  health data, and the pipeline's own code reads only the policy record today (HM-03). A receipt
  reference match would need that read added and approved.
- **A separately versioned package for the document checker.** Rejected for now: a pinned golden
  file and a version give the same review without a release process.

## Consequences

- Eight of the ten partial claims under $2,500 that the coverage step could overpay are now caught
  by code; the other two (`claim_010`, and `claim_034` above $2,500 anyway) rest on judgement.
- The rule is about 150 lines; the document reading it used to hold is pinned by its golden file.
- Any routing change still needs a scored live re-run before it merges (ADR 0042).
