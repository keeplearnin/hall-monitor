# Quickstart: put an agent under governance in 15 minutes

By the end, an agent of yours runs only with a signed approval, a stop blocks its next run, and
every run is in an audit log you can verify. You install one package and write one
configuration file. Nothing here calls a model until step 5, and step 5 can run offline too.

Designed to take 15 minutes; not yet timed by someone outside the project. What this does and
doesn't cover is on the [API page](api.md#not-covered-in-01).

**You need:** Python 3.12 or later, and [uv](https://docs.astral.sh/uv/) (or pip).

## 1. Install, and watch it work (2 minutes)

```bash
uv add "hall-monitor @ git+https://github.com/keeplearnin/hall-monitor"
uv run python -m hall_monitor.adopt.demo
```

The demo is offline: a scripted model, no API key, no cost. It shows an agent refused until it
is approved, the owner's and a risk approver's signatures, changed instructions refused, a stop
blocking the next run, a signed restart, and an edited audit log caught. The
[demo page](demo.md) walks through each scene.

## 2. Declare your agent (3 minutes)

Your agent probably calls a model with a system prompt and parses the answer into a type.
Declare those three things once, and call `run` where you called the model:

```python
# my_agent.py
from pydantic import BaseModel
from hall_monitor.adopt import Agent, Governance, Refused, escape


class TicketSummary(BaseModel):
    category: str
    urgency: str
    summary: str


AGENT = Agent(
    id="ticket_summary",
    instructions="You summarise one support ticket ...",  # your system prompt, unchanged
    output=TicketSummary,
    prompt_version="ticket-summary-v1",
)


def summarise(ticket_id: str, ticket_text: str) -> TicketSummary | None:
    with Governance.open("hall-monitor.yaml") as gov:
        try:
            return gov.run(
                AGENT,
                scope=ticket_id,  # an ID, never personal data
                input=f"<ticket>{escape(ticket_text)}</ticket>",
                carries=["pii"],  # data classes in the input
            )
        except Refused:
            return None  # a person picks it up
```

The model and effort now come from the hall pass, not from your code, and so does which data
classes the agent may see. `carries` is your code's declaration of what this input holds: it is
checked against the hall pass, but nothing reads the input to confirm it.
`escape` neutralises tags in untrusted text, so a ticket can't close its own `<ticket>` tag and
pose as instructions. A full example is in
[`hall_monitor/adopt/example.py`](../../hall_monitor/adopt/example.py).

## 3. Write the one configuration file (4 minutes)

```bash
uv run python -m hall_monitor.adopt init --agent my_agent:AGENT
```

That writes a commented starter `hall-monitor.yaml`. Fill in your people and the hall pass.
The example agent's, as the demo uses it:

```yaml
governance_dir: governance
audit_log: var/audit.sqlite
provider: anthropic
people_generation: 1
people:
  - id: own-1
    name: Avery Example
    role: Support automation owner
  - id: risk-1
    name: Jordan Example
    role: Model risk approver
    risk_approver: true
agents:
  - agent: hall_monitor.adopt.example:AGENT
    name: Support ticket summary
    version: 0.1.0
    owner: own-1
    purpose: Summarise a support ticket for the queue. A person decides what happens next.
    risk_tier: low
    model: claude-haiku-5-5
    effort: low
    data_classes: [pii]
```

Each person is a person, never a team. The owner is accountable for the agent and can stop it;
a risk approver (the second line) must co-sign every approval. Without a `public_key`, a person
gets a public demo key, which is fine for trying it out and refused in a deployment.

## 4. Record and approve (3 minutes)

```bash
uv run python -m hall_monitor.adopt record              # writes governance/: review it, commit it
uv run python -m hall_monitor.adopt sign-owners --demo  # the governance root signs the people
uv run python -m hall_monitor.adopt sign --as own-1 --demo
uv run python -m hall_monitor.adopt status              # still refused: needs the second line
uv run python -m hall_monitor.adopt sign --as risk-1 --demo
uv run python -m hall_monitor.adopt status              # ticket_summary: ready
```

The approval pins the hall pass, the instructions' hash and the output schema's hash. Change any
of them and the agent is refused until you `record` again and both people sign: bump the
`version` and `prompt_version` when you do.

## 5. Run it (1 minute)

Live, with `ANTHROPIC_API_KEY` set (each run is one model call, billed by the provider):

```python
print(summarise("ticket-1042", "I'm locked out of my account since the reset."))
```

Offline, for your tests, with no key and no cost:

```python
from hall_monitor.adopt import Governance, ScriptedProvider

model = ScriptedProvider(
    lambda output_type, text: TicketSummary(
        category="access", urgency="high", summary="Locked out after a reset."
    )
)
with Governance.open("hall-monitor.yaml", provider=model) as gov:
    gov.run(AGENT, scope="ticket-1042", input="<ticket>...</ticket>", carries=["pii"])
```

## 6. Stop it, and restart it (1 minute)

```bash
uv run python -m hall_monitor.adopt stop ticket_summary --by own-1 --reason "summaries look wrong"
uv run python -m hall_monitor.adopt status                       # refused: stopped
uv run python -m hall_monitor.adopt resume stop-0001 --as own-1 --demo
```

A stop needs no approval and takes effect on the next run, with no restart. Only the agent's
owner can clear it, with a signature. A stop is also written to the audit log, so one deleted
from `governance/stops.yaml` instead of cleared refuses the agent. Add
`python -m hall_monitor.kill_switch check-append-only BASE HEAD` to your CI to catch an edited
stop list in review too.

A stop can also land after the agent answered but before your code acts on the answer. Call
`before_action` immediately before that step, so the answer of an agent stopped since isn't
acted on:

```python
summary = gov.run(AGENT, scope="ticket-1042", input=ticket, carries=["pii"])
# ... anything else your workflow does ...
gov.before_action(scope="ticket-1042", action="queue_ticket")  # raises Refused if stopped since
queue.put(summary)
```

The example's two steps show it from the command line:

```bash
uv run python -m hall_monitor.adopt.example summarise --scope ticket-7 --offline
uv run python -m hall_monitor.adopt stop ticket_summary --by own-1 --reason "check"
uv run python -m hall_monitor.adopt.example queue --scope ticket-7     # REFUSED, exit 3
```

## 7. Verify the audit log (1 minute)

```bash
uv run python -m hall_monitor.adopt verify-audit                 # exit 3 if tampered with
uv run python -m hall_monitor.audit --db var/audit.sqlite head   # copy this somewhere safe
```

Every run, approved or refused, is an entry. Verification catches an entry changed, removed or
reordered, and one rewritten without the audit key. Keeping a copy of the head catches a whole
log rewritten by someone who has the key.

## Before you use it for real

The quickstart uses public demo keys and the demo governance root, so anyone can sign as anyone:
it shows the mechanism, not who approved. For a deployment, give every person a real
`public_key` and sign with `--key PEM`, and set `HALL_MONITOR_DEPLOYMENT=1`,
`HALL_MONITOR_ROOT_PUBLIC_KEY`, `HALL_MONITOR_AUDIT_KEY` and
`HALL_MONITOR_MIN_OWNERS_GENERATION`. The [API page](api.md) lists every guarantee and every gap.
