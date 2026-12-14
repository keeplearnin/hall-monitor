# ADR 0042: A published result is tied to the code it scored, and keeps scores, not transcripts

- **Status:** Accepted
- **Control:** [HM-17](../controls.md#hm-17), extending [ADR 0013](0013-published-results-and-gate.md)

## Context

The eval gate ([ADR 0013](0013-published-results-and-gate.md)) failed a result below its
threshold and flagged one scored on agent versions that are no longer approved. An architect's
review found three holes in that:

- **The routing rule could move without making a result stale.** `route_claim` and the amount
  trace decide who decides a claim, the most safety-critical code here. The gate compared only
  agent digests, so CI could pass last month's route accuracy against this month's rule.
- **A result vouched for itself.** The gate read the agent digests a result file records and
  compared them with today's approvals. Nothing tied them to the commit the run was scored at,
  so a hand-edited `results.json` could pass.
- **Staleness was all or nothing.** `stale_results: warn` applied to every check because one
  gated result (the seeded critic eval) is on an older critic, so the current claims baseline
  could also go stale with only a warning.

The review also found that the claims baseline's `results.json` held every run's full
transcript: 60,000 lines that nobody can review, which made "code-owner review of `evals/`" an
empty promise.

## Decision

- **Tied to the commit.** A result names the commit it was scored at (`meta.git_commit`), as a
  full hash in the branch's history; a ref such as `HEAD` or `main`, which moves with the
  checkout, fails (review 62). The gate reads `registry/approvals.yaml` at that commit from git history and requires the agent
  digests and prompt hashes the result records to be the ones approved there. A mismatch is a
  failure: the result says something about itself that its own commit contradicts. A commit the
  history doesn't have is a failure too. CI fetches the full history.
- **Routing is code that can go stale.** A check marked `code: routing` hashes the files in
  `gate.CODE["routing"]`: `claims/routing.py`, `claims/amounts.py`, `names.py` (the
  claimant-name match) and `claims/models.py` (the helpers routing reads), and since
  [ADR 0045](0045-limits-and-fraud-signals-in-code.md) `claims/documents.py`,
  `claims/benefits.py` and `claims/fraud_signals.py`, and since review 67 the two pipelines,
  `claims/pipeline.py` and `claims/agentic.py`, which decide what the rule reads and route a
  claim themselves when it stops or a step is missing, at the result's commit and now; if they differ,
  the result is stale, as it is when an agent changes. The claims baseline, the live injection
  eval, the adversarial and fairness evals, and the scripted agentic and day-one results are
  marked.
- **Untied means stale.** A result that names no commit, or was scored on a tree with
  uncommitted changes, can't be tied to code and counts as stale.
- **Staleness per check.** `stale_results` is the default; a check may set its own `stale`. The
  claims baseline failed when stale, so a prompt, manifest or routing change with no new scored
  run failed CI; the others warned. (Changed by review 71: every check now warns when stale;
  see the amendment below.) A stale result isn't counted as current evidence anywhere.
- **Scores, not transcripts.** The baseline writes its full transcripts to `transcripts.json`,
  ignored by git, and publishes `results.json` with the metrics, one route row per run (score,
  route, reasons, stop reason, next step) and the transcripts' SHA-256. The gate reads the
  route rows; the override simulation reads the local transcripts when the run is made. The two
  published live baselines were converted; their transcripts remain in git history at the commit
  the hash note names.

## Alternatives considered

- **Recompute every metric from transcripts in CI.** It would catch a consistently edited
  summary, but it needs the transcripts in git, which is the problem.
- **Hash every file the pipeline imports.** Any refactor would stale every result. Routing and
  the amount trace are the code a reviewer would want to re-score after; the rest is covered by
  the offline tests.

## Consequences

- Any change to that routing code made the claims baseline stale and failed CI until it was
  run again (about $4). Since review 71 it makes the baseline stale with a warning, and CI
  passes; the gate then shows only that the last scored run met the thresholds.
- The tie needs the history: a shallow clone fails the gate.
- A results file edited consistently with its commit (its summary numbers, say) still passes:
  the metrics aren't recomputed. Code-owner review of `evals/` is the check, and it needs a
  required review on `main`, which isn't set.
- What the agents read (the policy wording, the tool descriptions, the claim's rendering) is
  not yet hashed into either the approval or the gate (architect review point 4).

## Amendment: review 71 (2026-12-14), stale results warn

The project owner decided that a stale result warns and doesn't fail CI, the claims baseline
included: `stale: fail` is gone from `evals/gate.yaml`, and a test
(`test_stale_published_results_warn_and_never_fail_ci`) keeps every check at warn. The worked
examples' evals are paid live runs made only on request, and the project is a governance
platform with claims as one example, so CI shouldn't stay red waiting for one. Results are
still tied to their commit and the routing code, a result its commit contradicts still fails,
and a stale result still fails on its thresholds. The cost: a prompt, manifest or routing
change with no new scored run now passes CI, so the gate shows only that the last scored run
met the thresholds, and a stale result isn't counted as current evidence anywhere (HM-17's gaps).
