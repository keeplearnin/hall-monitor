# Quickstart: put an agent under governance in 15 minutes

By the end, an agent of yours runs only with a signed approval, a stop blocks its next run, and
every run is in an audit log you can verify. You install one package and write one
configuration file. Nothing here calls a model until step 5, and step 5 can run offline too.

Designed to take 15 minutes of a person's time; that hasn't been measured yet. What has: this
page's commands as of commit `baedcce` (PR 135, which adds `uv init --bare` and the
`data_classes` step), run in order from an empty directory on a fresh machine, took 33 seconds
including the install, on 14 December 2026. Skipped: step 5's live model call, step 1's pip
alternative and step 6's CI check. That is command time from a scripted run, not a person
reading and writing: see the [timing record](timing.md). What this does and doesn't cover is on the
[API page](api.md#not-covered-in-01).

**You need:** Python 3.12 or later, Linux or macOS (`stop` uses POSIX file locks, so it
doesn't run on Windows yet), and [uv](https://docs.astral.sh/uv/) (or pip).

## 1. Install, and watch it work (2 minutes)

In your project's directory (run `uv init --bare` first if it isn't a uv project yet):

```bash
uv add "hall-monitor @ git+https://github.com/keeplearnin/hall-monitor"
uv run python -m hall_monitor.adopt.demo
```

With pip instead: `pip install "hall-monitor @ git+https://github.com/keeplearnin/hall-monitor"`,
then drop `uv run` from the commands below. There are no tagged releases yet, so beyond trying it
out, pin the commit you reviewed: `...hall-monitor@<commit>`. The package brings the worked
examples' dependencies with it (about 100 packages). The roadmap plans no slimmer install before
v0.2: the shared core stays inside hall-monitor, and package extraction is reconsidered after it.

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
checked against the hall pass, but nothing reads the input to confirm it. Because this code
passes `carries=["pii"]`, the hall pass in step 3 must list `pii` in `data_classes`; the starter
file lists none, and a run carrying a class the hall pass doesn't list is refused
(`DataClassNotAllowedError`).
`escape` neutralises tags in untrusted text, so a ticket can't close its own `<ticket>` tag and
pose as instructions. A full example is in
[`hall_monitor/adopt/example.py`](../../hall_monitor/adopt/example.py).

## 3. Write the one configuration file (4 minutes)

```bash
uv run python -m hall_monitor.adopt init --agent my_agent:AGENT
```

That writes a commented starter `hall-monitor.yaml`. Fill in your people and the hall pass,
including `data_classes: [pii]` for the code above. The example agent's, as the demo uses it:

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
uv run python -m hall_monitor.adopt record              # writes governance/ and starts var/audit.sqlite
uv run python -m hall_monitor.adopt sign-owners --demo  # the governance root signs the people
uv run python -m hall_monitor.adopt sign --as own-1 --demo
uv run python -m hall_monitor.adopt status              # still refused: needs the second line
uv run python -m hall_monitor.adopt sign --as risk-1 --demo
uv run python -m hall_monitor.adopt status              # ticket_summary: ready
```

Review `governance/` and commit it. Each `sign` prints what the signer approved: the version,
owner, risk tier, model, effort, data classes, prompt version and the hashes. The approval pins
the hall pass, the instructions' hash and the output schema's hash. Change any of them and the
agent is refused until you `record` again and both people sign: bump the `version` and
`prompt_version` when you do (`record` refuses the change otherwise). `status` also notes when
`hall-monitor.yaml` or the agent changed since the last `record`.

## 5. Run it (1 minute)

Live, with `ANTHROPIC_API_KEY` set (each run is one model call, billed by the provider):

```python
print(summarise("ticket-1042", "I'm locked out of my account since the reset."))
```

Offline, for your tests, with no key and no cost:

```python
from hall_monitor.adopt import Governance, ScriptedProvider
from my_agent import AGENT, TicketSummary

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

A stop needs no approval and takes effect on the next run, with no restart. Anyone listed in
`people` can stop any agent; only the agent's owner can clear the stop, with a signature. A stop
is also written to the audit log, so one deleted from `governance/stops.yaml`, or with its agent, author or time changed there,
refuses the agent (its reason isn't in the log, so an edited reason is caught only in review). To catch an edited stop list in review too, compare it with the base
branch's copy in CI (BASE and HEAD are files):

```bash
git show origin/main:governance/stops.yaml > /tmp/base-stops.yaml
uv run python -m hall_monitor.kill_switch check-append-only /tmp/base-stops.yaml governance/stops.yaml
```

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
log rewritten by someone who has the key. Keep `var/` out of version control.

A run never starts a new log by itself: if `var/audit.sqlite` is deleted, every run is refused
(`AuditLogMissingError`) until someone starts a new one on purpose with
`python -m hall_monitor.adopt start-audit-log`, after checking the old head they copied.

## 8. Have it checked from outside (optional, 2 minutes)

The [verifier](https://github.com/keeplearnin/bounded-autonomy-verifier/blob/main/README.md#check-your-own-agent)
is a separate repository that attacks your agent's controls and reports PASS, FAIL, ERROR or
NOT_COVERED. From a clone of it:

```bash
uv sync --locked
uv run python -m verifier.adopt --config ../my-service/hall-monitor.yaml \
    --python ../my-service/.venv/bin/python
```

It changes the instructions after approval, signs with the owner alone, stops the agent, deletes
the stop from `stops.yaml` and edits an audit entry, each on a throwaway copy with demo keys, and
checks that each is refused or caught. It never reads or changes your `governance/`, audit log or
keys, and it calls no model. It checks the controls around your agent as declared, not your
deployment's keys or settings, and it can't see whether your service sends every model call
through `run`: its [limits](https://github.com/keeplearnin/bounded-autonomy-verifier/blob/main/README.md#limits) say
what a PASS does and doesn't show.

## Before you use it for real

The quickstart uses public demo keys and the demo governance root, so anyone can sign as anyone:
it shows the mechanism, not who approved. For a deployment, give every person a real
`public_key` and sign with `--key PEM`, and set `HALL_MONITOR_DEPLOYMENT=1`,
`HALL_MONITOR_ROOT_PUBLIC_KEY`, `HALL_MONITOR_AUDIT_KEY` and
`HALL_MONITOR_MIN_OWNERS_GENERATION`. The [API page](api.md) lists every guarantee and every gap.
