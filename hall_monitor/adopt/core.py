"""The adopter-facing API: an Agent, the Governance that runs it, and what a refusal looks like.

This is the contract the Phase 2 shared core implements (docs/adoption/api.md). Underneath, for
now, it is a thin adapter over hall_monitor.agents.base.run_agent, which still names its scope
``claim_id`` and calls one provider's client; nothing here exposes either.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from pydantic import BaseModel

from hall_monitor.agents.base import AgentRefusedError, run_agent
from hall_monitor.governance.audit import AuditLog, EventRecorder
from hall_monitor.kill_switch import STOPS_FILENAME, add_stop
from hall_monitor.registry import DataClass, Registry, RegistryError

from .config import AdoptConfig, load_config

SCOPE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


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
        if not re.fullmatch(r"[a-z][a-z0-9_]*", self.id) or self.id == "pipeline":
            raise ValueError(f"agent id {self.id!r}: lowercase letters, digits and _ only")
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
        carried = frozenset(DataClass(c) for c in carries)
        recorder = EventRecorder(self._audit, scope)
        try:
            registry = Registry.from_dir(self.config.registry_dir)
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
        except Exception as exc:
            call = exc.call if isinstance(exc, AgentRefusedError) else None
            call = call or getattr(exc, "partial_call", None)
            if call is not None:
                recorder("agent_call", call)  # requests already sent, and their cost
            reason = type(exc).__name__
            self._audit.append(
                scope, "agent_refused", agent.id, {"agent_id": agent.id, "reason": reason}
            )
            governed = isinstance(exc, RegistryError | AgentRefusedError)
            message = str(exc) if governed else f"{reason} from the model call"
            raise Refused(message, agent_id=agent.id, scope=scope, reason=reason) from exc
        recorder("agent_call", done.call)
        return done.output

    def stop(self, agent_id: str, *, by: str, reason: str) -> str:
        """Stop an agent from its next run. Needs no approval; restarting it does (the owner
        signs: python -m hall_monitor.adopt resume STOP_ID --as OWNER). Returns the stop's ID."""
        known = {a.id for a in Registry.from_dir(self.config.registry_dir)}
        if agent_id not in known:
            raise ValueError(f"no agent {agent_id!r} in {self.config.registry_dir}")
        if by not in {p.id for p in self.config.people}:
            raise ValueError(f"{by!r} isn't one of the people in the configuration")
        stops = self.config.registry_dir / STOPS_FILENAME
        return add_stop(stops, agent=agent_id, by=by, reason=reason).id

    def verify_audit(self) -> AuditCheck:
        """Recompute the audit log's hash chain and keyed MACs, and report any tampering."""
        # Read-only, like `python -m hall_monitor.audit verify`: a normal open would quietly put
        # back an append-only trigger someone removed, hiding that it was gone.
        log = AuditLog(self.config.audit_path, read_only=True)
        try:
            result = log.verify()
        finally:
            log.close()
        return AuditCheck(ok=result.ok, entries=result.entries, problems=list(result.problems))

    def close(self) -> None:
        if self._log is not None:
            self._log.close()
            self._log = None

    def __enter__(self) -> Governance:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
