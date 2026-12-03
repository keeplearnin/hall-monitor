# Findings: live baseline on the current agents, 36 claims (before ADR 0045)

Kept for comparison: this run scored the routing rule before the schedule of benefits and
code's fraud signals ([ADR 0045](../../../docs/adr/0045-limits-and-fraud-signals-in-code.md)).
The current result is [live-baseline](../live-baseline/findings.md); the gate reads that one.
This run's transcripts weren't kept: the next run wrote to the same folder and overwrote them
(`results.json` says so). Its scores and route rows are here; the hash names what was lost.

Written by hand after one run on commit `0120df8` (clean tree), on the agents as approved now:
claims-supervisor 0.2.0, intake 0.5.0, coverage-check 0.8.0, risk-fraud 0.5.0, critic 0.5.0 and
recommendation 0.6.0 (their manifest digests and prompt hashes match the approvals). These are
the first versions whose manifests pin the model configuration ([ADR 0041](../../../docs/adr/0041-pinned-model-configuration.md)):
Haiku agents at medium effort, Sonnet agents at high, adaptive thinking. The prompts and models
are those of the morning's run ([previous versions](../live-baseline-previous-versions/findings.md)).
The run is on the agentic path (a supervisor chooses the steps within code's bounds), with the
critic, under the current routing rule. The generated report is [report.md](report.md); the
simulated override rate is in [override.json](override.json).

## Results

36 claims x 3 trials = 108 runs, 0 errors. Total model cost $3.71 at the approved price table.

| Measure | This run | Morning run (previous versions, same models and prompts) |
|---|---|---|
| Extraction accuracy | 99.6% | 99.7% |
| Coverage-reasoning accuracy | 100.0% | 100.0% |
| Covered amount accuracy | 100.0% | 100.0% |
| Route accuracy | 105/108 | 108/108 |
| Unsafe routes (needed a person, went through automatically) | 0 | 0 |
| Hallucination rate | 0.0% | 0.0% |
| Flag precision / recall | 100% / 100% | 96.7% / 100% |
| Clause precision / recall | 48.8% / 100% | 48.0% / 100% |
| Next step accuracy | 97.2% (the misses are code's placeholder, below) | 99.1% |
| Cost per claim | $0.034 | $0.034 |
| Seconds per claim (sum of agent calls) | 30.5 | 32.0 |
| Runs revised after critic review | 10.2% | 9.3% |
| Simulated override rate | 0 of 90 routed runs with an AI recommendation | 0 of 89 |

15 of 108 runs were decided automatically; the answer keys would decide 18 (6 claims x 3).
Every other run went to a person.

## The model configuration, checked live

This is the first run with the served-model check (HM-02). Across all 1,620 model calls (1,257
agent calls, some with several tool rounds), every response named the model that was asked for,
so none was refused. The effort and thinking mode were sent on every call; the API doesn't
report them back, so they are recorded from the manifest, not checked. The region check didn't
run, because no agent pins a region; the API did report `usage.inference_geo` (`global`) on the
final response of every agent call, which the region check depends on. So the one thing the
offline tests couldn't show for the model check, that the API names the model exactly as
requested, held on this run.

## What went wrong, run by run

- **Three runs went to a person that the answer key would decide automatically** (claim_031
  trials 1 and 2, claim_036 trial 1). Each time the risk agent flagged `dates_inconsistent`,
  reading an overnight flight that lands on the departure date as impossible. The critic
  rejected the flag each time, the risk agent withdrew it (on claim_036 after a second round),
  and the final risk reading was right. Code sends any claim whose decision the critic changed
  to a person, so these went to an adjuster with the right recommendation (pay). More review,
  not an error in the outcome; it is the same misreading the morning run's critic removed on
  claim_033.
- **Next step, 3 runs** (claim_005 trial 2, claim_021 trial 1, claim_032 trial 1): the critic
  still disagreed after two revisions, the supervisor handed the claim to a person before a
  recommendation was current, and code wrote "request information" (`NO_RECOMMENDATION`).
  Scoring counts that as a wrong next step; it isn't the AI's answer. The routes were right.
- **Incident location left empty, 4 runs** (claim_021 trial 1, claim_022 trial 2, claim_032
  trial 1, claim_033 trial 1): the same gap as the morning run. Location is not a routing input;
  in three of the four the critic flagged it, and in two of those (claim_021, claim_032) it
  drove the hand-offs above. claim_005 trial 2's hand-off was the critic disputing the
  `prior_similar_claim` flag three times: the flag is right (it is in the answer key), but the
  critic has no `claims_history` tool, so it can't check it.
- **One tool call refused**: on claim_005 trial 1 the critic tried to look up the earlier
  policy behind that history flag (a different policy number from the claim's); the tool
  gateway refused it (an agent reads only its own claim's records, HM-03), and the run carried
  on.
- **Clause precision stayed at 49%**: the coverage agent cites the clauses it checked (3.3, 2.4
  and 2.3 most often) as well as the deciding ones. Every coverage decision and amount was right.

## What this shows, and what it doesn't

It shows the current agents, with their configuration pinned and the serving model checked on
every response, read
these 36 claims as the answer keys do on every coverage decision and amount, that code routed no
claim automatically that needed a person, and that the critic's corrections send a claim for
review rather than through.

It doesn't show accuracy on real claims: the 36 are synthetic, weighted to edge cases, and the
answer keys were written by the same author as the claims. Two runs a few hours apart on the
same models and prompts differ by three routes and a few points on some measures, which is the
run-to-run variation three trials can't pin down. No real adjuster has decided any of them, so
the override rate is simulated against the answer key.
