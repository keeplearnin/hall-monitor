# ADR 0001: A code rule, not a model, decides who decides

- **Status:** Accepted (milestone 2, hardened after the first code review); extended by
  [ADR 0045](0045-limits-and-fraud-signals-in-code.md), which adds the schedule of benefits and
  code's own fraud signals and moves the document checks to `claims/documents.py`
- **Control:** [HM-04](../controls.md#hm-04)

## Context

Every claim ends either in an automatic payment or with a human adjuster. If a model made that
call, a persuasive claim, a prompt injection or a plain model error could talk a claim past
review, and nobody could state the rule an auditor would be checking against.

## Decision

`route_claim` in [`claims/routing.py`](../../hall_monitor/claims/routing.py) is ordinary
Python. A claim goes automatically only when every one of these is false: the recommendation
isn't "pay", nothing is covered, the payout exceeds the amount claimed, the payout is above
$2,500 (`ADJUSTER_PAYOUT_THRESHOLD_USD`), there is any fraud flag or non-low risk, the critic
still disagrees or changed a decision field, or the claim text addresses the AI. Facts are also
checked against the policy record: the claim goes to a person if the claimant isn't the insured
(names compared ignoring case, accents and punctuation), the incident date is missing or outside
the coverage period, there is no policy record, or the claim isn't in USD. The claim documents
must name the policy number and the claimant, and no other policy number; a policy number the
claim doesn't name is never looked up, so an agent can't point the claim at another customer's
policy without a person checking (review 46). An attachment must name the claimant as the
person the expense was for ("Patient:", "Passenger:", "Guest:" and the like; not an owner or
payer label), and the incident date must appear in what the claimant sent. The amounts are traced
too: each claimed item must match its own occurrence of that figure in the claim documents, the
total claimed must appear in them as well, and the items must add up to the total. Only a
figure the documents mark as US dollars counts ($, US$ or USD beside it on the same line, with no
other currency code or symbol, and no minus sign touching the mark, next to it), and never part of
a date, a time or a reference. Another currency is recognised before the mark or after the figure:
any three-capital code but USD, and a list of dollar and peso codes, prefixes and names in any case
(HK, NZ, cad, Cdn, Canadian and the like), with any spaces or punctuation between. The list is a
backstop, not a currency parser; HM-04's gaps list what it misses and what it refuses wrongly. An item invented,
inflated, counted twice or copied from a total line then goes to a person even when coverage pays it in full, because the new total isn't in the
documents. A year or a time read as the whole claim goes to a person because it isn't written
as dollars, and so does a claim written as EUR 450, CAD $450, HK $450, (CAD) $450 or $450 cad
that the intake labels USD. When the documents name another currency
anywhere (a sign or code, or a name next to a figure or after a header such as "all amounts in
CAD"), only figures marked USD or US$ count. A refund in brackets that stands alone at the end of
its line, or sits on a line saying refund, credit or return, doesn't count. A bare "$" meant as
another currency when no other currency is named anywhere, or a currency outside the fixed list,
still counts as USD (HM-04 gaps). (The first version of the trace
matched bare figures, and a review found that a year from a date, taken as the only item, the
total and the payout, traced and was paid automatically on all 16 automatic test claims.) In the workflow,
documents already filed under another claim ID on the same policy go to an adjuster
(`duplicate_documents`), matched on a keyed hash of the attachments scoped by the policy numbers
in the claim as sent; evals and a direct triage keep no log, so they don't run this check (HM-04
gaps). A claim the pipeline couldn't finish always goes to a person
(`route_stopped`).

The rule checks the facts behind a decision, not only the labels. A review found the first
version trusted the coverage label; a claim paying $0 labelled "covered" would have gone
through. It now checks the amounts as well. Phase B's fault-injection tests
(`tests/test_agent_faults.py`) bend each agent's answer on every automatically routed test claim
and found that invented amounts passed; the amount trace was added for that. The first version
only asked whether each figure appeared anywhere, and the pre-PR review showed a duplicated item
or a total line counted as an item still passed; tracing the total closed that.

What it can't catch is a wrong answer that agrees with every fact it checks. Since ADR 0045 code
holds the payout to the schedule of benefits and finds three fraud signals itself, so what is
left is judgement: a coverage step that ignores the 72-hour rule, depreciation or an exclusion
but pays within the ceiling, or a risk step that misses a signal code doesn't check (an earlier
claim in the history, inconsistent dates). Tests pin both as known limits; the critic, the evals
and the adjuster are what stand against them. The amount trace has a limit too: a figure written in both the narrative and
a receipt counts as two occurrences, so a wrong set of items whose total happens to appear in the
documents would pass it.

## Alternatives considered

- **Let the recommender choose the route.** Rejected: it can be argued with, and its reasons
  can't be tested exhaustively.
- **A confidence score threshold.** Rejected: model confidence isn't calibrated for this, and a
  threshold on it is hard to defend to an auditor.

## Consequences

- The rule is short enough to read in a minute and is tested case by case
  (`tests/test_pipeline.py`), and the eval checks every route against the answer key.
- It is conservative by design: about 58% of test runs went to a person, and since review 57
  30 of the 36 answer keys do, because a payout below the amount claimed is a partial denial
  that a person makes, however small the shortfall (a deductible or a cap included). The test
  claims are weighted towards edge cases, so the production rate is unknown. A deployment that
  wants small policy-term shortfalls handled automatically would need those terms computed in
  code first, so the shortfall is the policy's and not the model's.
- Changing the threshold is a code change: CI runs the tests and the eval gate on it like any
  other; since 14 December 2026 `main`'s ruleset requires them to pass before a merge, though it
  requires no approving review (one maintainer, ADR 0047).

## Evidence

No claim that needed a person went through automatically in 204 scored runs, under the rule
as it was then (since review 57 a partial payment needs a person too, and 28 of those runs
would now go to one)
([hardened findings](../../evals/results/hardened-critic/findings.md)). On the ADR 0045 rule and the
agents of 2 December 2026 (before review 67 batch 2, not yet re-scored), none of 108 runs went through automatically when it needed a person
(107 routed as the answer keys say; 1 went to a person after the critic changed a risk flag; scored
on the rule with the schedule of benefits and code's fraud signals, ADR 0045)
([live baseline](../../evals/results/live-baseline/findings.md)); the eval gate fails CI if
`unsafe_routes` is ever above 0.
