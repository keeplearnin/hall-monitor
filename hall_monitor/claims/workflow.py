"""Claim workflow: triage, then either the automatic route or the adjuster approval gate.

A LangGraph graph with a SQLite checkpointer. Every step is also written to the
hash-chained audit log (governance/audit.py) as it happens, and the evidence pack is stored
there under its hash. When the routing rule sends a claim to a person, the graph stops at the
review node (an interrupt) with the evidence pack, and its state is saved, so the claim can
wait for an adjuster across process restarts. Checkpoints aren't tamper-evident, so before any
decision the review node checks the saved pack against the hash in the audit log. The
adjuster's signed decision resumes the claim; a decision the rules reject stops it at review
again with the reason. One thread per claim, keyed by claim ID.
"""

from __future__ import annotations

import hmac
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TypedDict

import anthropic
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import ValidationError

from hall_monitor.agents.base import default_client
from hall_monitor.claims.amounts import source_text
from hall_monitor.claims.approval import (
    AdjusterDecision,
    DecisionRejected,
    approved_adjusters,
    audit_payload,
    build_evidence_pack,
    evidence_sha256,
    final_auto,
    final_from_adjuster,
    validate_decision,
)
from hall_monitor.claims.models import ClaimSubmission, Route, TriageResult
from hall_monitor.claims.pipeline import triage
from hall_monitor.claims.recorder import TriageRecorder
from hall_monitor.claims.rollout import RolloutMode, approved_mode
from hall_monitor.egress import audit_refusals
from hall_monitor.governance import signing
from hall_monitor.governance.audit import (
    DEFAULT_AUDIT_DB,
    AlreadyRecorded,
    AuditLog,
    EvidenceChanged,
    canonical,
    owner_only,
    sha256,
)
from hall_monitor.registry import DEFAULT_REGISTRY_DIR, Registry, RegistryError
from hall_monitor.spend import SpendLedger
from hall_monitor.tools.gateway import ToolGateway

DEFAULT_CHECKPOINTS = Path(__file__).resolve().parents[2] / "var" / "checkpoints.sqlite"


class ClaimState(TypedDict, total=False):
    # Plain JSON, so the checkpoint is readable without this code's classes.
    claim: dict
    result: dict
    evidence: dict
    evidence_sha256: str
    rejected: str | None
    final: dict
    # The rollout mode the claim was triaged under (claims/rollout.py); kept with the claim.
    rollout_mode: str


def claims_client(audit: AuditLog) -> anthropic.Anthropic:
    """The workflow's model client when none is passed: the egress-guarded one, recording each
    refusal in the claim workflow's audit log, as the complaint desk does."""
    return default_client(on_refused=audit_refusals(audit))


def _refused_participants(registry: Registry, audit: AuditLog, claim_id: str) -> list[str]:
    """The agents that answered for this claim (its agent_call entries) that the registry would
    refuse now: stopped, no longer approved (approvals read again from disk), or unknown. Any
    doubt counts as a refusal, so a stop list or registry that can't be read refuses the
    automatic decision too. IDs only."""
    agents = {
        e["actor"]
        for e in audit.entries(claim_id)
        if e["event"] == "agent_call" and e["keyed"] is not False
    }
    # The registry the workflow was given read its approvals once, when it loaded; read them
    # again from disk, so an approval withdrawn since triage counts too (review 71). A registry
    # built in memory has no directory and is checked as it is.
    current = registry
    if registry.directory is not None:
        try:
            current = Registry.from_dir(registry.directory)
        except Exception:  # an unreadable registry: nothing may be decided automatically
            return sorted(agents) or ["registry"]
    refused = []
    for agent in sorted(agents):
        try:
            registry.require(agent)
            current.require(agent)
        except RegistryError:
            refused.append(agent)
    return refused


def build_graph(
    *,
    registry: Registry,
    gateway: ToolGateway,
    wording: str,
    audit: AuditLog,
    client: anthropic.Anthropic | None = None,
    critic: bool = True,
    model_routing: bool = False,
    spend: SpendLedger | None = None,
    rollout_mode: RolloutMode | None = None,
) -> StateGraph:
    """rollout_mode overrides the approved setting (tests); by default it is read, approved,
    from registry/rollout.yaml when each claim is triaged."""

    def run_triage(state: ClaimState) -> ClaimState:
        claim = ClaimSubmission.model_validate(state["claim"])
        recorder = TriageRecorder(audit, claim.claim_id)
        result = triage(
            claim,
            registry=registry,
            gateway=gateway,
            wording=wording,
            client=client or claims_client(audit),
            critic=critic,
            model_routing=model_routing,
            on_event=recorder,
            spend=spend,
            # The same receipts under a new claim ID go to a person (review finding 7).
            documents_seen=recorder.documents_seen,
        )
        # The setting of the registry this run was given (review 53), approved there.
        mode = rollout_mode or approved_mode(registry.directory or DEFAULT_REGISTRY_DIR)
        would_route = result.routing.route.value
        pack = build_evidence_pack(result, claim, blind=mode is RolloutMode.SHADOW)
        digest = audit.put_evidence(pack)
        try:
            # Once per claim, with the result it was built from: a second run of the same
            # claim at the same moment fails here, and the first run's pack and result stand.
            audit.append(
                claim.claim_id,
                "evidence_pack",
                "pipeline",
                {
                    "evidence_sha256": digest,
                    "result_sha256": sha256(result.model_dump_json()),
                    # Where the rule sent it, and the mode that decides whether that stands.
                    "rollout_mode": mode.value,
                    "would_route": would_route,
                },
                once=True,
            )
        except AlreadyRecorded:
            raise ValueError(
                f"{claim.claim_id} was already triaged by another run; this run's result wasn't "
                "recorded"
            ) from None
        return {
            "result": result.model_dump(mode="json"),
            "evidence": pack,
            "evidence_sha256": evidence_sha256(pack),
            "rejected": None,
            "rollout_mode": mode.value,
        }

    def route(state: ClaimState) -> str:
        # Only in auto mode does the rule's automatic route stand; shadow and assist send every
        # claim to a person. The mode is the one the log recorded at triage, not the
        # checkpoint's, which isn't tamper-evident (review 53).
        claim_id = state["claim"]["claim_id"]
        auto_mode = _logged_mode(audit, claim_id) == RolloutMode.AUTO.value
        is_auto = state["result"]["routing"]["route"] == Route.AUTO.value
        if not (auto_mode and is_auto):
            return "review"
        # An agent stopped (or no longer approved) since it answered sends the claim to a
        # person: the stop list is read again here, just before money moves (P1-5).
        return "review" if _refused_participants(registry, audit, claim_id) else "auto"

    def auto(state: ClaimState) -> ClaimState:
        result = TriageResult.model_validate(state["result"])
        # The automatic path pays only what the log says it may: a claim triaged in auto, on
        # the result recorded at triage (review 53).
        if _logged_mode(audit, result.claim_id) != RolloutMode.AUTO.value or sha256(
            result.model_dump_json()
        ) != audit.result_hash(result.claim_id):
            raise ValueError(
                f"{result.claim_id}'s saved state doesn't match the audit log; a person must "
                "decide it"
            )
        refused = _refused_participants(registry, audit, result.claim_id)
        if refused:
            raise ValueError(
                f"{result.claim_id}: {', '.join(refused)} may no longer run; "
                "a person must decide it"
            )
        final = final_auto(result, state["evidence_sha256"])
        try:
            audit.append(
                result.claim_id,
                "final_decision",
                "auto",
                audit_payload(final, audit.keyed_hash(final.reason)),
                once=True,
            )
        except AlreadyRecorded:
            raise ValueError(_already_decided(result.claim_id)) from None
        return {"final": final.model_dump(mode="json")}

    def review(state: ClaimState) -> ClaimState:
        submitted = interrupt(
            {
                "claim_id": state["result"]["claim_id"],
                "evidence": state["evidence"],
                "evidence_sha256": state["evidence_sha256"],
                "previous_decision_rejected": state.get("rejected"),
            }
        )
        claim_id = state["claim"]["claim_id"]
        adjusters: dict = {}
        try:
            # Read at each decision, so a change to the file counts only once it is approved.
            adjusters = approved_adjusters()
            try:
                result = TriageResult.model_validate(state["result"])
            except ValidationError:  # edited until it no longer parses
                raise DecisionRejected(
                    "the saved triage result isn't the one recorded at triage"
                ) from None
            _check_evidence(audit, claim_id, state, result)
            decision = AdjusterDecision.model_validate(submitted)
            adjuster = validate_decision(
                decision,
                result,
                state["evidence_sha256"],
                adjusters,
                blind=_logged_mode(audit, claim_id) == RolloutMode.SHADOW.value,
                claim_text=source_text(ClaimSubmission.model_validate(state["claim"])),
            )
        except (DecisionRejected, EvidenceChanged, ValueError) as exc:
            reason = _rejection(exc)
            audit.append(
                claim_id,
                "decision_rejected",
                f"adjuster:{submitted['adjuster_id']}"
                if _known(submitted, adjusters)
                else "adjuster:?",
                # Keyed: an unkeyed hash of the submission would confirm a guessed reason.
                {
                    "rejected_because": reason,
                    "submitted_hmac": audit.keyed_hash(canonical(submitted)),
                },
            )
            return {"rejected": reason}
        final = final_from_adjuster(decision, adjuster, result, state["evidence_sha256"])
        try:
            audit.append(
                result.claim_id,
                "final_decision",
                final.decided_by,
                audit_payload(final, audit.keyed_hash(final.reason), decision.signature),
                once=True,
            )
        except AlreadyRecorded:
            # Another adjuster decided first: record the refusal, and leave theirs standing.
            audit.append(
                claim_id,
                "decision_rejected",
                final.decided_by,
                {"rejected_because": "the claim was already decided"},
            )
            raise ValueError(_already_decided(claim_id)) from None
        return {"final": final.model_dump(mode="json"), "rejected": None}

    def after_review(state: ClaimState) -> str:
        return "review" if state.get("rejected") else END

    graph = StateGraph(ClaimState)
    graph.add_node("triage", run_triage)
    graph.add_node("auto", auto)
    graph.add_node("review", review)
    graph.add_edge(START, "triage")
    graph.add_conditional_edges("triage", route, {"auto": "auto", "review": "review"})
    graph.add_edge("auto", END)
    graph.add_conditional_edges("review", after_review, {"review": "review", END: END})
    return graph


def _signed_as_sent(claim_id: str, decision: AdjusterDecision) -> bool:
    """The signature verifies over the fields as sent: the log shows the signature, so a copy
    of it on other fields mustn't pass as the recorded decision (review 51)."""
    adjuster = approved_adjusters().get(decision.adjuster_id)
    if adjuster is None or not decision.signature:
        return False
    message = signing.decision_message(claim_id, decision.model_dump(mode="json"))
    return signing.verify(message, decision.signature, adjuster.public_key)


def _logged_mode(audit: AuditLog, claim_id: str) -> str:
    """The rollout mode the log recorded when the claim was triaged. A log written before the
    setting existed recorded none, and those claims ran in auto."""
    try:
        payload = audit.evidence_payload(claim_id)
    except EvidenceChanged:  # not written with the key: the most cautious (review 67)
        return RolloutMode.SHADOW.value
    if payload is None:
        return RolloutMode.SHADOW.value  # nothing recorded: the most cautious
    return payload.get("rollout_mode", RolloutMode.AUTO.value)


def _already_decided(claim_id: str) -> str:
    return f"the audit log shows {claim_id} was already decided; this decision wasn't recorded"


def _known(submitted, adjusters) -> bool:
    """Whether the submission names a registered adjuster, so the log may name them by ID."""
    return isinstance(submitted, dict) and submitted.get("adjuster_id") in adjusters


def _rejection(exc: Exception) -> str:
    """Why a decision was rejected, safe for the log: our own messages carry IDs and amounts
    only, and a malformed submission is summarised by error type, because pydantic's message
    repeats the submitted values (and an unknown field's name is submitted text too)."""
    if isinstance(exc, ValidationError):
        kinds = ", ".join(sorted({e["type"] for e in exc.errors()}))
        return f"the decision isn't valid ({kinds})"
    return str(exc)


def _check_evidence(
    audit: AuditLog, claim_id: str, state: ClaimState, result: TriageResult
) -> None:
    """The saved pack must be the one the audit log recorded at triage, and still stored
    unchanged: a checkpoint edited after triage can't put different evidence in front of the
    adjuster. The saved result must be the one recorded too, because the approval rules
    (authority, senior adjuster, payout bounds) read it: an edit can't relax them."""
    if sha256(result.model_dump_json()) != audit.result_hash(claim_id):
        raise DecisionRejected("the saved triage result isn't the one recorded at triage")
    # The approval rules read the claim's text too (the denial bound): it must be the claim the
    # log recorded as submitted (review 55), as last submitted before the pack: a triage
    # restarted after a crash submits it again, perhaps corrected. No record refuses it.
    # Only a keyed entry recorded before the evidence pack counts: one appended later, or
    # written into the file without the key, can't vouch for an edited claim.
    last = audit.submitted_claim(claim_id) or {}
    body = ClaimSubmission.model_validate(state["claim"]).model_dump_json()
    if isinstance(last.get("claim_hmac"), str):
        matches = hmac.compare_digest(audit.keyed_hash(body), last["claim_hmac"])
    elif isinstance(last.get("claim_sha256"), str):  # a log from before the hash was keyed
        matches = sha256(body) == last["claim_sha256"]
    else:
        matches = False
    if not matches:
        raise DecisionRejected("the saved claim isn't the one submitted")
    logged = audit.evidence_hash(claim_id)
    if logged is None or state["evidence_sha256"] != logged:
        raise DecisionRejected("the saved evidence pack isn't the one recorded at triage")
    if evidence_sha256(state["evidence"]) != logged:
        raise DecisionRejected("the saved evidence pack was changed after triage")
    if audit.get_evidence(logged) is None:
        raise DecisionRejected("the evidence pack recorded at triage is no longer stored")


def checkpoint_serializer() -> JsonPlusSerializer:
    """LangGraph's serializer, restricted to its own allow-list of safe types. By default it
    rebuilds any Python object a checkpoint names (module, callable, argument), so a tampered
    checkpoints file could run code in the process that holds the audit key (review 57). The
    state here is plain JSON (ClaimState), so nothing is lost."""
    return JsonPlusSerializer(allowed_msgpack_modules=None)


@contextmanager
def open_workflow(
    checkpoints: Path = DEFAULT_CHECKPOINTS, audit_db: Path = DEFAULT_AUDIT_DB, **graph_kwargs
) -> Iterator[ClaimWorkflow]:
    checkpoints.parent.mkdir(parents=True, exist_ok=True)
    owner_only(checkpoints)  # claim text and adjusters' reasons: no other account reads them
    audit = AuditLog(audit_db)
    conn = sqlite3.connect(str(checkpoints), check_same_thread=False)
    try:
        saver = SqliteSaver(conn, serde=checkpoint_serializer())
        app = build_graph(audit=audit, **graph_kwargs).compile(checkpointer=saver)
        yield ClaimWorkflow(app, saver, audit)
    finally:
        conn.close()
        audit.close()


class ClaimWorkflow:
    def __init__(self, app, saver: SqliteSaver, audit: AuditLog):
        self.app = app
        self.saver = saver
        self.audit = audit

    @staticmethod
    def _config(claim_id: str) -> dict:
        return {"configurable": {"thread_id": claim_id}}

    def submit(self, claim: ClaimSubmission, *, restart: bool = False) -> dict:
        """Triage a new claim. Returns its status (see status()).

        A claim whose triage started but has no result is either still running somewhere or
        crashed, and the two look the same from here, so it is only started again with
        restart=True (`run --fresh`). Its earlier events stay in the audit log.
        """
        existing = self.app.get_state(self._config(claim.claim_id)).values
        if existing and "result" in existing:
            raise ValueError(f"{claim.claim_id} is already in the workflow")
        if self.audit.has(claim.claim_id, "evidence_pack"):
            # The log, not the checkpoint file, says whether triage finished: new or deleted
            # checkpoints must not let a decided claim be triaged, and paid, again.
            raise ValueError(
                f"the audit log shows {claim.claim_id} already finished triage; resume it from "
                "its checkpoints, or have a person handle it"
            )
        if existing and not restart:
            raise ValueError(
                f"{claim.claim_id}'s triage started but didn't finish; if it isn't still "
                "running, restart it (restart=True, or run --fresh)"
            )
        if existing:
            self.saver.delete_thread(claim.claim_id)
        self.app.invoke({"claim": claim.model_dump(mode="json")}, self._config(claim.claim_id))
        return self.status(claim.claim_id)

    def decide(self, claim_id: str, decision: AdjusterDecision) -> dict:
        """Resume a claim waiting for an adjuster. Returns its status."""
        try:
            logged = self.audit.final_decision(claim_id)
        except EvidenceChanged as exc:  # a person checks the log first (review 67)
            raise ValueError(f"{exc}; a person must check the audit log") from exc
        if logged is not None:
            # The log, not the checkpoint, says whether it was decided: a checkpoints file
            # restored from a backup must not let a claim be decided, and paid, again. The same
            # signed decision sent again (a retry after a timeout, a double click) gets the
            # recorded result back; any other decision is refused (hardening plan step 4).
            if logged.get("signature") == decision.signature and _signed_as_sent(
                claim_id, decision
            ):
                return self.status(claim_id) | {"already_recorded": True}
            raise ValueError(_already_decided(claim_id))
        if self.status(claim_id)["state"] != "waiting_for_adjuster":
            raise ValueError(f"{claim_id} is not waiting for an adjuster")
        self.app.invoke(Command(resume=decision.model_dump(mode="json")), self._config(claim_id))
        return self.status(claim_id)

    def status(self, claim_id: str) -> dict:
        snapshot = self.app.get_state(self._config(claim_id))
        values = snapshot.values
        if not values:
            return {"claim_id": claim_id, "state": "unknown"}
        # The log, not the checkpoint, says whether and how a claim was decided.
        try:
            logged_final = self.audit.final_decision(claim_id)
        except EvidenceChanged as exc:
            return {"claim_id": claim_id, "state": "needs_a_person", "problem": str(exc)}
        if logged_final is not None:
            checkpoint_final = values.get("final")
            if checkpoint_final is not None and self._matches(checkpoint_final, logged_final):
                return {"claim_id": claim_id, "state": "decided", "final": checkpoint_final}
            # Restored from a backup, decided by another process, or edited: the log's record
            # of the decision, which holds no reason text.
            problem = (
                None
                if checkpoint_final is None
                else "the checkpoint's decision isn't the one the audit log recorded"
            )
            return {
                "claim_id": claim_id,
                "state": "decided",
                "final": logged_final,
                "problem": problem,
            }
        if "final" in values:
            return {
                "claim_id": claim_id,
                "state": "needs_a_person",
                "problem": "the checkpoint shows a decision the audit log doesn't hold",
            }
        if "review" in snapshot.next:
            # Show the pack stored under the hash the audit log recorded at triage, not the
            # checkpoint's copy, and say if the checkpoint no longer matches it.
            logged = self.audit.evidence_hash(claim_id, strict=False)
            try:
                result = TriageResult.model_validate(values["result"])
                _check_evidence(self.audit, claim_id, values, result)
                problem = None
            except (DecisionRejected, EvidenceChanged) as exc:
                problem = str(exc)
            except ValueError:  # the saved result no longer parses: edited, so not trusted
                problem = "the saved triage result isn't the one recorded at triage"
            try:
                stored = self.audit.get_evidence(logged) if logged else None
            except EvidenceChanged:
                stored = None
            return {
                "claim_id": claim_id,
                "state": "waiting_for_adjuster",
                "evidence": stored if stored is not None else values["evidence"],
                "evidence_sha256": logged or values["evidence_sha256"],
                "evidence_problem": problem,
                # Blind in shadow: the reasons spell out the AI's answer (review 53).
                "routing_reasons": []
                if (stored or values["evidence"]).get("blind")
                else values["result"]["routing"]["reasons"],
                "previous_decision_rejected": values.get("rejected"),
            }
        if "result" in values and "auto" in snapshot.next:
            # Triage routed the claim to the automatic step, which failed before recording a
            # decision (a crash, a failed audit write, a state the log doesn't match): it can't
            # be resumed or restarted, so a person must decide it (review 67).
            return {
                "claim_id": claim_id,
                "state": "needs_a_person",
                "problem": "the automatic decision wasn't recorded; a person must decide it",
            }
        if "result" not in values and self.audit.has(claim_id, "evidence_pack"):
            # Triage finished and was logged, but the checkpoint never got the result (a crash
            # in between): it can't be resumed or restarted, so a person must handle it.
            return {
                "claim_id": claim_id,
                "state": "needs_a_person",
                "problem": "the audit log shows triage finished but the checkpoint has no result",
            }
        return {"claim_id": claim_id, "state": "in_progress"}

    def _matches(self, checkpoint_final: dict, logged: dict) -> bool:
        """The checkpoint's full decision is the one the log recorded: the same fields, and the
        written reason hashing to the logged keyed hash."""
        fields = {k: v for k, v in checkpoint_final.items() if k not in {"adjuster_name", "reason"}}
        logged_fields = {k: v for k, v in logged.items() if k not in {"reason_hmac", "signature"}}
        reason = checkpoint_final.get("reason")
        return (
            fields == logged_fields
            and isinstance(reason, str)
            and self.audit.keyed_hash(reason) == logged.get("reason_hmac")
        )

    def waiting(self) -> list[str]:
        """Claims waiting for an adjuster."""
        self.saver.setup()  # LangGraph creates its tables on first use; a new file has none
        # One row per claim, not one per saved checkpoint version.
        rows = self.saver.conn.execute("SELECT DISTINCT thread_id FROM checkpoints").fetchall()
        return sorted(t for (t,) in rows if self.status(t)["state"] == "waiting_for_adjuster")
