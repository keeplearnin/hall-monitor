# ADR 0038: The register is tiered for a first deployment

- **Status:** Accepted
- **Control:** every control has a tier; the day-one set is [HM-01](../controls.md#hm-01), [HM-03](../controls.md#hm-03), [HM-04](../controls.md#hm-04), [HM-05](../controls.md#hm-05), [HM-06](../controls.md#hm-06), [HM-08](../controls.md#hm-08), [HM-09](../controls.md#hm-09), [HM-10](../controls.md#hm-10), [HM-17](../controls.md#hm-17), [HM-19](../controls.md#hm-19). The page is [docs/first-deployment.md](../first-deployment.md)

## Context

The register listed 38 controls (32 since two worked examples were retired the same day), thousands of tests prove them, and 51 review rounds have
checked them. That's a strength for a reviewer and a barrier for a client team: nobody adopts 38
controls at once. The register didn't say which ones a first pilot needs, which ones must be in
place before AI output affects a real decision, or what change in the system makes the rest
necessary.

## Decision

Every control gets a `tier` in `controls/controls.yaml`:

- **day_one:** in place from the first pilot, shadow mode included. These controls stop a harm
  that can't be undone, or make a decision provable afterwards. Each has a one-line `purpose`.
  A test holds the set to between eight and ten. Small entries fold into their parent with
  `part_of`: pinned models into the registry, telemetry into the audit log, the eval harness
  into the gate.
- **go_live:** in place before AI output affects a real decision (assist or automatic routing),
  or before a model validation signs off. Fairness is here: for an insurer it is required
  before AI affects a decision.
- **triggered:** switched on when the system changes in the way its `trigger` names. Examples
  are a second agent taking part of a case, tools called over a network, or anything able to
  reach a customer.
- **example:** a worked example's own rules, needed only if that workflow is the one deployed.

`docs/first-deployment.md` is generated from the tiers. It lists each tier with its purpose or
trigger, and it names the day-one controls that have tests but no published evidence yet. A
test keeps the page current.

## Alternatives considered

- **A hand-written guide.** It would drift from the register, which already has tests that
  keep it honest.
- **Feature flags per control.** Most controls are code paths, not settings. Turning one off
  would be a code change and a review, not a switch, and that's how it should be. The tiers say
  what to build in, and when.

## Consequences

- The day-one set is a promise with a test behind it: adding an eleventh needs the test changed,
  in review.
- The page states plainly that 5 of the 10 day-one controls have tests but no published
  evidence: the registry, the gateway, the audit log, failure stops and redaction. That's the
  first gap a validator will see.
- The tiers are this repo's judgement for a claims-style workflow, not a regulator's list.
