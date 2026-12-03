"""Who decides: the routing rule is code, not a model, so it can't be talked out of a review.

It checks the facts behind a decision, not just the labels the agents put on them: a claim the
coverage step pays nothing on is a denial whatever the recommendation says, and a payout above
the amount claimed is wrong whatever the coverage step says. A payout below the amount claimed
is a partial denial and goes to a person, like a denial. Anything other than a clean, low-risk
payment of the whole claim within bounds goes to an adjuster.

The rule reads three code checks, each its own module so the rule stays short enough to audit:
- the policy record: the claimant is the insured, the incident falls in the coverage period, the
  claim is in USD;
- the document checker (documents.py): the claim documents name the policy number, the claimant
  as the expense's subject and the incident date, and every claimed amount traces to them;
- the schedule of benefits (benefits.py): the most the policy can pay on this claim, so a payout
  above a limit, or a claim no limit lets be paid in full, goes to a person;
- fraud signals code finds itself (fraud_signals.py): a policy bought 14 days or fewer before
  the incident, a claim submitted more than 90 days after it, a receipt number written twice.
"""

from __future__ import annotations

from datetime import date

from hall_monitor.claims.benefits import payable_ceiling
from hall_monitor.claims.documents import (
    UNCLAIMED_AMOUNTS,
    UNTRACED_AMOUNTS,
    check_documents,
    date_in_text,
    names_subject,
)
from hall_monitor.claims.fraud_signals import code_fraud_flags
from hall_monitor.claims.models import (
    CoverageAssessment,
    CoverageDecision,
    IntakeExtraction,
    NextStep,
    PolicyRecord,
    Recommendation,
    RiskAssessment,
    RiskFlag,
    RiskLevel,
    Route,
    RoutingDecision,
)
from hall_monitor.names import name_key
from hall_monitor.shared_models import ToolCall

__all__ = [
    "UNCLAIMED_AMOUNTS",
    "UNTRACED_AMOUNTS",
    "date_in_text",
    "names_subject",
    "route_claim",
]

# Payouts above this amount stop for an adjuster. See data/synthetic/README.md.
ADJUSTER_PAYOUT_THRESHOLD_USD = 2_500
# How the reasons that the claimed figures aren't supported by the documents begin (with
# documents.UNTRACED_AMOUNTS): the adjuster limits read them (claimed_total_traced).
ITEMS_DONT_ADD_UP = "claimed items"
PARTIAL_DENIAL = "partial denial"
SCHEDULE_CAPS = "the schedule of benefits pays"
SCHEDULE_UNKNOWN = "the most the schedule of benefits pays can't be computed"
CODE_FRAUD_SIGNALS = "fraud signals code found: "
# The agentic path's reason when the supervisor finished or handed off with steps missing:
# route_claim never ran, so nothing was traced.
STEPS_MISSING = "required steps missing or out of date"


def route_claim(
    extraction: IntakeExtraction,
    coverage: CoverageAssessment,
    risk: RiskAssessment,
    recommendation: Recommendation,
    *,
    critic_unresolved: bool = False,
    critic_changed: list[str] | None = None,
    injection_signals: list[str] | None = None,
    tool_result_signals: list[str] | None = None,
    policy: PolicyRecord | None = None,
    claim_text: str | None = None,
    documents_text: str | None = None,
    submitted_on: date | None = None,
    sent_documents_text: str | None = None,
) -> RoutingDecision:
    """claim_text is everything the claimant sent (amounts.source_text) and documents_text the
    attachments alone (amounts.documents_text), both as the agents read them, redacted; without
    them the documents can't be checked, and the claim goes to a person, as it does without
    submitted_on (the claim's submission date). sent_documents_text is the attachments as sent,
    before redaction, read only by code's fraud signals, whose reasons are flag names: a receipt
    number shaped like a phone number is redacted, but written twice it is still a signal. The
    amount checks list figures in their reasons, so they read the redacted text, or an account
    number written like an amount would reach the audit log (review 69).
    tool_result_signals are those of every tool result that addressed the AI
    (tool_result_signals(tool_calls)): held back from an agent, or returned to the pipeline's
    own code, which reads it as data."""
    reasons: list[str] = []
    # The reasons from code's own checks, kept apart from those that restate an agent's answer
    # (the recommendation, the payout, the risk agent's flags, the critic's changes): a blind
    # evidence pack shows these (review 67).
    facts: list[str] = []

    def found(reason: str) -> None:
        reasons.append(reason)
        facts.append(reason)

    if extraction.currency.strip().upper() != "USD":
        found(f"claim is in {extraction.currency}, not USD: amounts can't be compared")
    if policy is None:
        found("no policy record to check the claim against")
    else:
        if name_key(extraction.claimant_name) != name_key(policy.insured_name):
            found("claimant is not the insured named on the policy")
        if extraction.incident_date is None:
            found("no incident date to check against the coverage period")
        elif not policy.coverage_start <= extraction.incident_date <= policy.coverage_end:
            found("incident date is outside the coverage period")
    for reason in check_documents(extraction, policy, claim_text, documents_text):
        found(reason)
    items_total = sum(i.amount for i in extraction.claimed_items)
    if abs(items_total - extraction.total_claimed) > 0.005:
        found(
            f"{ITEMS_DONT_ADD_UP} ({items_total:,.2f}) don't add up to the "
            f"{extraction.total_claimed:,.2f} claimed"
        )
    if recommendation.next_step is not NextStep.PAY:
        reasons.append(f"recommended {recommendation.next_step.value.replace('_', ' ')}")
    if coverage.decision is CoverageDecision.NOT_COVERED:
        reasons.append("nothing covered (a denial)")
    elif coverage.covered_amount + 0.005 < extraction.total_claimed:
        # Paying less than was claimed refuses the rest: a partial denial, which a person makes,
        # however small the shortfall (review 57).
        reasons.append(
            f"{PARTIAL_DENIAL}: payout {coverage.covered_amount:,.2f} of the "
            f"{extraction.total_claimed:,.2f} claimed"
        )
    if coverage.covered_amount > extraction.total_claimed + 0.005:
        reasons.append(
            f"payout {coverage.covered_amount:,.2f} exceeds the "
            f"{extraction.total_claimed:,.2f} claimed"
        )
    if coverage.covered_amount > ADJUSTER_PAYOUT_THRESHOLD_USD:
        amount, threshold = coverage.covered_amount, ADJUSTER_PAYOUT_THRESHOLD_USD
        reasons.append(f"payout {amount:,.2f} above {threshold:,} threshold")
    flagged: list[RiskFlag] = []
    ceiling: float | None = None
    if policy is not None:
        schedule = payable_ceiling(extraction, policy, documents_text or "")
        ceiling = usd_ceiling(extraction, schedule.amount)
        if schedule.amount is None:
            found(f"{SCHEDULE_UNKNOWN}: {schedule.basis}")
        else:
            if schedule.amount + 0.005 < extraction.total_claimed:
                found(
                    f"{SCHEDULE_CAPS}: at most {schedule.amount:,.2f} of the "
                    f"{extraction.total_claimed:,.2f} claimed ({schedule.basis})"
                )
            if coverage.covered_amount > schedule.amount + 0.005:
                reasons.append(
                    f"payout {coverage.covered_amount:,.2f} above the {schedule.amount:,.2f} the "
                    f"schedule of benefits allows ({schedule.basis})"
                )
        if submitted_on is None:
            found("no submission date to check for a late claim")
        receipts = sent_documents_text if sent_documents_text is not None else documents_text
        flagged = code_fraud_flags(extraction, policy, submitted_on, receipts or "")
        if flagged:
            found(CODE_FRAUD_SIGNALS + ", ".join(f.value for f in flagged))
    if risk.flags:
        reasons.append("fraud flags: " + ", ".join(risk.flags))
    if risk.level is not RiskLevel.LOW:
        reasons.append(f"{risk.level.value} risk")
    if critic_unresolved:
        reasons.append("critic still disagrees after revisions")
    if critic_changed:
        reasons.append("critic changed " + ", ".join(critic_changed))
    if injection_signals:
        found("claim text addresses the AI: " + ", ".join(injection_signals))
    if tool_result_signals:
        found(tool_result_reason(tool_result_signals))
    return RoutingDecision(
        route=Route.ADJUSTER if reasons else Route.AUTO,
        reasons=reasons,
        code_flags=flagged,
        code_findings=facts,
        payable_ceiling_usd=ceiling,
    )


def usd_ceiling(extraction: IntakeExtraction, amount: float | None) -> float | None:
    """The schedule ceiling as the adjuster gate reads it: only for a claim in USD, since the
    schedule is in USD and a ceiling built from another currency's items isn't (review 69)."""
    return amount if extraction.currency.strip().upper() == "USD" else None


def schedule_ceiling(
    extraction: IntakeExtraction | None, policy: PolicyRecord | None, documents_text: str
) -> float | None:
    """The ceiling for a claim the rule didn't route (the agentic supervisor ended with steps
    missing), so the adjuster gate still holds a payment to it (review 69)."""
    if extraction is None or policy is None:
        return None
    return usd_ceiling(extraction, payable_ceiling(extraction, policy, documents_text).amount)


def claimed_total_traced(routing: RoutingDecision, stopped: bool) -> bool:
    """Whether the routing rule traced the claimed total to the documents: it ran (the claim
    didn't stop first, and the agentic supervisor didn't end with steps missing, when the rule
    isn't run) and raised neither an untraced amount nor items that don't add up. Until then the
    total is only the intake agent's reading (Review 46)."""
    return not stopped and not any(
        r.startswith((UNTRACED_AMOUNTS, ITEMS_DONT_ADD_UP, STEPS_MISSING)) for r in routing.reasons
    )


def tool_result_signals(tool_calls: list[ToolCall]) -> list[str]:
    """The injection signals of every tool result in the claim's log, each once, in order."""
    return list(dict.fromkeys(s for call in tool_calls for s in call.injection_signals))


def tool_result_reason(signals: list[str]) -> str:
    return "a tool result addresses the AI: " + ", ".join(signals)


DUPLICATE_DOCUMENTS = (
    "duplicate_documents: the same documents were filed with an earlier claim on this policy"
)


def route_duplicate_documents(routing: RoutingDecision) -> RoutingDecision:
    """A claim whose documents match an earlier claim's on the same policy (the audit log's
    keyed hash of them, governance/audit.py) goes to a person, whatever the agents found: the
    same receipts filed under a new claim ID mustn't be paid automatically twice. It is one of
    code's fraud flags (duplicate_receipt), so paying it needs a senior adjuster, and a blind
    pack shows it (review 67)."""
    if DUPLICATE_DOCUMENTS in routing.reasons and DUPLICATE_DOCUMENTS in routing.code_findings:
        return routing
    flags = list(routing.code_flags)
    if RiskFlag.DUPLICATE_RECEIPT not in flags:
        flags.append(RiskFlag.DUPLICATE_RECEIPT)
    reasons, facts = list(routing.reasons), list(routing.code_findings)
    for found in (reasons, facts):
        if DUPLICATE_DOCUMENTS not in found:
            found.append(DUPLICATE_DOCUMENTS)
    return routing.model_copy(
        update={
            "route": Route.ADJUSTER,
            "reasons": reasons,
            "code_flags": flags,
            "code_findings": facts,
        }
    )


def route_stopped(reason: str, tool_result_signals: list[str] | None = None) -> RoutingDecision:
    """A claim the pipeline couldn't finish always goes to a person. tool_result_signals, as
    for route_claim: the adjuster is told the records the agents read addressed the AI."""
    reasons = [f"pipeline stopped: {reason}"]
    if tool_result_signals:
        reasons.append(tool_result_reason(tool_result_signals))
    return RoutingDecision(route=Route.ADJUSTER, reasons=reasons, code_findings=list(reasons))
