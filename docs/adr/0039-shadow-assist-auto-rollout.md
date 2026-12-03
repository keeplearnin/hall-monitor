# ADR 0039: Claims roll out in stages: shadow, assist, auto

- **Status:** Accepted; extended by [ADR 0043](0043-auto-needs-a-signed-shadow-bar.md): in a deployment, auto needs a signed shadow agreement over a bar in code
- **Control:** [HM-39](../controls.md#hm-39), with [HM-04](../controls.md#hm-04) and [HM-05](../controls.md#hm-05)

## Context

The routing rule (HM-04) pays small, clean claims automatically when they are paid in full. A first deployment can't
justify that on day one. The only accuracy numbers are from synthetic claims, written by the
person who wrote the answer keys, on older agent versions. A design partner needs to run the
system on real claims with no automation risk, and to collect the evidence that would justify
switching automation on.

## Decision

- **One approved setting.** `registry/rollout.yaml` sets the claims mode: shadow, assist or
  auto. It is approved by digest, like the budgets, so a change is a reviewed approval. A file
  that can't be read, isn't valid or isn't the approved version counts as shadow, the most
  cautious mode. The mode is read when a claim is triaged and kept with it.
- **Shadow.**
  - Every claim goes to an adjuster.
    - The evidence pack they sign over leaves out the AI's recommendation, coverage finding and
    payout, the critic's changes to them, and the routing reasons, which spell them out
    ("recommended deny", "payout 7,500.00 above ..."). So their decision is a check on the AI's,
    not an echo of it.
    - It keeps what code's own checks found (`code_findings`, `code_flags`): a duplicate of an
    earlier claim's documents, a claimant who isn't the insured, a limit the claim is over,
    code's fraud signals. Blind hides the AI's answer, not the facts code checked (review 67;
    before, a blind pack hid them too).
  - The mode that counts is the one the log recorded at triage, not the editable checkpoint, and
    it's read from the registry the run is given.
  - Every decision needs a written reason, because the adjuster can't see whether they are
    overriding the AI.
  - The log records where the rule would have sent the claim.
    - The panel lists the claim as waiting, in shadow mode, and hides the AI's answer, the
    routing reasons and the rule's route until it is decided; it shows code's findings in their
    place.
  - The review CLI's `--accept` is refused.
- **Assist.** Every claim goes to an adjuster, with the AI's answer.
- **Auto.** The routing rule decides, as before.
- **An agreement report** (`python -m hall_monitor.claims.shadow_report`) reads the log and
  reports, per mode:
  - claims decided and waiting;
  - decisions with the AI's next step;
  - decisions with the same payout within a dollar;
  - `would_auto_changed`: claims the rule would have paid automatically where the adjuster
    decided differently.

  It reports counts only, no claim ID or text.
- **The repo ships auto**, so the demo and the published evals are unchanged. The setting's
  comments and the runbook say a deployment starts in shadow.

## Alternatives considered

- **Shadow with the AI's answer visible.** It is simpler, but agreement then measures anchoring
  as much as accuracy. That's what assist is for, read separately.
- **Fully blind, risk flags and routing reasons hidden too.** The approval rules need the risk
  flags to send a fraud-flagged payment to a senior adjuster, and a refusal would reveal them
  anyway. Blind covers the conclusion (next step, coverage, payout and the routing reasons that
  state them), not the risk signals.
- **Code that moves to auto on its own when agreement is high enough.** The bar belongs to the
  deployment's risk function, and the move should be a decision someone signs. It stays a
  reviewed change to an approved file.

## Consequences

- A design partner can start on real claims with every decision made by a person, and get a
  measured agreement rate and a count of the automatic payments that would have been wrong.
- Shadow decisions all carry reasons: more work for the adjuster, and better data.
- Gaps (HM-39):
  - no shadow run has been made;
  - nothing in code enforces an agreement bar;
  - blind doesn't cover the extraction, risk flags or routing reasons, nor anyone who reads
    the log's triage results or the traces directly;
  - agreement takes the adjuster as the reference, so a shared mistake counts as agreement.
