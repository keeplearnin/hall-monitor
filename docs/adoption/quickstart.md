# Quickstart: put an agent under governance in 15 minutes

By the end, an agent of yours runs only with a signed approval, a stop blocks its next run and
any step still to act on its answers, and every run is in an audit log you can verify. You
install one package and write one configuration file. Nothing here needs an API key: step 5
shows the live call, and runs offline too.

Designed to take 15 minutes of a person's time; that hasn't been measured yet. What has: this
page's commands, run in order from an empty directory by a script, not a person, took 47
seconds for steps 1 to 7 including the install, and 86 seconds more for step 8 (see the
[timing record](timing.md)). CI runs this page as written, from an empty directory, on every
change (`tests/test_quickstart_page.py`), offline: everything but the install and step 8, with
step 5's live run made with no key, so it is refused before any model call. What this does and
doesn't cover is on the [API page](api.md#not-covered-in-01).

**You need:** Python 3.12 or later, Linux or macOS (`stop` uses POSIX file locks, so it
doesn't run on Windows yet), git, and [uv](https://docs.astral.sh/uv/) (or pip).

## 1. Install, and watch it work (2 minutes)

Start in an empty directory (or your service's, if it is already a uv project):

```bash
mkdir my-service && cd my-service
uv init --bare
uv add "hall-monitor @ git+https://github.com/keeplearnin/hall-monitor"
uv run python -m hall_monitor.adopt.demo
```

With pip instead: `pip install "hall-monitor @ git+https://github.com/keeplearnin/hall-monitor"`
in a virtual environment, then drop `uv run` from the commands below. There are no tagged
releases yet, so beyond trying it out, pin the commit you reviewed: `...hall-monitor@<commit>`.
The package brings the worked examples' dependencies with it (about 100 packages). The roadmap
plans no slimmer install before v0.2: the shared core stays inside hall-monitor, and package
extraction is reconsidered after it.

The demo is offline: a scripted model, no API key, no cost. In a few seconds it shows an agent
refused until it is approved, the owner's and a risk approver's signatures, changed
instructions refused, a stop blocking the next run and a step already under way, and an edited
audit log caught. The [demo page](demo.md) walks through each scene. The rest of this page does
the same with your own agent.

## 2. Declare your agent (3 minutes)

Your agent probably calls a model with a system prompt and parses the answer into a type.
Declare those three things once, and call `run` where you called the model. Save this as
`my_agent.py`:

```python
# my_agent.py
import logging

from pydantic import BaseModel

from hall_monitor.adopt import Agent, Governance, Refused, escape

log = logging.getLogger(__name__)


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
        except Refused as refusal:
            log.warning("%s refused (%s): %s", ticket_id, refusal.reason, refusal)
            return None  # a person picks it up
```

The model and effort now come from the hall pass, not from your code, and so does which data
classes the agent may see. `carries` is your code's declaration of what this input holds: it is
checked against the hall pass, but nothing reads the input to confirm it. `escape` neutralises
tags in untrusted text, so a ticket can't close its own `<ticket>` tag and pose as instructions.
A refusal never invents an answer: your code gets `Refused`, with the reason, and a person
picks the work up. A fuller example is in
[`hall_monitor/adopt/example.py`](../../hall_monitor/adopt/example.py).

If your agent calls tools, pass them as plain functions with a docstring,
`Agent(..., tools=(lookup_order,))`, and list each in the hall pass in step 3 with what it reads
and the data classes it returns. Every call then goes through hall-monitor's tool gateway: only
listed tools are offered or callable, their definitions are part of the approval, a stop
reaches the tool loop, and every call is in the audit log. hall-monitor checks the tool's name
and definition, not what your function does. See
[what a tool call guarantees](api.md#what-a-tool-call-guarantees).

## 3. Write the one configuration file (4 minutes)

```bash
uv run python -m hall_monitor.adopt init --agent my_agent:AGENT
```

That writes a commented starter `hall-monitor.yaml` that points at your agent. Open it and:

- Put your people's names and roles in `people`. Each person is a person, never a team. The
  owner (`own-1`) is accountable for the agent and can stop it; a risk approver (`risk-1`, the
  second line) must co-sign every approval.
- Fill in the agent's `name` and `purpose`.
- Because step 2's code passes `carries=["pii"]`, change `data_classes: []` to
  `data_classes: [pii]`. A run that carries a class the hall pass doesn't list is refused
  (`DataClassNotAllowedError`).

Leave the rest as it is for now: `model`, `effort` and `risk_tier` are what the approval will
pin. Without a `public_key`, a person gets a public demo key, which is fine for trying it out
and refused in a deployment. The example agent's full file, as the demo uses it, is `CONFIG` in
[`example.py`](../../hall_monitor/adopt/example.py).

## 4. Record and approve (3 minutes)

```bash
uv run python -m hall_monitor.adopt record              # writes governance/ and starts var/audit.sqlite
uv run python -m hall_monitor.adopt sign-owners --demo  # the governance root signs the people
uv run python -m hall_monitor.adopt sign --as own-1 --demo
uv run python -m hall_monitor.adopt status              # still refused: needs the second line (exit 1)
uv run python -m hall_monitor.adopt sign --as risk-1 --demo
uv run python -m hall_monitor.adopt status              # ticket_summary: ready
```

Each `sign` prints what the signer approved: the version, owner, risk tier, model, effort, data
classes, prompt version and the hashes. The approval pins the hall pass, the instructions' hash
and the output schema's hash. Change any of them and the agent is refused until you `record`
again and both people sign: bump the `version` and `prompt_version` when you do (`record`
refuses the change otherwise). `status` also notes when `hall-monitor.yaml` or the agent changed
since the last `record`. In your own repository, review `governance/` and commit it; keep `var/`
out of version control.

## 5. Run it (1 minute)

Offline first, with no key and no cost. Save this as `try_offline.py`:

```python
# try_offline.py
from hall_monitor.adopt import Governance, ScriptedProvider
from my_agent import AGENT, TicketSummary

model = ScriptedProvider(
    lambda output_type, text: TicketSummary(
        category="access", urgency="high", summary="Locked out after a reset."
    )
)
with Governance.open("hall-monitor.yaml", provider=model) as gov:
    print(gov.run(AGENT, scope="ticket-1042", input="<ticket>...</ticket>", carries=["pii"]))
```

Then run `uv run python try_offline.py`. It prints the typed answer, and the run is now in the
audit log. Use the same `ScriptedProvider` in your tests.

Live, with `ANTHROPIC_API_KEY` set (each run is one model call, billed by the provider), save
this as `try_live.py`:

```python
# try_live.py
from my_agent import summarise

print(summarise("ticket-1043", "I'm locked out of my account since the reset."))
```

Then run `uv run python try_live.py`. Without a key it prints `None` after a warning that says
so (`ModelCredentialsMissingError`): refused before any model call, and logged.

## 6. Stop it, and restart it (2 minutes)

```bash
uv run python -m hall_monitor.adopt stop ticket_summary --by own-1 --reason "summaries look wrong"
uv run python -m hall_monitor.adopt status                       # refused: stopped (exit 1)
uv run python -m hall_monitor.adopt resume stop-0001 --as own-1 --demo
```

A stop needs no approval and takes effect on the next run, with no restart. Anyone listed in
`people` can stop any agent; only the agent's owner can clear the stop, with a signature.

A stop can also land after the agent answered but before your code acts on the answer. Call
`before_action` immediately before that step, so the answer of an agent stopped since isn't
acted on:

```python
summary = gov.run(AGENT, scope="ticket-1042", input=ticket, carries=["pii"])
# ... anything else your workflow does ...
gov.before_action(scope="ticket-1042", action="queue_ticket")  # raises Refused if stopped since
queue.put(summary)
```

Try it on the answer `try_offline.py` gave for `ticket-1042`, from the command line:

```bash
uv run python -m hall_monitor.adopt before-action --scope ticket-1042 --action queue_ticket  # allowed
uv run python -m hall_monitor.adopt stop ticket_summary --by own-1 --reason "check"
uv run python -m hall_monitor.adopt before-action --scope ticket-1042 --action queue_ticket  # REFUSED, exit 3
uv run python -m hall_monitor.adopt resume stop-0002 --as own-1 --demo
```

A stop is also written to the audit log, so one deleted from `governance/stops.yaml`, or with
its agent, author or time changed there, refuses the agent (its reason isn't in the log, so an
edited reason is caught only in review). To catch an edited stop list in review too, compare it
with the base branch's copy in CI (BASE and HEAD are files):

```bash
git show origin/main:governance/stops.yaml > /tmp/base-stops.yaml
uv run python -m hall_monitor.kill_switch check-append-only /tmp/base-stops.yaml governance/stops.yaml
```

## 7. Verify the audit log (1 minute)

```bash
uv run python -m hall_monitor.adopt verify-audit                 # exit 3 if tampered with
uv run python -m hall_monitor.audit --db var/audit.sqlite head   # copy this somewhere safe
```

Every run, approved or refused, and every `before-action` check is an entry. Verification
catches an entry changed, removed or reordered, and one rewritten without the audit key. Keeping
a copy of the head catches a whole log rewritten by someone who has the key.

A run never starts a new log by itself: if `var/audit.sqlite` is deleted, every run is refused
(`AuditLogMissingError`) until someone starts a new one on purpose with
`python -m hall_monitor.adopt start-audit-log`, after checking the old head they copied.

## 8. Have it checked from outside (optional, 2 minutes)

The [verifier](https://github.com/keeplearnin/bounded-autonomy-verifier/blob/main/README.md#check-your-own-agent)
is a separate repository that attacks your agent's controls and reports PASS, FAIL, ERROR or
NOT_COVERED. From the directory that holds `my-service`:

```bash
git clone https://github.com/keeplearnin/bounded-autonomy-verifier
cd bounded-autonomy-verifier
uv sync --locked
uv run python -m verifier.adopt --config ../my-service/hall-monitor.yaml \
    --python ../my-service/.venv/bin/python
```

It changes the instructions after approval, signs with the owner alone, stops the agent, deletes
the stop from `stops.yaml` and edits an audit entry, each on a throwaway copy with demo keys, and
checks that each is refused or caught: expect `5 PASS, 0 FAIL, 0 ERROR, 0 NOT_COVERED`. It never
reads or changes your `governance/`, audit log or keys, and it calls no model. It checks the
controls around your agent as declared, not your deployment's keys or settings, and it can't
see whether your service sends every model call through `run`: its
[limits](https://github.com/keeplearnin/bounded-autonomy-verifier/blob/main/README.md#limits)
say what a PASS does and doesn't show.

## Before you use it for real

The quickstart uses public demo keys and the demo governance root, so anyone can sign as anyone:
it shows the mechanism, not who approved. For a deployment, give every person a real
`public_key` and sign with `--key PEM`, and set `HALL_MONITOR_DEPLOYMENT=1`,
`HALL_MONITOR_ROOT_PUBLIC_KEY`, `HALL_MONITOR_AUDIT_KEY` and
`HALL_MONITOR_MIN_OWNERS_GENERATION`. The [API page](api.md) lists every guarantee and every gap.
