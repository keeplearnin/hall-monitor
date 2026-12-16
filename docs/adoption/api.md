# The adoption interface: API version 0.1 (pre-stable)

This page is the contract between hall-monitor and a team that adopts it. It is also the
specification the shared core implements in roadmap week 3 (W3) ([ADR 0048](../adr/0048-adoption-interface-is-the-core-contract.md)):
code written against the names below should not change when the core lands. Today a thin
adapter (`hall_monitor/adopt/`) implements it over the existing internals.

Start with the [quickstart](quickstart.md). This page says exactly what each call does, what it
refuses, what it records, and what it does not cover yet.

## Public names

Everything an adopter uses is importable from `hall_monitor.adopt` and listed in its `__all__`.
Anything else in `hall_monitor` is internal and may change in any release, except the three
command lines listed below.

| Name | What it is |
|---|---|
| `Agent(id, instructions, output, prompt_version, tools=())` | An agent as its code declares it: an ID (lowercase, digits, `_`), its instructions (the system prompt), its output type (a pydantic model), a version label for the instructions, and the tools it may be offered: plain functions with typed arguments and a docstring, which is the description the model reads. A tool's name is its function's name; the argument name `policy_number` is reserved. |
| `Governance.open(config_path, *, provider=None)` | Reads the configuration file. `provider=None` uses the configured provider for live runs; pass a `ScriptedProvider` to run offline. |
| `Governance.run(agent, *, scope, input, carries)` | Runs the agent once and returns its validated output (an instance of `agent.output`), or raises `Refused`. |
| `Governance.before_action(*, scope, action)` | Call just before a consequential step that acts on a scope's answers. Returns if every agent that answered in the scope may still run now, or raises `Refused`. |
| `Governance.stop(agent_id, *, by, reason)` | Stops an agent from its next run, and from any action still to come on its answers (`before_action`), and returns the stop's ID. Needs no approval: anyone listed in `people` may stop any agent. Reads only the manifests' file names, so a broken manifest can't block it. If the stop is in force but can't be written to the audit log, raises `StopNotLoggedError` (its `stop_id` names the stop). |
| `StopNotLoggedError` | Raised by `stop` when the stop is in the stop list, so in force, but the audit log couldn't be written. |
| `Governance.verify_audit()` | Recomputes the audit log's hash chain and keyed MACs; returns an `AuditCheck`. |
| `Governance.close()` | Closes the audit log. `Governance` is also a context manager. |
| `Refused` | The run produced no governed answer. `reason` is the refusal's type, `agent_id` and `scope` say which run. |
| `AuditCheck(ok, entries, problems)` | The result of `verify_audit`. |
| `ScriptedProvider(answer, *, tool_calls=())` | An offline model for tests and demos: `answer(output_type, input)` returns the output. `tool_calls` is a list of `(tool name, arguments)` it asks for first, one per round, each through the same governance as a live model's. Counts its calls in `calls` and keeps each request in `requests`. Makes no network call. |
| `escape(text)` | Neutralises `<`, `>`, `&` and `"` in untrusted text, so it can be wrapped in tags without closing or forging one. |
| `AdoptConfig`, `load_config(path)` | The configuration file's schema, and its reader (raises `ValueError` on anything malformed, including an unknown or repeated key). It doesn't import the agents: an agent module that can't be imported is a `ValueError` from `record`, `sign` and `status`. |
| `API_VERSION` | `"0.1"`. |

Four command lines are public too:

- `python -m hall_monitor.adopt`: `init`, `record`, `sign-owners`, `sign`, `status`, `stop`,
  `resume`, `before-action`, `verify-audit` and `start-audit-log` (see its `--help`); and the
  demo, `python -m hall_monitor.adopt.demo`. `stop` exits 4 when the stop is in force but
  couldn't be logged. `before-action --scope ID --action NAME` is `Governance.before_action`
  from the command line, recorded the same way: exit 0 if allowed, 3 if refused.
- `python -m hall_monitor.adopt.example --config PATH`: the example agent's two steps one at a
  time, `summarise --scope ID [--offline]` (the agent answers) and `queue --scope ID` (the
  consequential step, through `before_action`; exit 3 if refused), so a stop can be made between
  them from outside. The Bounded Autonomy verifier drives it.
- `python -m hall_monitor.audit --db PATH`: `head` (the chain head to copy somewhere safe),
  `verify --expect-seq N --expect-hash H` (against that copy) and `show SCOPE`.
- `python -m hall_monitor.kill_switch check-append-only BASE HEAD`: fails if a pull request
  removed or edited a stop, for your CI.

Arguments that are wrong in themselves raise `ValueError` before anything runs: a `scope` that
isn't a plain ID, a `carries` value that isn't a data class. `verify_audit` raises
`FileNotFoundError` if there is no log yet.

## What `run` guarantees

Before the model is called, in this order, and on every run (approvals and the stop list are
read again each time, so a change takes effect on the next run without a restart):

0. **An audit log.** The log exists where the configuration says. A run never starts a new one
   by itself (`AuditLogMissingError`): `record` starts it for a new governance directory, and
   after a loss someone starts a new one on purpose with `start-audit-log`.
1. **A hall pass.** The agent has a manifest in the governance directory (whether it is active
   is checked with its approval, in 3).
2. **A stop is honoured.** An agent with a stop its owner hasn't cleared is refused
   (`AgentStoppedError`). A stop made with `stop` is also in the audit log, so one deleted from
   the stop list, or with its agent, author or time changed there, refuses the agent too
   (`StopRemovedError`, checked first). A signed restart dated before its stop was made was
   signed for another stop and doesn't clear it.
3. **A signed approval.** Its approval is signed by its owner and by a risk approver who is
   someone else, and the governance root signed the list of people and their keys. The approval
   pins the manifest (model, effort, data classes, tools, owner, version), the instructions'
   hash, the output schema's hash, each tool definition's hash and the prompt version; any change is refused until approved again
   (`UnapprovedManifestError`). `record` refuses a changed hall pass whose `version` wasn't raised,
   and changed instructions or output type whose `prompt_version` wasn't.
4. **Data it may see.** `carries` must name every data class in the input (`pii`, `health`,
   `financial`); one the hall pass doesn't allow is refused (`DataClassNotAllowedError`). An
   empty list declares none. It is your code's declaration: nothing reads the input to check it.
   The instructions' hash, then the data classes, then the output schema are checked by the
   model call itself, just before it is made.
5. **The pinned configuration.** The call uses the approved model, effort and thinking mode,
   and a response served by another model is refused (`ServedConfigError`).

After the call, only a complete answer that validates as `agent.output`, and whose call was
written to the audit log, is returned. An agent with tools can ask for them in between: see the
next section. A model refusal, a cut-off answer, a provider error, a
timeout, an audit log that can't be opened or written: each raises `Refused`, and nothing is
filled in to keep going. The caller's job is to send that work to a person.

## What a tool call guarantees

An agent's tools are functions in its code (`Agent(tools=...)`), each with a docstring and a
return annotation, listed in its hall pass with what each reads and the data classes its results
carry (`returns` is required; `[]` says none):

```yaml
    data_classes: [pii]
    tools:
      - name: lookup_order
        reads: The order system's status and delivery date for one order
        returns: [pii]
```

`record` refuses a hall pass whose tools aren't exactly the agent's, and a tool whose name reads
as sending (`send_`, `email`, `notify`, `post` and the rest of hall-monitor's no-send word list).
The approval pins the hall pass, tools included, and each tool's definition (name, docstring,
argument schema) as the model is offered it; change a docstring or an argument and the agent is
refused until it is approved again (`UnapprovedManifestError`), and `record` refuses the change
unless `prompt_version` was raised. Then, on every run:

1. **Offered only what it may use.** The model is offered the hall pass's tools whose `returns`
   the agent's `data_classes` cover; no others.
2. **Every call checked again, through the tool gateway.** The tool the model names must be on
   the hall pass (`ToolNotAllowedError`), return only data classes the agent may see
   (`DataClassNotAllowedError`), be a tool the code provides, and take only the arguments its
   schema names. A refused call never reaches your function; the model is told it was refused,
   and the run goes on.
3. **A stop reaches the loop.** The stop list is read again before every tool call and every
   later model round, so a stop made while the agent is using its tools refuses its next call
   and ends the run (`AgentStoppedError`) before the next round is sent. The hall pass and the
   approvals are read once, when the run starts: a change to them takes effect on the next run.
4. **Identifiers removed from results.** Before the model sees a result, the gateway removes
   the identifiers its redaction knows (dates of birth, email addresses, phone numbers, card,
   passport, Social Security and bank numbers; the record counts them by type).
5. **A tool that fails ends the run.** If your function raises, the call is recorded with the
   error's type (never its message) and the run is refused (`ToolFailedError`).
6. **A result that addresses the model is held back.** A result that reads as instructions to
   the AI is not given to the model, and the run's answer is refused (`ToolResultHeldError`),
   since it was produced without that result: a person picks the work up.
7. **Every call is recorded, as it happens.** Allowed or refused, each is a `tool_call` entry
   (below), written when the call is made, so a run that dies part-way leaves its calls.
8. **A bounded loop.** At most 6 rounds of tool calls; an agent still calling tools after that
   gives no answer and is refused.

What it doesn't do: your tool functions are your code, run in your process with your
credentials. hall-monitor checks a tool's name, not what its code does, so it can't tell whether
a function writes or sends; review them as you review any code (hall-monitor's own no-send scan
covers hall-monitor's code, not yours). A tool's arguments are written by the model: check them
in the function as you would any untrusted input. The scope of a run limits nothing a tool reads
unless your function checks it.

## What `before_action` guarantees

A run checks its own agent before the model is called. Work usually goes on after the answer:
another agent runs, a person is shown a draft, then your code writes a record or sends
something. A stop made in that window, after the agent answered and before your code acts on the
answer, would not reach the action on its own. `before_action(scope=, action=)` closes it: call
it immediately before the consequential step. It checks again, with approvals and the stop list
read from disk:

1. **There is a governed answer.** The scope has at least one `agent_answered` entry written
   with the audit key, and its last run wasn't refused; otherwise nothing authorises the action
   (`NoGovernedAnswerError`). A run refused after the model was called logs its `agent_call` to
   keep its cost, but that is not an answer and counts for nothing here.
2. **Every answer came from what is approved now.** For each answer in the scope, the manifest
   and instructions that gave it are the approved ones today (`UnapprovedManifestError`): an
   answer from a version replaced since, even one approved again, refuses the action. Its agent
   is active and has no uncleared stop (`AgentStoppedError`) or stop deleted instead of cleared
   (`StopRemovedError`). One refused answer refuses the action.
3. **The decision is recorded.** `action_allowed` or `action_refused` is appended under the
   scope; an allowed action the log can't record is refused (no evidence, no action).

`scope` and `action` must be plain IDs (`ValueError` otherwise). Like `run`, a refusal means a
person handles the work. Every answer the scope has ever had counts, so give each unit of work
its own scope: an old answer in a reused scope would count towards a new action. Nothing limits
how many actions one scope's answers authorise.

What it doesn't do: it can't stop an action your code takes without calling it, or one already
under way; the window between it returning and your code acting is yours to keep short. It
checks the agents' hall passes and approvals, not the instructions their code holds now (those
were checked when each answered). It doesn't perform or record the action itself.

## What is recorded

Every run appends to the audit log under its `scope`:

- `agent_call`: the agent and manifest version, manifest digest, model, prompt version and hashes,
  token counts, request IDs, stop reason and time. The input is kept only as a keyed hash (HMAC),
  never as text or a plain hash.
- `agent_refused`: the agent and the refusal's type. A refusal after the model was called records
  the `agent_call` too, so its cost is kept. A refusal is logged whenever the log can be written;
  when it can't (no audit key in a deployment, a full disk), `Refused` is still raised.
- `tool_call`: each tool call, allowed or refused: the agent, the tool's name (shown as
  `<not a known tool>` if the model named one nobody declared), whether it was allowed and why
  not, the names of the arguments (each value kept only as a keyed hash, never as text), a keyed
  hash of the result, identifier redaction counts, injection signals and time.
- `agent_answered`: each run that returned an answer: the agent, the manifest digest and the
  instructions' hash it ran under. A refused run has an `agent_call` but no `agent_answered`.
- `action_allowed` / `action_refused`: each `before_action`, with the action's name and the
  agents it checked, or the agent and the refusal's type.
- `agent_stopped`: each stop made with `stop`, under the scope `_stops`: the agent, the stop's ID,
  when it was made and who made it. The reason stays in the stop list, never in the log. A run
  is refused if a logged stop is missing from the stop list, or its agent, author or time differs
  there (the reason isn't logged, so an edited reason is caught only by review). `stop` never
  reuses a stop ID that the stop list, the log or a signed restart has used, so a restart signed
  for an old stop can't clear a new one.

`scope` must be a plain ID (letters, digits and `._:-`, at most 128 characters), because it is
kept in a log that can't be edited: never a name or an email address. The log is append-only and
hash-chained, and each entry carries a MAC under the audit key. `verify_audit` reports an entry
changed, removed or reordered, a removed append-only trigger, and an entry rewritten by someone
without the key. A whole log rewritten by someone *with* the key is caught only against a chain
head copied somewhere they can't change: `python -m hall_monitor.audit --db var/audit.sqlite head`
prints it, and `verify --expect-seq --expect-hash` checks against it.

## The configuration file

One YAML file, `hall-monitor.yaml` by default; unknown keys are refused. It names the
governance directory, the audit log, the provider, the people (each a person, never a team; at
least one `risk_approver`) and each agent's hall pass. `record` writes the governance directory
from it: a manifest per agent, `owners.yaml`, `approvals.yaml` and `stops.yaml`. Commit that
directory and review every change to it as an approval; don't edit it by hand. `stops.yaml` is
append-only: recording again keeps every stop.

## Not covered in 0.1

Said plainly, so nobody relies on what isn't there:

- **Only calls through `run` are governed.** Nothing stops an agent's code calling a model
  directly; agents run in your process, not in isolation.
- **Tools are your code; actions only where you ask.** Tool calls go through the gateway and
  the log, but hall-monitor checks a tool's name, its definition and its data classes, not what
  the function does. hall-monitor doesn't see the actions your code
  takes (writing a record, sending an email). A stop blocks the agent's next model call, and
  `before_action` blocks an action on its earlier answers, but only where your code calls it.
- **One live provider.** Live runs use the Claude API through hall-monitor's egress-guarded
  client (`ANTHROPIC_API_KEY`); provider adapters come with the shared core (roadmap week 3), and a
  second provider is a stretch goal there. The provider interface
  itself is internal in 0.1: only `ScriptedProvider` is public.
- **No spending caps or tracing** for adopted agents: budgets (HM-34) and tracing (HM-11) are
  wired into the worked examples only. Token counts are in every `agent_call` entry.
- **Demo keys.** A person without a `public_key` gets a key derived from a public seed, and the
  governance root is the public demo root: anyone can sign as them. That shows the mechanism, not
  who approved. A deployment sets `HALL_MONITOR_DEPLOYMENT=1`, its own root in
  `HALL_MONITOR_ROOT_PUBLIC_KEY`, real public keys for every person (sign with `--key PEM`), the
  audit key in `HALL_MONITOR_AUDIT_KEY` and a floor in `HALL_MONITOR_MIN_OWNERS_GENERATION`;
  demo keys then approve nothing.
- **Rollback of the people file.** An older people file the root signed is refused only below
  the floor in `HALL_MONITOR_MIN_OWNERS_GENERATION`, which a deployment must set and raise with
  `people_generation`. Nothing in `hall_monitor.adopt` records a generation mark, so without
  that variable there is no rollback protection. The worked examples' mark is shared by every
  registry that uses the same installation (it lives in `var/owners_generation` beside the
  package, or wherever `HALL_MONITOR_OWNERS_MARK` points): if it is higher than your
  `people_generation`, your agents are refused until you raise it.
- **Stops made by hand.** A stop typed into `stops.yaml` instead of made with `stop` isn't in the
  audit log, so only review (`check-append-only` in CI) catches its deletion.
- **A log deleted whole.** Runs are refused until someone runs `start-audit-log`, so a deletion
  is noticed; but the new log can't show what the old one held, and stops it recorded are then
  protected only by the stop list and review. Only a chain head copied somewhere else shows what
  was lost.
- **Only the instructions, the output schema and the tool definitions are pinned.** Your
  agent's own code, its tool functions' bodies, the output type's Python validators and
  anything your code does with the answer are not covered by the approval: review them as you
  review any code.
- **The audit key** sits in `audit.key` beside the log outside a deployment, readable by anyone
  who can read the log; a deployment must take it from the environment.
- **Not timed by an outsider yet.** The quickstart is designed for 15 minutes; nobody outside the
  project has timed it.

## When the shared core lands (roadmap week 3)

These change underneath; the names above do not:

- The run's scope is stored in the audit log's `claim_id` column today, and the core renames it
  `scope_id`. `verify_audit` and the log's entries keep their meaning.
- Live runs go through provider adapters instead of one client; `provider` gains documented
  values and the provider interface becomes public. A second live provider is a stretch goal.
- Tools come through a generic, approved catalogue, with the same allow-list and recording the
  worked examples have; `Agent` gains an optional `tools` field. The roadmap now plans governed
  tool calls for adopted agents in week 1, ahead of the core; until they ship, `run` offers no
  tools.
- The governance directory may gain files; `record` writes them.

## Versioning

`API_VERSION` follows the package's 0.x series. Before 1.0, a breaking change to a public name
raises the minor version (0.1 to 0.2) and is listed below with what to change; additions don't.
A test checks this page names every public name.

### Changelog

- **0.1, addition** (2026-12-15, review 87; no name changed or removed): tools for adopted
  agents. `Agent` gains `tools`, the hall pass gains `tools` (name, what it reads, the data
  classes it returns), approvals pin each tool's definition, every call goes through the tool
  gateway and is logged as `tool_call`, and a held-back result refuses the run
  (`ToolResultHeldError`), as does a tool that raises (`ToolFailedError`). `ScriptedProvider` gains `tool_calls` and `requests`. An agent with no
  tools is unchanged, and so are its manifest digest and approval.
- **0.1, addition** (2026-12-14, review 86; no name changed or removed): the `before-action`
  command, so a newcomer can try the mid-run stop on their own agent's answers; a live run with
  no model credentials in the environment (`ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN`) is
  refused before the model call as `ModelCredentialsMissingError`, saying what to set, where it
  was refused as an opaque `TypeError` from the model client.
- **0.1, addition** (2026-12-14): `Governance.before_action`, the `agent_answered`,
  `action_allowed` and `action_refused` entries (one more entry per answered run), and the example's `summarise` / `queue` command line. Nothing
  existing changed.
- **0.1, amended** (2026-12-14, review 81; no name changed or removed): `run` refuses when the
  audit log is missing (`AuditLogMissingError`) instead of starting a new one, and `record`
  starts the first log; new command `start-audit-log`; `stop` reads only manifest file names,
  never reuses a stop ID, and raises the new `StopNotLoggedError` when the stop is in force but
  unlogged; `carries` given as a string is a `ValueError`; the refusal for an incomplete answer
  is worded for adopters; `status` makes the run's own checks and names a whole-directory
  problem first; `sign` prints what was signed.
- **0.1** (2026-12-14): first version: `Agent`, `Governance` (`open`, `run`, `stop`,
  `verify_audit`, `close`), `Refused`, `AuditCheck`, `ScriptedProvider`, `escape`, `AdoptConfig`,
  `load_config`, the `hall_monitor.adopt` command line and the offline demo.
