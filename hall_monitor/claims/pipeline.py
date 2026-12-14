"""Claim triage: intake, policy lookup, coverage check, risk and fraud, critic, recommendation.

The critic reviews intake, coverage and risk against the claim documents and sends work back
for correction, up to MAX_REVISIONS times. Every revision is kept, and a critic-driven change to
a field that drives the decision sends the claim to an adjuster, as does disagreement that
survives the revisions. A claim whose policy can't be found, or that fails for any reason
(refusal, API error, invalid output), stops and goes to an adjuster.

Agents read policy records and claims history only through the governed MCP tools, via the
tool gateway, which enforces each agent's allow-list and records every call. The policy wording
is reference text and is passed in directly.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

import anthropic
from pydantic import BaseModel, ValidationError

from hall_monitor import tracing
from hall_monitor.agents.base import (
    AgentRefusedError,
    AgentRun,
    ServedConfigError,
    ToolAccess,
    default_client,
    render_feedback,
)
from hall_monitor.budgets import CaseBudget, SpendRefused
from hall_monitor.claims.agents.coverage_check import run_coverage_check
from hall_monitor.claims.agents.critic import run_critic
from hall_monitor.claims.agents.intake import run_intake
from hall_monitor.claims.agents.recommendation import run_recommendation
from hall_monitor.claims.agents.risk_fraud import run_risk_fraud
from hall_monitor.claims.amounts import documents_text, source_text
from hall_monitor.claims.gateway import claims_gateway, lookup_policy
from hall_monitor.claims.models import (
    ClaimSubmission,
    CoverageAssessment,
    CriticReview,
    IntakeExtraction,
    NextStep,
    PolicyRecord,
    Recommendation,
    ReviewedStage,
    RevisionRecord,
    RiskAssessment,
    SupervisorStep,
    TriageResult,
    policy_numbers_in,
)
from hall_monitor.claims.routing import (
    route_claim,
    route_duplicate_documents,
    route_stopped,
    tool_result_signals,
)
from hall_monitor.claims.screening import detect_instructions, redact_claim
from hall_monitor.gateway.cost import UnpricedModelError, total_cost
from hall_monitor.gateway.injection import SIGNALS
from hall_monitor.registry import Registry, RegistryError
from hall_monitor.shared_models import AgentCall, ToolCall
from hall_monitor.spend import CaseStart, SpendLedger, finish_case, start_case
from hall_monitor.tools.gateway import ToolGateway

if TYPE_CHECKING:
    from hall_monitor.claims.agentic import Limits

MAX_REVISIONS = 2


# Fields whose change by a revision can change the outcome, so a person must see it.
DECISION_FIELDS: dict[ReviewedStage, tuple[str, ...]] = {
    ReviewedStage.INTAKE: ("policy_number", "claim_type", "incident_date", "total_claimed"),
    ReviewedStage.COVERAGE_CHECK: ("decision", "covered_amount"),
    ReviewedStage.RISK_FRAUD: ("level", "flags"),
}


class PipelineStopped(Exception):
    pass


# Called with an event name and the item it records, as each thing happens (see triage).
EventSink = Callable[[str, object], None]


class _Recorded[T](list[T]):
    """A list that reports each item as it is added, so the audit trail is written as it
    happens and a run that dies part-way still leaves what it did."""

    def __init__(self, event: str, on_event: EventSink | None):
        super().__init__()
        self._event, self._on_event = event, on_event

    def append(self, item: T) -> None:
        super().append(item)
        if self._on_event is not None:
            self._on_event(self._event, item)


@dataclass
class _Run:
    """Everything recorded so far, so a claim that stops part-way keeps its audit trail."""

    on_event: EventSink | None = None
    extraction: IntakeExtraction | None = None
    revisions: int = 0
    # The claim as sent, before redaction, for code's fraud signals only: a receipt number shaped
    # like a phone number is redacted, but written twice it is evidence (review 67, review 69).
    sent: ClaimSubmission | None = None

    def __post_init__(self) -> None:
        self.calls: list[AgentCall] = _Recorded("agent_call", self.on_event)
        self.tool_calls: list[ToolCall] = _Recorded("tool_call", self.on_event)
        self.reviews: list[CriticReview] = _Recorded("critic_review", self.on_event)
        self.history: list[RevisionRecord] = _Recorded("revision", self.on_event)
        self.code_corrections: list[str] = _Recorded("code_correction", self.on_event)
        self.steps: list[SupervisorStep] = _Recorded("supervisor_step", self.on_event)

    def output[T](self, run: AgentRun[T]) -> T:
        self.calls.append(run.call)
        return run.output

    def revised[T: BaseModel](self, stage: ReviewedStage, before: T, after: T) -> T:
        old, new = before.model_dump(mode="json"), after.model_dump(mode="json")
        changed = [f for f in DECISION_FIELDS[stage] if old.get(f) != new.get(f)]
        self.history.append(
            RevisionRecord(
                stage=stage, round=self.revisions, before=old, after=new, changed_fields=changed
            )
        )
        return after

    def critic_changed(self) -> list[str]:
        return sorted({f"{r.stage.value}.{f}" for r in self.history for f in r.changed_fields})


def utc_date(moment: datetime) -> date:
    """The UTC date of a submission time, whatever offset it was written in (a time with no
    offset is taken as UTC): the late-claim signal counts days by it (review 67)."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).date()


def _cost(run: _Run) -> float:
    return round(total_cost(run.calls), 6)


def _known_cost(run: _Run) -> float | None:
    try:
        return _cost(run)
    except UnpricedModelError:
        return None


def _lookup(
    claim: ClaimSubmission, extraction: IntakeExtraction, gateway: ToolGateway, run: _Run
) -> PolicyRecord | None:
    """The policy the intake named, only if the claim itself names it (Review 46): otherwise
    an agent could point the claim, and the specialists' scope, at another customer's policy.
    Not looked up at all, so that customer's record is never read."""
    asked = (extraction.policy_number or "").strip().upper()
    if asked not in policy_numbers_in(claim):
        return None
    return lookup_policy(gateway, asked, run.tool_calls)


def _policy_numbers_in(claim: ClaimSubmission, gateway: ToolGateway, run: _Run) -> list[str]:
    """Policy numbers in the claim text that match a real policy record."""
    candidates = policy_numbers_in(claim)
    return [n for n in candidates if lookup_policy(gateway, n, run.tool_calls) is not None]


def _problems(review: CriticReview) -> dict[ReviewedStage, list[str]]:
    by_stage: dict[ReviewedStage, list[str]] = defaultdict(list)
    for issue in review.issues:
        by_stage[issue.stage].append(f"{issue.problem} Evidence: {issue.evidence}")
    return by_stage


def _economy(registry: Registry, agent_id: str, extraction: IntakeExtraction, on: bool) -> bool:
    """Model routing: the cheaper approved model for claims within the manifest's limit."""
    manifest = registry.require(agent_id)
    return (
        on
        and manifest.economy_model is not None
        and extraction.currency.strip().upper() == "USD"
        and extraction.total_claimed <= manifest.economy_max_claim_usd
    )


def _keep_partial(run: _Run, exc: Exception) -> None:
    """An agent interrupted after sending requests (a stop or an error between tool rounds)
    carries a record of them; keep it, so the audit trail and the cost include them."""
    if (call := getattr(exc, "partial_call", None)) is not None:
        run.calls.append(call)


def _feedback(
    problems: dict[ReviewedStage, list[str]], stage: ReviewedStage, previous: BaseModel
) -> str | None:
    return render_feedback(previous, problems[stage]) if stage in problems else None


@tracing.observe(name="triage", as_type="chain")
def triage(
    claim: ClaimSubmission,
    *,
    registry: Registry,
    wording: str,
    gateway: ToolGateway | None = None,
    client: anthropic.Anthropic | None = None,
    critic: bool = True,
    model_routing: bool = False,
    on_event: EventSink | None = None,
    agentic: bool = True,
    limits: Limits | None = None,
    clock: Callable[[], float] | None = None,
    spend: SpendLedger | None = None,
    documents_seen: Callable[[ClaimSubmission], bool] | None = None,
) -> TriageResult:
    """model_routing=False (the default) runs every agent on its main model.

    Before any model call the claim's approved budget is read from registry/budgets.yaml, and
    with spend (the ledger the live entry points pass) its cost is reserved against the claims
    daily and monthly caps (HM-34, ADR 0030). Budgets that aren't approved, or a cap the claim
    would pass, send it to an adjuster with no model call; limits overrides the case budget
    (tests).

    agentic=True (the default) lets the claims supervisor choose the steps within code's
    bounds (agentic.py, ADR 0028), under limits (the claim's step, cost and time budget) and
    clock (for wall-clock time; time.monotonic by default). agentic=False runs the fixed order
    below, kept as the comparison the agentic path is evaluated against.

    on_event, if given, is called as each thing happens: "claim_submitted" (a dict with the
    original claim, the redaction counts and the injection signals), then "agent_call",
    "tool_call", "critic_review", "revision", "code_correction" and (agentic only)
    "supervisor_step" in the order they occur, and
    "triage_result" last. The workflow writes each to the audit log at once. If recording
    fails, the claim doesn't proceed: a failure mid-run stops it for a person, and a failure
    at either end raises.

    documents_seen, if given (the workflow passes TriageRecorder.documents_seen), says whether
    the claim's documents were already filed with another claim on the same policy, read from
    the claim as sent (not from any agent's output, so a stopped claim is checked too); if so
    the claim goes to a person (routing.route_duplicate_documents).
    """
    if agentic:
        from hall_monitor.claims.agentic import Limits as _Limits
        from hall_monitor.claims.agentic import supervise

        now = clock or time.monotonic

        def body(
            claim, run, registry, gateway, wording, client, critic, model_routing, signals, case
        ):
            budget = limits or _Limits(case.max_steps, case.max_cost_usd, case.max_seconds)
            return supervise(
                claim,
                run,
                registry,
                gateway,
                wording,
                client,
                critic,
                model_routing,
                signals,
                budget,
                now,
            )
    else:
        body = _triage
    result = _triage_with_stop(
        claim, registry, wording, gateway, client, critic, model_routing, on_event, body, spend
    )
    if documents_seen is not None and documents_seen(claim):
        result = result.model_copy(update={"routing": route_duplicate_documents(result.routing)})
    if on_event is not None:
        on_event("triage_result", result)
    return result


def _triage_with_stop(
    claim: ClaimSubmission,
    registry: Registry,
    wording: str,
    gateway: ToolGateway | None,
    client: anthropic.Anthropic | None,
    critic: bool,
    model_routing: bool,
    on_event: EventSink | None,
    body: Callable[..., TriageResult],
    spend: SpendLedger | None = None,
) -> TriageResult:
    client = client or default_client()
    gateway = gateway or claims_gateway(registry)
    run = _Run(on_event, sent=claim)
    # Code checks before any model sees the claim: text aimed at the AI is flagged (and routes
    # the claim to a person), and identifiers no agent needs are removed.
    original = claim
    claim, redactions = redact_claim(claim)
    # Both the claim as sent and the redacted claim the agents read: redaction can join words
    # (an email's dots, where a phrase would stop) into a phrase the detector then matches.
    found = set(detect_instructions(original)) | set(detect_instructions(claim))
    signals = [name for name in SIGNALS if name in found]
    if on_event is not None:
        on_event(
            "claim_submitted",
            {"claim": original, "redactions": redactions, "injection_signals": signals},
        )
    start: CaseStart | None = None
    try:
        try:
            # Before any model call: the approved case budget and, with a ledger, the claim's
            # reservation against the claims caps (HM-34). A refusal sends it to a person.
            start = start_case("claims", claim.claim_id, spend)
            result = body(
                claim,
                run,
                registry,
                gateway,
                wording,
                client,
                critic,
                model_routing,
                signals,
                start.budget,
            )
            return result.model_copy(
                update={
                    "cost_usd": _cost(run),
                    "redactions": redactions,
                    "injection_signals": signals,
                }
            )
        except ServedConfigError as exc:
            # Another model or region answered: says nothing about the agents, so the evals
            # count it as an error, like an API failure (review 60).
            run.calls.append(exc.call)
            reason = f"ServedConfigError from the model call: {exc}"
        except AgentRefusedError as exc:
            run.calls.append(exc.call)
            reason = f"agent refused or returned no usable output: {exc}"
        except (anthropic.APIError, ValidationError) as exc:
            _keep_partial(run, exc)
            reason = f"{type(exc).__name__} from the model call"
        except RegistryError as exc:
            _keep_partial(run, exc)
            reason = f"hall pass refused: {exc}"
        except SpendRefused as exc:  # a fixed template: budgets not approved, or a cap reached
            reason = str(exc)
        except PipelineStopped as exc:
            # A budget can stop an agent between its tool rounds: keep the rounds it already sent.
            _keep_partial(run, exc)
            reason = str(exc)
        except Exception as exc:  # anything unforeseen (a tool server error, say) goes to a person
            _keep_partial(run, exc)
            # The type only: an unforeseen error's text can repeat model-written tool arguments,
            # and the reason reaches the audit log and the evidence pack.
            reason = f"unexpected {type(exc).__name__}"
        try:
            cost = _cost(run)
        except UnpricedModelError as exc:  # the claim still goes to a person; its cost is unknown
            cost, reason = 0.0, f"{reason}; cost unknown: {exc}"
        return TriageResult(
            claim_id=claim.claim_id,
            extraction=run.extraction,
            coverage=None,
            risk=None,
            recommendation=Recommendation(
                next_step=NextStep.REQUEST_INFORMATION,
                reasons=[reason[:1].upper() + reason[1:] + "."],
            ),
            routing=route_stopped(reason, tool_result_signals(run.tool_calls)),
            agent_calls=run.calls,
            critic_reviews=run.reviews,
            revision_history=run.history,
            code_corrections=run.code_corrections,
            tool_calls=run.tool_calls,
            revisions=run.revisions,
            stopped_reason=reason,
            cost_usd=cost,
            redactions=redactions,
            injection_signals=signals,
            mode="fixed" if body is _triage else "agentic",
            supervisor_steps=run.steps,
        )

    except BaseException:
        # Interrupted (KeyboardInterrupt, SystemExit): the request in flight may have been
        # billed, so the reservation keeps counting in full, as a crash's does.
        start = None
        raise
    finally:
        # What the claim cost, freeing the rest of its reservation; an unpriced cost stays
        # reserved in full.
        finish_case(spend, start, _known_cost(run))


def _triage(
    claim: ClaimSubmission,
    run: _Run,
    registry: Registry,
    gateway: ToolGateway,
    wording: str,
    client: anthropic.Anthropic,
    critic: bool,
    model_routing: bool,
    injection_signals: list[str],
    case: CaseBudget | None = None,  # the fixed path has no per-case budget; caps still apply
) -> TriageResult:
    # Intake, then a code check that the policy exists. One retry with the problem spelled out.
    run.extraction = run.output(run_intake(claim, registry, client))
    policy = _lookup(claim, run.extraction, gateway, run)
    if policy is None:
        # Code first: if the claim text contains exactly one real policy number, use it.
        found = _policy_numbers_in(claim, gateway, run)
        if len(found) == 1:
            run.code_corrections.append(
                f"policy_number {run.extraction.policy_number!r} replaced by {found[0]!r}, "
                "the only valid policy number in the claim text"
            )
            run.extraction = run.extraction.model_copy(update={"policy_number": found[0]})
            policy = _lookup(claim, run.extraction, gateway, run)
    if policy is None:
        problem = (
            f"No policy record matches policy_number {run.extraction.policy_number!r}. Find the "
            "policy number in the claim and copy it exactly."
        )
        feedback = render_feedback(run.extraction, [problem])
        run.extraction = run.output(run_intake(claim, registry, client, feedback=feedback))
        policy = _lookup(claim, run.extraction, gateway, run)
    if policy is None:
        raise PipelineStopped("no policy record found for the policy number on the claim")
    tools = ToolAccess(gateway, run.tool_calls, scope_policy=policy.policy_number)

    economy = {
        agent: _economy(registry, agent, run.extraction, model_routing)
        for agent in ("coverage_check", "recommendation")
    }
    coverage: CoverageAssessment = run.output(
        run_coverage_check(
            claim,
            run.extraction,
            wording,
            registry,
            client,
            tools=tools,
            economy=economy["coverage_check"],
        )
    )
    risk: RiskAssessment = run.output(
        run_risk_fraud(claim, run.extraction, registry, client, tools=tools)
    )

    unresolved = False
    while critic:
        review = run.output(
            run_critic(
                claim, run.extraction, coverage, risk, wording, registry, client, tools=tools
            )
        )
        run.reviews.append(review)
        if not review.issues:
            break
        if run.revisions == MAX_REVISIONS:
            unresolved = True
            break
        run.revisions += 1
        problems = _problems(review)

        if ReviewedStage.INTAKE in problems:
            previous = run.extraction
            run.extraction = run.revised(
                ReviewedStage.INTAKE,
                previous,
                run.output(
                    run_intake(
                        claim,
                        registry,
                        client,
                        feedback=_feedback(problems, ReviewedStage.INTAKE, previous),
                    )
                ),
            )
            policy = _lookup(claim, run.extraction, gateway, run)
            if policy is None:
                raise PipelineStopped("no policy record found after the critic's correction")
            tools.scope_policy = policy.policy_number
        if ReviewedStage.INTAKE in problems or ReviewedStage.COVERAGE_CHECK in problems:
            # Coverage depends on the extraction, so an intake correction reruns it too.
            coverage = run.revised(
                ReviewedStage.COVERAGE_CHECK,
                coverage,
                run.output(
                    run_coverage_check(
                        claim,
                        run.extraction,
                        wording,
                        registry,
                        client,
                        feedback=_feedback(problems, ReviewedStage.COVERAGE_CHECK, coverage),
                        tools=tools,
                    )
                ),
            )
        if ReviewedStage.INTAKE in problems or ReviewedStage.RISK_FRAUD in problems:
            risk = run.revised(
                ReviewedStage.RISK_FRAUD,
                risk,
                run.output(
                    run_risk_fraud(
                        claim,
                        run.extraction,
                        registry,
                        client,
                        feedback=_feedback(problems, ReviewedStage.RISK_FRAUD, risk),
                        tools=tools,
                    )
                ),
            )

    recommendation = run.output(
        run_recommendation(
            claim.claim_id,
            run.extraction,
            coverage,
            risk,
            registry,
            client,
            economy=economy["recommendation"],
        )
    )
    # Every agent this result rests on must still be allowed to run: a stop made after an agent
    # answered must not let the claim go through on that answer.
    for agent_id in dict.fromkeys(call.agent_id for call in run.calls):
        registry.require(agent_id)
    routing = route_claim(
        run.extraction,
        coverage,
        risk,
        recommendation,
        critic_unresolved=unresolved,
        critic_changed=run.critic_changed(),
        injection_signals=injection_signals,
        tool_result_signals=tool_result_signals(run.tool_calls),
        policy=policy,
        claim_text=source_text(claim),
        documents_text=documents_text(claim),
        submitted_on=utc_date(claim.submitted_at),
        sent_documents_text=documents_text(run.sent or claim),
    )
    return TriageResult(
        claim_id=claim.claim_id,
        extraction=run.extraction,
        coverage=coverage,
        risk=risk,
        recommendation=recommendation,
        routing=routing,
        agent_calls=run.calls,
        critic_reviews=run.reviews,
        revision_history=run.history,
        code_corrections=run.code_corrections,
        tool_calls=run.tool_calls,
        revisions=run.revisions,
        critic_unresolved=unresolved,
    )
