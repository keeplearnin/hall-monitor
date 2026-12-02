# ADR 0043: In a deployment, claims run automatically only past a signed shadow bar

- **Status:** Accepted
- **Control:** [HM-39](../controls.md#hm-39), extending [ADR 0039](0039-shadow-assist-auto-rollout.md)

## Context

[ADR 0039](0039-shadow-assist-auto-rollout.md) added shadow, assist and auto. A setting that
isn't approved counts as shadow, the safe default. But the shipped, approved setting is
`claims: auto`, so the demo runs as before, and nothing in code held the move from shadow to
auto to evidence: an approver could sign auto on day one. An architect's review put it plainly:
the safe default and the shipped file point opposite ways, and no shadow run has been made.

## Decision

- **A shadow agreement is an approval.** `python -m hall_monitor.claims.shadow_report
  --agreement-out registry/shadow_agreement.yaml` writes the shadow run's figures: the claims
  decided blind, the share with the same payout as the AI's, how many the rule would have paid
  automatically and how many of those an adjuster decided differently, and the SHA-256 of the
  report. It is approved by digest like the rollout setting, signed by the claims owner and a
  risk approver (`shadow_agreement` in `governance/approval_signing.py`).
- **The bar is in code.** `claims/rollout.py` holds it: at least 200 claims decided blind, at
  least 95% with the same payout (counted exactly, not from a rounded rate), at least 50 of
  them claims the rule would pay automatically, and none of those decided differently. Moving
  it is a reviewed code change.
- **The evidence is for these agents and this routing.** The agreement records the claims
  agents' approved digests and prompt hashes, and the hash of the routing code, when it is
  written. If either has changed since, auto is refused: evidence about one set of agents
  doesn't carry over to another (review 62).
- **Deployment mode enforces it.** With `HALL_MONITOR_DEPLOYMENT=1`, an approved auto setting
  runs in shadow unless an approved agreement meets the bar. `rollout.auto_refused` says why.
  Assist isn't held to the bar: every claim still goes to a person.
- **The demo is unchanged.** Outside a deployment the shipped auto setting runs with no shadow
  run behind it, and the docs say so.

## Alternatives considered

- **Ship `claims: auto` only in a demo file, and `shadow` as the default.** It would change what
  the quickstart and the published evals do, for a demo with no adjusters. Deployment mode is
  already the line between demo and real (ADR 0040), so the bar is enforced there.
- **Let the risk function's signature alone stand for the bar.** A signature says someone
  agreed; it doesn't say to what. Numbers in code can be reviewed and tested.

## Consequences

- No shadow run exists yet, so no deployment can run claims automatically until one is made.
- The bar's numbers are placeholders; a deployment's risk function sets its own, in code.
- Agreement takes the adjuster as the reference, so a mistake both share counts as agreement;
  and blind mode still shows the adjuster the extraction and the risk flags (HM-39's gaps), so a
  shadow run isn't a clean test of anchoring yet.
