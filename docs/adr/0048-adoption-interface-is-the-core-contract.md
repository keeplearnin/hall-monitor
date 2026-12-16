# ADR 0048: The adoption interface is the contract the shared core implements

- **Status:** Accepted
- **Controls:** [HM-01](../controls.md#hm-01), [HM-02](../controls.md#hm-02), [HM-06](../controls.md#hm-06), [HM-08](../controls.md#hm-08), [HM-19](../controls.md#hm-19)

## Context

The project's goal is governance another engineering team can adopt, verify and understand in an
afternoon. The controls existed, but only inside the worked examples: `run_agent` takes a
`claim_id`, calls one provider's client, and expects the caller to build a registry, approvals
and an audit recorder from internals. Nobody outside the project could put their own agent under
them without reading that code.

The roadmap puts adoption first: it is release R1, and the shared core is R4 (since 14 December the roadmap has four weekly releases, and these are W1 and W3). Building a
quickstart on today's claims-shaped internals risks reworking it when the core lands.

## Decision

1. **Design from the adopter's side.** A small public interface, `hall_monitor.adopt`, says what
   an adopter needs and nothing else: an `Agent` (ID, instructions, output type, prompt version),
   `Governance.run(agent, scope=, input=, carries=)` returning a typed answer or raising
   `Refused`, `stop`, `verify_audit`, an offline `ScriptedProvider`, and one configuration file.
   It names no claim, no provider SDK and no internal module. [docs/adoption/api.md](../adoption/api.md)
   is its reference.
2. **That interface is the shared core's specification.** Release R4 (now W3) builds the core to implement
   it, so adopters see no change when it lands. The page lists what changes underneath (the
   log's scope column, provider adapters, a tool catalogue) and what doesn't.
3. **A thin adapter for now, no refactor.** `Governance.run` calls `run_agent` with the scope as
   its `claim_id`, a fresh `Registry.from_dir` on every run (so approvals and stops take effect
   at once), and the shared `EventRecorder`. Signing uses the existing rules in
   `governance/approval_signing.py`; `record` only writes the files they check. No control's
   logic is duplicated.
4. **Fail closed, visibly.** Every failure once the run's arguments are valid, governance or
   model, raises `Refused`, logged as `agent_refused` with its type whenever the log can be
   written; an answer whose call can't be logged isn't returned. Nothing is filled in to keep
   going (HM-08). A stop made through the interface is logged too (`agent_stopped`), so one
   deleted from the stop list instead of cleared refuses the agent (HM-19).
   A run never starts a missing audit log by itself, so a deleted log stops every run until
   someone starts a new one on purpose (`start-audit-log`; review 81).
5. **Pre-stable versioning.** `API_VERSION` 0.1; a breaking change raises the minor version and
   is listed in the API page's changelog. Everything outside `__all__` is internal. A test checks
   the page names every public name.
6. **The quickstart is tested.** The demo, the quickstart's commands and an offline run are
   exercised in `tests/test_adopt.py`, so CI fails if either breaks. The live run (step 5's first snippet) is
   not, since tests never call a model.

## Consequences

- An outside agent gets HM-01 (signed approval pinning manifest, instructions and output
  schema), HM-02 (pinned model configuration), the data-class check against what its code
  declares the input carries, HM-19 (a stop on the next
  run, cleared only by the owner's signature) and HM-06 (a keyed, hash-chained log) through one
  call.
- It does not get tools, spending caps or tracing yet, and nothing stops its code calling a
  model directly. The API page lists these under "Not covered in 0.1". (Tools were added in
  review 87, [ADR 0050](0050-adopted-agents-tools-through-the-gateway.md).)
- The register gains the `agent_refused` and `agent_stopped` events, and HM-25 records the one
  dynamic import the static no-send check allows: `hall_monitor/adopt/config.py` importing the
  adopter's own agent module, which is their code and isn't scanned.
- The adapter keeps the scope in the log's `claim_id` column until the core renames it.
