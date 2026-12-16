"""The adopter-facing API: an Agent, the Governance that runs it, and what a refusal looks like.

This is the contract the shared core implements in roadmap release R4 (docs/adoption/api.md).
Underneath, for now, it is a thin adapter over hall_monitor.agents.base.run_agent, which still
names its scope ``claim_id`` and calls one provider's client; nothing here exposes either.
"""

from __future__ import annotations

import inspect
import os
import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastmcp import FastMCP
from pydantic import BaseModel

from hall_monitor.agents.base import (
    AgentRefusedError,
    ServedConfigError,
    ToolAccess,
    run_agent,
    tool_definition_sha256,
)
from hall_monitor.governance.approval_signing import read_yaml, verified_approvals
from hall_monitor.governance.audit import AuditLog, EventRecorder
from hall_monitor.kill_switch import STOPS_FILENAME, add_stop, load_stops
from hall_monitor.registry import (
    APPROVALS_FILENAME,
    NON_MANIFEST_FILES,
    RESERVED_AGENT_ID,
    AgentStoppedError,
    DataClass,
    Registry,
    RegistryError,
    UnapprovedManifestError,
)
from hall_monitor.tools.gateway import SCOPE_ARGUMENT, ToolGateway, tool_definitions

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


class AuditLogMissingError(RegistryError):
    """There is no audit log where the configuration says. A run never starts a new one by
    itself: a deleted log would otherwise take its history, and the stops it records, with it
    unnoticed. ``record`` creates it for a new governance directory; ``start-audit-log`` starts
    a new one on purpose."""


class ModelCredentialsMissingError(Exception):
    """A live run with no model credentials in the environment: refused before the model call,
    with what to do, rather than as an opaque error from the model client."""


class _NoCredentials:
    """The live client when no credentials are set. run_agent makes every governance check
    (approval, instructions, data classes, output schema) before it touches the client, so a
    run that breaks one is refused for that; one that passes them all is refused here, before
    any request, with what to do."""

    @property
    def messages(self):
        raise ModelCredentialsMissingError(
            "no model credentials: set ANTHROPIC_API_KEY for a live run, or pass "
            "provider=ScriptedProvider(...) to Governance.open to run offline"
        )


class ToolResultHeldError(Exception):
    """A tool result read as instructions to the model (HM-07), so the gateway held it back. The
    run's answer could have been steered by it being refused, so no answer is returned: a person
    picks the work up."""


class ToolFailedError(Exception):
    """One of the agent's own tools raised. The call is recorded with the error's type; the run
    has no answer."""


class _RecordedCalls(list):
    """The gateway's record of tool calls, written to the audit log as each is added, so a run
    that dies part-way still leaves the calls it made."""

    def __init__(self, recorder: EventRecorder):
        super().__init__()
        self._recorder = recorder

    def append(self, call) -> None:
        super().append(call)
        self._recorder("tool_call", call)


def _failed_tool(access):
    """The last tool call, if it was allowed and then failed in the tool itself."""
    if access is None or not access.log:
        return None
    last = access.log[-1]
    if last.allowed and last.error is not None and last.result_sha256 is None:
        return last
    return None


class StopNotLoggedError(RuntimeError):
    """The stop is in force (it is in the stop list) but couldn't be written to the audit log."""

    def __init__(self, message: str, *, stop_id: str):
        super().__init__(message)
        self.stop_id = stop_id


@dataclass(frozen=True)
class Agent[T: BaseModel]:
    """An agent as its code declares it. The hall pass (owner, model, data it may see) lives in
    the configuration file; its approval pins all of this: change the instructions or the output
    type and the agent is refused until it is approved again."""

    id: str
    instructions: str
    output: type[T]
    prompt_version: str
    tools: tuple[Callable[..., Any], ...] = ()

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", self.id):
            raise ValueError(f"agent id {self.id!r}: lowercase letters, digits and _ only")
        if self.id in RESERVED_IDS:
            raise ValueError(f"agent id {self.id!r} is reserved: it names a governance file")
        if not (isinstance(self.output, type) and issubclass(self.output, BaseModel)):
            raise TypeError("output must be a pydantic model class")
        object.__setattr__(self, "tools", tuple(self.tools))
        names = []
        for tool in self.tools:
            if not callable(tool) or not (getattr(tool, "__doc__", None) or "").strip():
                raise ValueError(
                    f"tool {tool!r}: a function with a docstring (the docstring is the "
                    "description the model reads, and the approval pins it)"
                )
            name = getattr(tool, "__name__", "")
            if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
                raise ValueError(f"tool {name!r}: a named function, lowercase letters, digits, _")
            returns = inspect.signature(tool).return_annotation
            if returns in (inspect.Signature.empty, None, type(None), "None"):
                # Without one, the tool server gives the gateway no structured result to
                # screen, record and pass on (review 87).
                raise ValueError(
                    f"tool {name!r}: give it a return annotation (dict, a pydantic model, str)"
                )
            if SCOPE_ARGUMENT in inspect.signature(tool).parameters:
                # The gateway reserves it for the worked examples' policy scope check.
                raise ValueError(f"tool {name!r}: the argument name {SCOPE_ARGUMENT!r} is reserved")
            names.append(name)
        if len(set(names)) != len(names):
            raise ValueError(f"agent {self.id!r}: two tools share a name")


def tool_server(agent: Agent) -> FastMCP:
    """An in-process tool server holding the agent's tool functions, for the tool gateway. Each
    tool's definition (name, docstring, argument schema) is what the model is offered."""
    server = FastMCP(f"{agent.id}-tools")
    for tool in agent.tools:
        server.tool(tool)
    return server


def approved_tool_definitions(agent: Agent) -> dict[str, str]:
    """The hash of each of the agent's tool definitions, as its approval pins them (P1-6)."""
    if not agent.tools:
        return {}
    return {
        name: tool_definition_sha256(definition)
        for name, definition in tool_definitions(tool_server(agent)).items()
    }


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
    input) and costs nothing. It never reaches a network.

    tool_calls: (tool name, arguments) pairs the model asks for first, one per round, before it
    answers; each goes through the governance like a live model's. ``requests`` keeps every
    request it was sent."""

    MODEL_REQUEST_ID = "scripted"

    def __init__(
        self,
        answer: Callable[[type[BaseModel], str], BaseModel],
        *,
        tool_calls: Iterable[tuple[str, dict]] = (),
    ):
        self._answer = answer
        self._tool_calls = list(tool_calls)
        self.calls = 0
        self.requests: list[dict] = []
        self.messages = self  # the adapter underneath expects client.messages.parse

    def parse(self, **request):
        self.calls += 1
        self.requests.append(request)
        if self._tool_calls:
            name, arguments = self._tool_calls.pop(0)
            return SimpleNamespace(
                model=request["model"],
                stop_reason="tool_use",
                parsed_output=None,
                content=[
                    SimpleNamespace(
                        type="tool_use", id=f"toolu_{self.calls}", name=name, input=arguments
                    )
                ],
                usage=SimpleNamespace(input_tokens=0, output_tokens=0),
                _request_id=self.MODEL_REQUEST_ID,
            )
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
            if not self.config.audit_path.exists():
                raise AuditLogMissingError(
                    f"no audit log at {self.config.audit_path}: a run never starts a new one by "
                    "itself. If it was lost, compare against the chain head you copied, then "
                    "start a new one on purpose: python -m hall_monitor.adopt start-audit-log"
                )
            self._log = AuditLog(self.config.audit_path)
        return self._log

    @classmethod
    def open(cls, config_path: str | Path, *, provider=None) -> Governance:
        """provider: None uses the config's provider (the live model API, egress-guarded);
        pass a ScriptedProvider to run offline."""
        return cls(load_config(config_path), provider=provider)

    def _client(self):
        if self._provider is None:
            if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
                return _NoCredentials()  # not kept: a key set later is used on the next run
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
        if not isinstance(scope, str) or not SCOPE_PATTERN.fullmatch(scope):
            raise ValueError("scope: an ID of letters, digits and ._:- (at most 128)")
        if isinstance(carries, str | bytes):
            raise ValueError(f"carries: a list of data classes, such as [{carries!r}]")
        carried = frozenset(DataClass(c) for c in carries)  # ValueError for an unknown class

        def refuse(exc: Exception, governed: bool) -> Refused:
            reason = type(exc).__name__
            if not governed:
                message = f"{reason} from the model call"
            elif isinstance(exc, AgentRefusedError) and not isinstance(exc, ServedConfigError):
                # The model answered, but not with a complete, valid answer (the message
                # underneath is worded for the worked examples).
                stop_reason = exc.call.stop_reason
                message = f"{agent.id} gave no complete answer for {scope} ({stop_reason})"
            else:
                message = str(exc)
            return Refused(message, agent_id=agent.id, scope=scope, reason=reason)

        try:
            log = self._audit
        except Exception as exc:  # no log, no run: nothing could record it (AuditKeyError)
            raise refuse(exc, governed=True) from exc
        recorder = EventRecorder(log, scope)
        governed = True
        access: ToolAccess | None = None

        try:
            registry = Registry.from_dir(self.config.registry_dir)
            self._preflight(registry, agent)
            if agent.tools:
                access = self._tool_access(registry, agent, recorder)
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
                tools=access,
                carries=carried,
            )
            recorder("agent_call", done.call)  # no evidence, no answer
            held = [c for c in access.log if c.injection_signals] if access is not None else []
            if held:
                governed = True
                raise ToolResultHeldError(
                    f"{agent.id}: a result of {held[0].tool} read as instructions to the model "
                    "and was held back, so the answer isn't used"
                )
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
            failed = _failed_tool(access)
            if failed is not None and not isinstance(exc, RegistryError | AgentRefusedError):
                # The adopter's tool raised: the gateway recorded the call and the error's type
                # (never its message, which can quote a record); the run is refused for it.
                exc = ToolFailedError(f"{agent.id}: tool {failed.tool} failed ({failed.error})")
            governed = governed or isinstance(
                exc,
                RegistryError | AgentRefusedError | ModelCredentialsMissingError | ToolFailedError,
            )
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
                self._check_restarts_postdate_stops(agent_id)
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

    def _tool_access(self, registry: Registry, agent: Agent, recorder: EventRecorder) -> ToolAccess:
        """The agent's tools behind the tool gateway: offered only if its hall pass lists them
        and its data classes cover what they return, checked again on every call, and recorded.
        The definitions the model is offered must be the approved ones (run_agent checks)."""
        manifest = registry.get(agent.id)
        gateway = ToolGateway(
            registry,
            tool_server(agent),
            tool_data_classes={d.name: frozenset(d.returns) for d in manifest.declared_tools},
            catalogue=manifest.tool_catalogue(),
        )
        return ToolAccess(gateway=gateway, log=_RecordedCalls(recorder))

    def _preflight(self, registry: Registry, agent: Agent) -> None:
        """The checks a run makes before its model call, in the documented order: a hall pass;
        no logged stop deleted or changed; active, no uncleared stop and a signed approval of
        this manifest (registry.require); the approved prompt version. The model call then
        checks the instructions, the data classes and the output schema."""
        registry.get(agent.id)  # UnregisteredAgentError: no hall pass
        self._check_logged_stops(agent.id)
        self._check_restarts_postdate_stops(agent.id)
        registry.require(agent.id)  # active, no uncleared stop, a signed approval
        self._check_prompt_version(agent)

    def _check_restarts_postdate_stops(self, agent_id: str) -> None:
        """A restart is signed for a stop ID and a date. One dated before the stop it names was
        made was signed for an earlier stop with that ID (pasted back from history after the
        stop list, the log and the approvals were lost): it doesn't clear this stop."""
        stops = {s.id: s for s in load_stops(self.config.registry_dir / STOPS_FILENAME).stops}
        entry = (read_yaml(self.config.registry_dir / APPROVALS_FILENAME).get("agents") or {}).get(
            agent_id
        )
        records = entry.get("cleared_stops") if isinstance(entry, dict) else None
        for record in records if isinstance(records, list) else []:
            stop = stops.get(record.get("stop")) if isinstance(record, dict) else None
            if stop is None or stop.agent != agent_id:
                continue
            if str(record.get("at")) < stop.stopped_at.date().isoformat():
                raise AgentStoppedError(
                    f"agent {agent_id!r} is stopped ({stop.id}: its signed restart is dated "
                    "before the stop was made, so it was signed for another stop)"
                )

    def _check_logged_stops(self, agent_id: str) -> None:
        """Every stop made through stop() is in the audit log too. One the stop list no longer
        holds, or holds with a different time or author, was deleted or replaced, not cleared:
        refuse, since stops.yaml is append-only only by review."""
        held = {s.id: s for s in load_stops(self.config.registry_dir / STOPS_FILENAME).stops}
        for entry in self._audit.entries(STOPS_SCOPE):
            payload = entry["payload"]
            if payload.get("agent_id") != agent_id:
                continue
            stop = held.get(payload.get("stop_id"))
            stopped_at = payload.get("stopped_at")
            if (
                stop is None
                or stop.agent != agent_id
                or stop.stopped_by != payload.get("stopped_by")
                or (stopped_at is not None and stop.stopped_at.isoformat() != stopped_at)
            ):
                raise StopRemovedError(
                    f"{payload.get('stop_id')} for {agent_id!r} is in the audit log but was "
                    f"removed from {STOPS_FILENAME} or changed there; every stop is cleared by "
                    "signature, never by deleting or editing it"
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
        """Stop an agent from its next run. Anyone listed in the configuration's people may
        stop any agent; it needs no approval. Restarting needs the agent owner's signature
        (python -m hall_monitor.adopt resume STOP_ID --as OWNER). Returns the stop's ID.

        Only the manifests' file names are read, so a broken manifest or approvals file can't
        block a stop during an incident. The stop is in force once it is in the stop list; if
        the audit log can't then be written, StopNotLoggedError says so, naming the stop."""
        directory = self.config.registry_dir
        known = {f.stem for f in directory.glob("*.yaml") if f.name not in NON_MANIFEST_FILES}
        if agent_id not in known:
            raise ValueError(f"no agent {agent_id!r} in {directory}")
        if by not in {p.id for p in self.config.people}:
            raise ValueError(f"{by!r} isn't one of the people in the configuration")
        stop = add_stop(
            directory / STOPS_FILENAME,
            agent=agent_id,
            by=by,
            reason=reason,
            reserved=self._used_stop_ids(),
            header=STOPS_HEADER,
        )
        # Also in the audit log, so a stop deleted from the file is caught (IDs only: the
        # reason may be personal and stays in the stop list).
        try:
            self._audit.append(
                STOPS_SCOPE,
                "agent_stopped",
                by,
                {
                    "agent_id": agent_id,
                    "stop_id": stop.id,
                    "stopped_by": by,
                    "stopped_at": stop.stopped_at.isoformat(),
                },
            )
        except Exception as exc:
            raise StopNotLoggedError(
                f"{stop.id} is in force: {agent_id} is stopped from its next run. But it "
                f"couldn't be written to the audit log ({type(exc).__name__}: {exc})",
                stop_id=stop.id,
            ) from exc
        return stop.id

    def _used_stop_ids(self) -> set[str]:
        """Stop IDs the audit log or a signed restart has used; add_stop chooses a new ID above
        them and the stop list's own, under its lock. A restart is signed for a stop ID, so an
        ID used again after the stop list was lost would let an old restart clear a new stop."""
        directory = self.config.registry_dir
        used: set[str] = set()
        approvals = read_yaml(directory / APPROVALS_FILENAME).get("agents")
        for entry in approvals.values() if isinstance(approvals, dict) else []:
            records = entry.get("cleared_stops") if isinstance(entry, dict) else None
            for record in records if isinstance(records, list) else []:
                if isinstance(record, dict) and isinstance(record.get("stop"), str):
                    used.add(record["stop"])
        if self.config.audit_path.exists():
            try:
                for entry in self._audit.entries(STOPS_SCOPE):
                    if isinstance(entry["payload"].get("stop_id"), str):
                        used.add(entry["payload"]["stop_id"])
            except Exception:
                pass  # the append that follows reports an unusable log
        return {u for u in used if re.fullmatch(r"stop-\d+", u)}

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
