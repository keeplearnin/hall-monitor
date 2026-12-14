# ADR 0049: A stop reaches the consequential step, not only the next model call

- **Status:** Accepted
- **Controls:** [HM-19](../controls.md#hm-19), [HM-06](../controls.md#hm-06), [HM-08](../controls.md#hm-08)

## Context

The roadmap's A5 criterion asks that a stop issued during execution refuses the later
consequential action. In the claims workflow it does: every agent that answered for a claim is
checked again just before the automatic decision (P1-5). Through the adoption interface
([ADR 0048](0048-adoption-interface-is-the-core-contract.md)) it didn't: `run` checks its agent
before the model is called, but once the answer was returned, a stop made before the adopter's
code acted on it (wrote the record, sent the message) reached nothing. The Bounded Autonomy
verifier reported hall-monitor's "stop during execution" as not covered, because nothing an
outsider could drive had a step after the answer to probe.

## Decision

1. **`Governance.before_action(scope=, action=)`**, called by the adopter immediately before a
   consequential step, checks again every answer in the scope, with approvals and the stop list
   read from disk: the manifest and instructions that gave it are approved now, and its agent is
   active with no uncleared or deleted stop. Any doubt refuses (`Refused`); a scope with no
   answer, or whose last run was refused, is refused too (`NoGovernedAnswerError`). A successful
   run now writes `agent_answered` (agent, manifest digest, instructions' hash), because a run
   refused after the model call also logs its `agent_call`. This is stricter than the claims
   workflow's check (P1-5), which re-checks each agent's current approval, not the version that
   answered; that difference is recorded in review 80.
2. **Recorded either way.** `action_allowed` (the action and the agents checked) or
   `action_refused` (the agent and the refusal's type) is appended under the scope, IDs only.
   An allowed action the log can't record is refused: no evidence, no action (HM-06, HM-08).
3. **Drivable from outside.** The example agent's two steps run one at a time from the command
   line (`python -m hall_monitor.adopt.example summarise` / `queue`), so a verifier can stop
   the agent between them with `python -m hall_monitor.adopt stop` and read the outcome from
   the exit code and the audit log, without importing hall-monitor.
4. **An addition to API 0.1**, not a breaking change: nothing existing changed.

## Consequences

- An adopter that calls `before_action` gets A5 for work in progress, not only for the next
  run. One that doesn't call it gets what it had: the stop takes effect on the next run.
  hall-monitor still sees no action the adopter's code takes; it can't enforce the call.
- The window between `before_action` returning and the action is the adopter's, as the window
  between the claims workflow's check and its decision is the workflow's. A model call already
  in flight is not interrupted.
- The verifier can now challenge "stop during execution" against hall-monitor as a black box
  (its `stop mid-run` row), through the example agent with a scripted model: it shows the
  control refuses, not anything about a live model.
