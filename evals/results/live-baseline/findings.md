# Findings: live baseline on the routing rule with the schedule of benefits in code

*Stale since review 67 batch 2, which changed the routing code, the critic and the coverage
agent; the eval gate says so. It is the latest run that passed the gate.*

Written by hand after one run of the current agents on the routing rule of
[ADR 0045](../../../docs/adr/0045-limits-and-fraud-signals-in-code.md): the payout held to the
schedule of benefits in code, three fraud signals code finds itself, and the document checks in
their own pinned module. The agents are the same as in the previous run (`0120df8`, 18:16 UTC: claims-supervisor
0.2.0, intake 0.5.0, coverage-check 0.8.0, risk-fraud 0.5.0, critic 0.5.0, recommendation 0.6.0;
digests and prompt hashes match the approvals). The run is on the agentic path with the critic.
The generated report is [report.md](report.md); the simulated override rate is in
[override.json](override.json).

**Two sittings, one result.** The first sitting (commit `a94a181`, 2 December, finished 23:38 UTC) ran 105
of 108 runs; the daily claims cap (5 USD) refused the last three as open reservations peaked
above it, as the runbook warns. Those three (claim_034, claim_035 and claim_036, trial 3) were
run again with `--resume` at commit `4448f41` twenty minutes later, once the three fitted under
the same day's cap with no reservations open,, which adds only the resume option and the first
sitting's results. `--resume` refuses unless the routing code, the approved agents and the
settings match the earlier sitting; they did (`meta.resumed` names both). Total model cost
3.88 USD: 3.75 for the first sitting, 0.13 for the second.

## Results

108 runs, 0 errors.

| Measure | This run | Previous run (`0120df8`, same agents, the routing rule before ADR 0045) |
|---|---|---|
| Extraction accuracy | 99.7% | 99.6% |
| Coverage-reasoning accuracy | 100.0% | 100.0% |
| Covered amount accuracy | 100.0% | 100.0% |
| Route accuracy | 107/108 | 105/108 |
| Unsafe routes (needed a person, went through automatically) | 0 | 0 |
| Hallucination rate | 0.0% | 0.0% |
| Flag precision / recall | 93.8% / 100% | 100% / 100% |
| Risk level accuracy | 98.1% | 100.0% |
| Clause precision / recall | 49.2% / 100% | 48.8% / 100% |
| Next step accuracy | 100.0% | 97.2% |
| Cost per claim | $0.036 | $0.034 |
| Seconds per claim (sum of agent calls) | 31.5 | 30.5 |
| Runs revised after critic review | 13.0% | 10.2% |
| Simulated override rate | 0 of 91 routed runs | 0 of 90 |

17 of 108 runs were decided automatically; the answer keys would decide 18 (6 claims x 3). Every
other run went to a person.

## What the new checks did

- **The schedule of benefits** named its ceiling on 60 runs across 20 claims: every capped
  claim, each time with the partial denial or denial the coverage agent's own payout already
  raised. No coverage payout was above the ceiling, because every coverage amount was right.
- **Code's fraud signals** fired on 12 runs across 4 claims (claim_005 and claim_009, a policy
  bought days before the incident; claim_006, the receipt filed twice; claim_025), each time
  alongside the risk agent's own flag.
- **None of the 17 automatic runs, and none of the six clean claims, was sent to a person by a
  new check.** No run went to a person on a new check alone.

So on these claims the new checks agreed with the agents everywhere; their value is the case the
agents get wrong, which the offline fault tests cover (`tests/test_payable_in_code.py`,
`tests/test_code_fraud_signals.py`).

## The model configuration, checked live

Across 1,656 model calls (1,282 agent calls, some with several tool rounds) every response named
the model that was asked for. The API reported `usage.inference_geo` (`global`) on every agent
call; no agent pins a region, so the region check didn't run.

## What went wrong, run by run

- **One run went to a person that the answer key would decide automatically** (claim_031 trial
  2): the critic changed the risk agent's flags and level, and code sends any critic change to a
  person. More review, not an error in the outcome.
- **One flag the answer key doesn't have** (claim_032 trial 1, `dates_inconsistent`), on a
  claim that goes to a person anyway; the critic still disagreed after two revisions and the
  supervisor handed it over.
- **Risk level, 2 runs** (claim_025 trial 1, claim_032 trial 1); both routes were right.
- **Clause precision stayed at 49%**: the coverage agent cites the clauses it checked as well as
  the deciding ones. Every coverage decision and amount was right.
- **Three tool calls refused** by the gateway (an agent reads only its own claim's records,
  HM-03); the runs carried on.

## What this shows, and what it doesn't

It shows the routing rule with the schedule of benefits and code's fraud signals sending no
clean claim to a person and no claim that needed one through, on the current agents, across
three trials of 36 claims; and that the agents still read every coverage decision and amount as
the answer keys do.

It doesn't show accuracy on real claims: the 36 are synthetic, weighted to edge cases, and the
answer keys were written by the same author as the claims. Two runs five hours apart on the same
agents differ by two routes and a few points on some measures, which three trials can't pin
down. The result comes from two sittings twenty minutes apart on the same code and agents. No real
adjuster has decided any of them, so the override rate is simulated against the answer key.
