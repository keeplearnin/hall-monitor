# ADR 0050: An adopted agent's tool calls go through the tool gateway

- **Status:** Accepted
- **Controls:** [HM-03](../controls.md#hm-03), [HM-25](../controls.md#hm-25), [HM-01](../controls.md#hm-01)

## Context

Week 1 of the roadmap promises that an adopter can run their agent "with its model and tool
calls on the governed path". Through the adoption interface
([ADR 0048](0048-adoption-interface-is-the-core-contract.md)) only model calls were governed: a
hall pass could list no tools, because every tool had to be in the worked examples' read-only
catalogue (`no_send.READ_ONLY_TOOLS`), and an adopter's tools are their own code. Most agents
heading for a pilot use tools, so an adopter had to call them outside hall-monitor, unchecked
and unrecorded. Rule 7 of the architect review still holds: no shared-core extraction, so this
uses the worked examples' gateway as it is.

## Decision

1. **Declared in code, listed in the hall pass.** `Agent(tools=...)` takes plain functions; the
   docstring is the description the model reads. The hall pass lists each tool with what it
   reads and the data classes its results carry. `record` refuses a hall pass whose tools
   aren't exactly the code's, and a name that reads as sending (the no-send word list).
2. **Approved like the rest.** The manifest gains `declared_tools` (name, reads, returns), so
   the manifest digest pins them, and the approval pins each tool definition's hash as offered
   to the model (P1-6), as it does for the worked examples. A changed docstring or argument
   refuses the agent until it is approved again; `record` asks for a new `prompt_version`. An
   empty `declared_tools` is left out of the digest, so no existing manifest's digest changes.
3. **The same gateway.** Each run builds an in-process tool server from the agent's functions
   and passes it to the existing `ToolGateway`, with the manifest's declared tools as its
   catalogue and their `returns` as its data-class table. Offering, the per-call allow-list and
   data-class checks, schema-only arguments, identifier redaction, injection screening and the
   record are the worked examples' own. Every call, allowed or refused, is logged as
   `tool_call` as it is made. The existing tool loop re-reads the stop list before every call
   and every later round, so a stop reaches it; the hall pass and approvals are read once per
   run. A tool that raises refuses the run (`ToolFailedError`), recorded by the error's type.
   A tool's `returns` is required, so leaving it out never declares that it returns nothing,
   and a tool needs a return annotation, so the gateway always has a result to screen.
4. **A held-back result refuses the run.** A result that reads as instructions to the AI is not
   given to the model, and the answer it produced without it is not returned
   (`ToolResultHeldError`). In claims, routing reads the same signal and sends the case to a
   person.
5. **The worked examples stay on the catalogue.** Their approvals refuse a manifest that
   declares tools, and their gateways are still built with the read-only catalogue only, so a
   declared tool is refused there (HM-25 is unchanged for hall-monitor's own code).
6. **An addition to API 0.1**: an agent with no tools is unchanged.

## Consequences

- An adopter's tool calls are allow-listed, approved, screened and recorded, and a stop
  reaches the tool loop. The verifier doesn't probe them yet.
- hall-monitor checks a tool's name, definition and data classes, not what the function does.
  It can't tell whether an adopter's tool writes or sends: the no-send scan covers
  hall-monitor's code, and the adopter's tools are reviewed as their code (recorded in HM-25's
  gaps and on the API page).
- The gateway's claim-scope rule comes along: an argument named `policy_number` is reserved, and
  `Agent` refuses a tool that takes one. The scope of a run limits nothing a tool reads unless
  the adopter's function checks it. The shared core (week 3) drops the claims-specific rule.
- Tools run in the adopter's process with its credentials; isolation is week 4's.
