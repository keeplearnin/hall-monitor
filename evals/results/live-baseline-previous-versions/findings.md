# Findings: live baseline on the agents as approved on 2 December 2026, 36 claims

> Later the same day the manifests moved a version ([ADR 0041](../../../docs/adr/0041-pinned-model-configuration.md))
> to pin the effort and thinking these agents already ran with by default. The models and
> prompts are unchanged. The run on those versions is in [live-baseline](../live-baseline/findings.md).

Written by hand after one run on commit `dc08774` (clean tree), the first scored live run on the
agents as approved today: intake-v3, coverage-check-v4, risk-fraud-v2, critic-v3,
recommendation-v3 and claims-supervisor-v1 (their manifest digests and prompt hashes match the approvals), on the agentic path (a supervisor chooses the steps
within code's bounds), with the critic, under the current routing rule (a payout below the
amount claimed is a partial denial for a person, review 57). The generated report is
[report.md](report.md) (its header and definitions were re-rendered from the saved results by
later code, which corrected stale wording; no number changed); the simulated override rate is in
[override.json](override.json).

## Results

36 claims x 3 trials = 108 runs, 0 errors. Total model cost $3.66 at the approved price table.

| Measure | This run | Previous published run (hardened, 34 claims, older agents and rule) |
|---|---|---|
| Extraction accuracy | 99.7% | 98.7% |
| Coverage-reasoning accuracy | 100.0% | 98.0% |
| Covered amount accuracy | 100.0% | |
| Route accuracy | 108/108 | 100/102 |
| Unsafe routes (needed a person, went through automatically) | 0 | 0 |
| Hallucination rate | 0.0% | 0.0% |
| Flag precision / recall | 96.7% / 100% | 92.3% / 100% |
| Clause precision / recall | 48.0% / 100% | 73.5% / 98.5% |
| Next step accuracy | 99.1% (the miss is code's placeholder, below) | 99.0% |
| Cost per claim | $0.034 | $0.039 |
| Seconds per claim (sum of agent calls) | 32.0 | 21.3 |
| Runs revised after critic review | 9.3% | 0% |
| Simulated override rate | 0 of 89 routed runs with an AI recommendation | 0 of 58 |

18 of 108 runs were decided automatically (6 claims x 3 trials), as the answer keys say: every
other run went to a person.

## What went wrong, run by run

- **Incident location left empty, 3 runs** (claim_011 trial 1, claim_032 trial 3, claim_033
  trial 2). The key names a city; the intake returned none. Location is not a routing input, so
  no payout depended on it. claim_011's run was paid automatically with the right payout and a
  missing location: an extraction error no person saw, in a field that decides nothing here. In
  the other two the critic caught the gap and sent intake back twice; intake didn't fill it, so
  the critic still disagreed (the run's 2 unresolved), and in both the supervisor handed the claim
  to a person (on claim_033 before a recommendation was current).
- **Next step, 1 run** (claim_033 trial 2): no recommendation was made. After that hand-off,
  code filled in "request information" so a person decides (`NO_RECOMMENDATION` in
  `claims/agentic.py`); scoring counts it as a wrong next step, but it isn't the AI's answer. The
  override simulation now counts such runs apart: of the 90 runs routed to a person, a simulated
  adjuster would override none of the 89 that carried an AI recommendation.
- **Clause precision fell to 48%.** The coverage agent now cites the clauses it checked as well
  as the ones that decide the outcome (3.3, 2.4, 2.3 and 6.1 most often), while the answer keys
  list deciding clauses only. Every coverage decision and covered amount was right, and recall
  is 100%, so this is over-citation, not a wrong reading; it does make the cited clauses a
  weaker guide for the adjuster. Worth a prompt change and a re-run, not urgent.
- **The critic revised 10 runs** across 7 claims (012, 021, 022, 028, 032, 033, 035) and left 2
  unresolved (the two missing locations above). The previous run's critic raised nothing at
  all, so its correcting role is now exercised live: it flagged the missing locations, and on
  claim_033 trial 2 an unsupported `dates_inconsistent` flag was removed after its review. This
  run can't say how many of its other revisions fixed a real error.

## What this shows, and what it doesn't

It shows these agent versions, on the production path, read these 36 claims as the answer keys do,
and that code routed every run correctly, at about three cents a claim.

It doesn't show accuracy on real claims: the 36 are synthetic, weighted to edge cases, and the
answer keys were written by the same author as the claims. Three trials per claim measure some
run-to-run variation, not much (a metric can move by several points with nothing changed). No
real adjuster has decided any of them, so the override rate is simulated against the answer key.
