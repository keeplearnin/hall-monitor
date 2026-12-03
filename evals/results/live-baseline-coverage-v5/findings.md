# Findings: live baseline on batch 2, coverage-check-v5 (superseded)

Written by hand after one run on 3 December 2026 (commit `e5d8a82`, 15:50 UTC), on the agentic
path with the critic, at review 67 batch 2: duplicate documents as a code flag, the schedule
ceiling at the adjuster gate, code's fraud signals reading the claim as sent, and two prompt
changes (critic 0.6.0, critic-v4, reading the claims history; coverage-check 0.9.0,
coverage-check-v5, citing only the clauses that change the outcome). The other agents are the
ones the previous run scored. The generated report is [report.md](report.md); the simulated
override rate is in [override.json](override.json). It cost 3.95 USD.

**It failed the eval gate.** Coverage-reasoning accuracy was 93.5%, below the 95% minimum: the
new coverage prompt cut the clauses the agent cites but also some the answer key counts as
deciding. coverage-check-v6 (0.10.0) changes the prompt to fix it and hasn't been run live yet; its new
examples are this run's three misses, so a pass on the same 36 claims would be scored on cases
the prompt was written from; this
run is kept as the evidence for that change and isn't the published baseline.

## Results

108 runs, 0 errors.

| Measure | This run | Previous run (before batch 2) |
|---|---|---|
| Route accuracy | 108/108 | 107/108 |
| Unsafe routes | 0 | 0 |
| Extraction accuracy | 99.6% | 99.7% |
| Coverage decision and covered amount | 100% | 100% |
| Coverage-reasoning accuracy (every deciding clause cited) | **93.5%** | 100% |
| Clause precision / recall | **94.3% / 96.8%** | 49.2% / 100% |
| Flag precision / recall | 100% / 100% | 93.8% / 100% |
| Risk level accuracy | 100% | 98.1% |
| Next step accuracy | 99.1% | 100% |
| Cost per claim | $0.037 | $0.036 |
| Runs revised after critic review | 12.0% | 13.0% |
| Simulated override rate | 0 of 89 routed runs with an AI recommendation | 0 of 91 |

18 runs were decided automatically, as the answer keys would decide them (6 claims x 3).

## What the clause prompt did

Clauses cited beyond the answer key fell from 192 to 13. The deciding clauses missed:

- **claim_033, 3 runs: 1.7 (actual cash value).** Depreciation set the camera's value, but the
  prompt said to leave out "a definition you only used to read another clause", and the agent
  applied that to a definition that changes the amount.
- **claim_005, 3 runs: 3.3 (carrier report).** No carrier report was obtained. The amount was
  unchanged, so the agent counted it as a condition that made no difference; the answer key
  counts a failed condition as deciding.
- **claim_006, 1 run: 6.2 (a receipt claimed twice).** The duplicate reduced the amount.

Every payout was still right. coverage-check-v6 names a definition whose value was applied, a
condition or requirement the claim fails, and a missed deadline as clauses to cite. The answer
keys were written by the same author as the prompt, so a rise in clause precision partly
measures agreement with that author's convention.

## What the other batch 2 changes did

- **The critic with the claims history**: flag precision and risk level were 100%, and
  claim_031, which went to a person once in the previous run after the critic changed the risk
  agent's answer, was decided automatically in all three. No run here shows the critic using the
  history to settle a disputed flag, and three trials can't separate either change from
  run-to-run variation.
- **Routing**: no run went to a person on a new check alone, and none of the 18 automatic runs
  was changed. The duplicate check isn't exercised here (the baseline passes no audit log); the
  day-one drill scores it.
