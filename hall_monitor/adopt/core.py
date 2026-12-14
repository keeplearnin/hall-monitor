"""The adopter-facing API: an Agent, the Governance that runs it, and what a refusal looks like.

This is the contract the shared core implements in roadmap release R4 (docs/adoption/api.md).
Underneath, for now, it is a thin adapter over hall_monitor.agents.base.run_agent, which still
names its scope ``claim_id`` and calls one provider's client; nothing here exposes either.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from pydantic import BaseModel

from hall_monitor.agents.base import AgentRefusedError, run_agent
from hall_monitor.governance.approval_signing import verified_approvals
from hall_monitor.governance.audit import AuditLog, EventRecorder
from hall_monitor.kill_switch import STOPS_FILENAME, add_stop, load_stops
from hall_monitor.registry import (
    NON_MANIFEST_FILES,
    RESERVED_AGENT_ID,
    DataClass,
    Registry,
    RegistryError,
    UnapprovedManifestError,
)

from .config import AdoptConfig, load_config

SCOPE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
# The audit-log scope stops are recorded under: not a valid run scope, so no run shares it.
STOPS_SCOPE = "_stops"
# The actor before_action records its decisions under: not a valid agent ID, so no agent's.
ACTION_ACTOR = "_governance"
# Agent IDs that would name a governance file in the registry, or the gateway's own actor.
RESERVED_IDS = frozenset({Path(n).stem for n in NON_MANIFEST_FILES} | {RESERVED_AGENT_ID})
STOPS_HEADER = (
    "# Agent stops for the agents in hall-monitor.yaml. Stop one with\n"
    '#   python -m hall_monitor.adopt stop AGENT --by OWNER --reason "..."\n'
    "# It takes effect on the agent's next run and needs no approval. Never remove or edit an\n"
    "# entry: a stop is cleared only by its owner's signature,\n"
    "#   python -m hall_monitor.adopt resume STOP_ID --as OWNER\n"
    "# and a stop made with `stop` that disappears from this file refuses the agent.\n"
)


class StopRemovedError(RegistryError):
    """A stop the audit log holds was deleted from the stop list instead of cleared."""


class NoGovernedAnswerError(Exception):
    """An action was asked for in a scope where no agent gave a governed answer."""


@dataclass(frozen=True)
class Agent[T: BaseModel]:
    """An agent as its code declares it. The hall pass (owner, model, data it may see) lives in
    the configuration file; its approval pins all of this: change the instructions or the output
    type and the agent is refused until it is approved again."""

    id: str
    instructions: str
    output: type[T]
    prompt_version: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", self.id):
            raise ValueError(f"agent id {self.id!r}: lowercase letters, digits and _ only")
        if self.id in RESERVED_IDS:
            raise ValueError(f"agent id {self.id!r} is reserved: it names a governance file")
        if not (isinstance(self.output, type) and issubclass(self.output, BaseModel)):
            raise TypeError("output must be a pydantic model class")


class Refused(RuntimeError):
    """The run didn't produce a governed answer. Nothing was invented to keep going: send the
    work to a person. ``reason`` is the refusal's type, which is also what the audit log keeps
    (for example AgentStoppedError, UnapprovedManifestError, DataClassNotAllowedError)."""

    def __init__(self, message: str, *, agent_id: str, scope: str, reason: str):
        super().__init__(message)
        self.agent_id, self.scope, self.reason = agent_id, scope, reason


@dataclass(frozen=True)
class AuditCheck:
    ok: bool
    entries: int
    problems: list[str] = field(default_factory=list)


class ScriptedProvider:
    """An offline model for tests and demos: it answers every call with answer(agent_output_type,
    input) and costs nothing. It never reaches a network."""

    MODEL_REQUEST_ID = "scripted"

    def __init__(self, answer: Callable[[type[BaseModel], str], BaseModel]):
        self._answer = answer
        self.calls = 0
        self.messages = self  # the adapter underneath expects client.messages.parse

    def parse(self, **request):
        self.calls += 1
        output_type = request["output_format"]
        text = request["messages"][0]["content"]
        return SimpleNamespace(
            model=request["model"],
            stop_reason="end_turn",
            parsed_output=self._answer(output_type, text),
            usage=SimpleNamespace(input_tokens=0, output_tokens=0),
            _request_id=self.MODEL_REQUEST_ID,
        )


class Governance:
    """Runs agents under their hall pass and records every run in a tamper-evident audit log.

    Open it once per process with Governance.open("hall-monitor.yaml"). Every run re-reads the
    approvals and the stop list, so an approval or a stop takes effect on the next run.
    """

    def __init__(self, config: AdoptConfig, *, provider=None):
        self.config = config
        self._provider = provider
        self._log: AuditLog | None = None  # opened on the first run

    @property
    def _audit(self) -> AuditLog:
        if self._log is None:
            self._log = AuditLog(self.config.audit_path)
        return self._log

    @classmethod
    def open(cls, config_path: str | Path, *, provider=None) -> Governance:
        """provider: None uses the config's provider (the live model API, egress-guarded);
        pass a ScriptedProvider to run offline."""
        return cls(load_config(config_path), provider=provider)

    def _client(self):
        if self._provider is None:
            from hall_monitor.agents.base import default_client

            self._provider = default_client()
        return self._provider

    def run[T: BaseModel](
        self, agent: Agent[T], *, scope: str, input: str, carries: Iterable[str]
    ) -> T:
        """Run the agent on input and return its validated output, or raise Refused.

        scope names the unit of work (a ticket, a case, a request): an ID, never personal data,
        since it is kept in the audit log. carries lists the data classes in input ("pii",
        "health", "financial"); an input carrying any class the hall pass doesn't allow is
        refused before the model is called. Untrusted text in input should be wrapped in tags
        after hall_monitor.adopt.escape, so it can't close or forge one.

        Before the model is called: the agent must have a hall pass, be active, have an approval
        signed by its owner and a risk approver covering this manifest, these instructions and
        this output type, and have no uncleared stop. The served model must be the approved one.
        """
        if not SCOPE_PATTERN.fullmatch(scope):
            raise ValueError("scope: an ID of letters, digits and ._:- (at most 128)")
        carried = frozenset(DataClass(c) for c in carries)  # ValueError for an unknown class

        def refuse(exc: Exception, governed: bool) -> Refused:
            reason = type(exc).__name__
            message = str(exc) if governed else f"{reason} from the model call"
            return Refused(message, agent_id=agent.id, scope=scope, reason=reason)

        try:
            log = self._audit
        except Exception as exc:  # no log, no run: nothing could record it (AuditKeyError)
            raise refuse(exc, governed=True) from exc
        recorder = EventRecorder(log, scope)
        governed = True
        try:
            registry = Registry.from_dir(self.config.registry_dir)
            self._check_logged_stops(agent.id)
            self._check_prompt_version(agent)
            governed = False  # from here, a failure that isn't a refusal is the model call's
            done = run_agent(
                agent.id,
                registry=registry,
                client=self._client(),
                system=agent.instructions,
                content=input,
                output_format=agent.output,
                prompt_version=agent.prompt_version,
                claim_id=scope,
                carries=carried,
            )
            recorder("agent_call", done.call)  # no evidence, no answer
            # A refused run logs its agent_call too (to keep its cost); this entry is what says
            # an answer was returned, and which approved version gave it (before_action).
            log.append(
                scope,
                "agent_answered",
                agent.id,
                {
                    "agent_id": agent.id,
                    "manifest_digest": done.call.manifest_digest,
                    "prompt_template_sha256": done.call.prompt_template_sha256,
                },
            )
        except Exception as exc:
            governed = governed or isinstance(exc, RegistryError | AgentRefusedError)
            refused = refuse(exc, governed)
            try:
                call = exc.call if isinstance(exc, AgentRefusedError) else None
                call = call or getattr(exc, "partial_call", None)
                if call is not None:
                    recorder("agent_call", call)  # requests already sent, and their cost
                log.append(
                    scope,
                    "agent_refused",
                    agent.id,
                    {"agent_id": agent.id, "reason": refused.reason},
                )
            except Exception:
                pass  # the refusal stands; the log's own failure is the caller's to see
            raise refused from exc
        return done.output

    def before_action(self, *, scope: str, action: str) -> None:
        """Call just before a consequential step that acts on this scope's answers: writing a
        record, sending a message, moving money. Returns if every agent that gave an answer in
        the scope may still run now, or raises Refused.

        A run checks its own agent before the model is called; this checks again after the
        answers are in, so a stop made mid-run, after an agent answered and before the work is
        acted on, blocks the action. Every answer returned in the scope (``agent_answered``)
        must come from a version that is approved now (manifest and instructions, approvals read
        again from disk), and its agent must be active with no uncleared or deleted stop. A
        scope with no answer, or whose last run was refused, is refused
        (NoGovernedAnswerError). The result is recorded (``action_allowed`` or
        ``action_refused``); an allowed action the log can't record is refused.
        """
        if not SCOPE_PATTERN.fullmatch(scope):
            raise ValueError("scope: an ID of letters, digits and ._:- (at most 128)")
        if not SCOPE_PATTERN.fullmatch(action):
            raise ValueError("action: a name of letters, digits and ._:- (at most 128)")
        agent_id = ""

        def refused(exc: Exception) -> Refused:
            return Refused(str(exc), agent_id=agent_id, scope=scope, reason=type(exc).__name__)

        try:
            log = self._audit
            # Only entries written with this log's key count: one added by someone without
            # the key can't make an action look governed.
            runs = [
                e
                for e in log.entries(scope)
                if e["event"] in ("agent_answered", "agent_refused") and e["keyed"] is not False
            ]
        except Exception as exc:  # no log, no action
            raise refused(exc) from exc
        answers = [e["payload"] for e in runs if e["event"] == "agent_answered"]
        agents = sorted({a["agent_id"] for a in answers})
        try:
            if not answers or runs[-1]["event"] == "agent_refused":
                raise NoGovernedAnswerError(
                    f"{scope!r} has no governed answer, or its last run was refused, so "
                    f"nothing authorises {action!r}"
                )
            registry = Registry.from_dir(self.config.registry_dir)
            for answer in answers:
                agent_id = answer["agent_id"]
                self._check_logged_stops(agent_id)
                registry.require(agent_id, prompt_sha256=answer["prompt_template_sha256"])
                if registry.get(agent_id).digest() != answer["manifest_digest"]:
                    raise UnapprovedManifestError(
                        f"agent {agent_id!r} answered in {scope!r} as manifest "
                        f"{answer['manifest_digest'][:12]}, which is not the approved version"
                    )
        except Exception as exc:  # any doubt refuses the action
            error = refused(exc)
            try:
                log.append(
                    scope,
                    "action_refused",
                    agent_id or ACTION_ACTOR,
                    {"action": action, "agent_id": agent_id, "reason": error.reason},
                )
            except Exception:
                pass  # the refusal stands
            raise error from exc
        agent_id = ""
        try:
            log.append(scope, "action_allowed", ACTION_ACTOR, {"action": action, "agents": agents})
        except Exception as exc:  # no evidence, no action
            raise refused(exc) from exc

    def _check_logged_stops(self, agent_id: str) -> None:
        """Every stop made through stop() is in the audit log too. One the stop list no longer
        holds was deleted, not cleared: refuse, since stops.yaml is append-only only by review."""
        held = {s.id for s in load_stops(self.config.registry_dir / STOPS_FILENAME).stops}
        for entry in self._audit.entries(STOPS_SCOPE):
            payload = entry["payload"]
            if payload.get("agent_id") == agent_id and payload.get("stop_id") not in held:
                raise StopRemovedError(
                    f"{payload.get('stop_id')} for {agent_id!r} is in the audit log but was "
                    f"removed from {STOPS_FILENAME}; every stop is cleared by signature, never "
                    "by deleting it"
                )

    def _check_prompt_version(self, agent: Agent) -> None:
        """The prompt version the audit log records must be the one approved."""
        approved = verified_approvals(self.config.registry_dir)["agents"].get(agent.id, {})
        if approved and approved.get("prompt_version") != agent.prompt_version:
            raise UnapprovedManifestError(
                f"agent {agent.id!r} prompt version {agent.prompt_version!r} is not the "
                "approved one"
            )

    def stop(self, agent_id: str, *, by: str, reason: str) -> str:
        """Stop an agent from its next run. Needs no approval; restarting it does (the owner
        signs: python -m hall_monitor.adopt resume STOP_ID --as OWNER). Returns the stop's ID."""
        known = {a.id for a in Registry.from_dir(self.config.registry_dir)}
        if agent_id not in known:
            raise ValueError(f"no agent {agent_id!r} in {self.config.registry_dir}")
        if by not in {p.id for p in self.config.people}:
            raise ValueError(f"{by!r} isn't one of the people in the configuration")
        stops = self.config.registry_dir / STOPS_FILENAME
        stop = add_stop(stops, agent=agent_id, by=by, reason=reason, header=STOPS_HEADER)
        # Also in the audit log, so a stop deleted from the file is caught (IDs only: the
        # reason may be personal and stays in the stop list).
        self._audit.append(
            STOPS_SCOPE,
            "agent_stopped",
            by,
            {"agent_id": agent_id, "stop_id": stop.id, "stopped_by": by},
        )
        return stop.id

    def verify_audit(self) -> AuditCheck:
        """Recompute the audit log's hash chain and keyed MACs, and report any tampering."""
        # Read-only, like `python -m hall_monitor.audit verify`: a normal open would quietly put
        # back an append-only trigger someone removed, hiding that it was gone.
        if not self.config.audit_path.exists():
            raise FileNotFoundError(f"no audit log at {self.config.audit_path}")
        try:
            log = AuditLog(self.config.audit_path, read_only=True)
            try:
                result = log.verify()
            finally:
                log.close()
        except (sqlite3.DatabaseError, ValueError) as exc:
            # A file that holds no readable log was tampered with, not mislaid (as
            # `python -m hall_monitor.audit verify` reports it).
            return AuditCheck(ok=False, entries=0, problems=[f"not a readable audit log: {exc}"])
        return AuditCheck(ok=result.ok, entries=result.entries, problems=list(result.problems))

    def close(self) -> None:
        if self._log is not None:
            self._log.close()
            self._log = None

    def __enter__(self) -> Governance:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
