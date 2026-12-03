"""The adjuster approval gate: what the adjuster sees, and the rules a decision must pass.

The evidence pack is everything the AI found, in one record. It is stored under its SHA-256
(governance/audit.py), the adjuster must quote that hash back, and their signature covers it, so
the record shows which evidence the decision was made on. Decisions are checked in code: the
adjuster must be registered, the decision signed with their key (governance/signing.py) and
within their authority, the payout must fit a USD claim, paying a flagged claim needs a senior
adjuster, and changing the AI's recommendation needs a reason.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from hall_monitor import strict_yaml
from hall_monitor.claims.amounts import stated_figures
from hall_monitor.claims.models import ClaimSubmission, NextStep, RiskLevel, Route, TriageResult
from hall_monitor.claims.routing import claimed_total_traced
from hall_monitor.governance import signing
from hall_monitor.governance.approval_signing import unsigned_reason, verified_approvals
from hall_monitor.governance.audit import evidence_body, sha256
from hall_monitor.governance.deployment import in_deployment
from hall_monitor.registry import ADJUSTERS_FILENAME, DEFAULT_REGISTRY_DIR

ADJUSTERS_FILE = DEFAULT_REGISTRY_DIR / ADJUSTERS_FILENAME
MIN_REASON_LENGTH = 20


class Adjuster(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    name: str
    role: str
    authority_limit_usd: float = Field(gt=0, allow_inf_nan=False)
    may_pay_flagged: bool
    public_key: str
    demo_key: bool = False


def load_adjusters(path: Path = ADJUSTERS_FILE) -> dict[str, Adjuster]:
    """The adjusters file, refused whole (ValueError, without the file's values) if it doesn't
    parse, an entry isn't valid (an authority limit must be a finite number above 0: a NaN
    limit would let any payout pass), or an ID is listed twice (the later entry could otherwise
    change someone's authority)."""
    try:
        entries = strict_yaml.load(path.read_text())["adjusters"]
        adjusters = [Adjuster.model_validate(a) for a in entries]
    except yaml.YAMLError:
        raise ValueError(f"{path.name} isn't valid YAML") from None
    except (KeyError, TypeError):
        raise ValueError(f"{path.name} has no list of adjusters") from None
    except ValidationError as exc:
        fields = ", ".join(sorted({".".join(map(str, e["loc"])) for e in exc.errors()}))
        raise ValueError(f"{path.name} has an entry that isn't valid ({fields})") from None
    seen: dict[str, Adjuster] = {}
    for adjuster in adjusters:
        if adjuster.id in seen:
            raise ValueError(f"{adjuster.id} is listed twice in {path.name}")
        seen[adjuster.id] = adjuster
    return seen


def uses_demo_key(adjuster: Adjuster) -> bool:
    """Whether the adjuster's key is the one anyone can derive from the public seed, whatever
    the file's demo_key label says (review 57)."""
    from hall_monitor.governance.approval_signing import is_demo_key

    return is_demo_key(adjuster.id, adjuster.public_key)


def adjusters_digest(adjusters: dict[str, Adjuster]) -> str:
    """Hash of the adjusters' canonical content, so comments and layout don't count as a
    change. Recorded in registry/approvals.yaml like the budgets' digest."""
    body = [a.model_dump(mode="json") for a in adjusters.values()]
    return sha256(json.dumps(body, sort_keys=True, separators=(",", ":")))


class AdjustersNotApproved(ValueError):
    pass


def approved_adjusters(registry_dir: Path = DEFAULT_REGISTRY_DIR) -> dict[str, Adjuster]:
    """The adjusters file, if its digest is the approved one in registry/approvals.yaml;
    otherwise AdjustersNotApproved, and no decision can be validated against it. An adjusters
    or approvals file that can't be read or doesn't validate is refused the same way."""
    try:
        adjusters = load_adjusters(registry_dir / ADJUSTERS_FILENAME)
    except Exception as exc:
        raise AdjustersNotApproved(
            f"adjusters not approved: {ADJUSTERS_FILENAME} can't be read ({type(exc).__name__})"
        ) from None
    demo = sorted(a.id for a in adjusters.values() if uses_demo_key(a))
    if demo and in_deployment():
        raise AdjustersNotApproved(
            f"adjusters not approved: {', '.join(demo)} hold the public demo key, which a "
            "deployment refuses"
        )
    # Only an approval the claims owner and a risk approver signed counts (HM-01); an approvals
    # file that is missing or unreadable approves nothing.
    approved = (verified_approvals(registry_dir)["adjusters"] or {}).get("digest")
    if adjusters_digest(adjusters) != approved:
        raise AdjustersNotApproved(
            f"adjusters not approved: {ADJUSTERS_FILENAME} "
            f"{unsigned_reason(registry_dir, 'adjusters', adjusters_digest(adjusters))}"
        )
    return adjusters


class AdjusterDecision(BaseModel):
    """What the adjuster submits."""

    model_config = ConfigDict(extra="forbid")

    adjuster_id: str
    next_step: NextStep
    payout_usd: float = Field(ge=0, allow_inf_nan=False)
    reason: str = ""
    evidence_sha256: str = Field(description="The hash of the evidence pack they reviewed.")
    signature: str = Field("", description="The adjuster's Ed25519 signature (base64).")

    def signed(self, claim_id: str, key: Ed25519PrivateKey) -> AdjusterDecision:
        message = signing.decision_message(claim_id, self.model_dump(mode="json"))
        return self.model_copy(update={"signature": signing.sign(message, key)})


class FinalDecision(BaseModel):
    """The decision of record for a claim, by a person or by the automatic route."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str
    decided_by: str  # "auto" or "adjuster:<id>"
    adjuster_name: str | None
    next_step: NextStep
    payout_usd: float
    ai_next_step: NextStep
    ai_payout_usd: float | None
    overrode_ai: bool
    reason: str
    routing_reasons: list[str]
    evidence_sha256: str
    decided_at: str
    # True when the signature was made with a public demo key (registry/adjusters.yaml), so the
    # record shows the decision proves nothing about who made it.
    signed_with_demo_key: bool = False


class DecisionRejected(ValueError):
    pass


# What the AI concluded, left out of a blind pack (shadow mode, claims/rollout.py): its
# recommendation, its coverage finding and payout, the critic's changes to them, and the
# routing reasons, which spell them out ("recommended deny", "payout 7,500.00 above ...") and
# whose absence says the rule would pay (review 53). The risk level and flags stay: they decide
# who may approve a payment.
AI_JUDGEMENT = ("coverage", "recommendation", "critic_changes", "routing_reasons")


def build_evidence_pack(
    result: TriageResult, claim: ClaimSubmission, *, blind: bool = False
) -> dict:
    """Everything the adjuster needs to decide, without reading the raw traces. blind leaves
    out the AI's own conclusions (shadow mode), so the adjuster's decision checks them."""
    pack = _full_pack(result, claim)
    if not blind:
        return pack
    blind_pack = {k: v for k, v in pack.items() if k not in AI_JUDGEMENT} | {"blind": True}
    # What code's own checks found stays: blind hides the AI's answer, not a duplicate, a
    # claimant who isn't the insured or code's fraud signals (review 67). Only when there is
    # something, so a pack with none hashes as it did before.
    if result.routing.code_findings:
        blind_pack["code_findings"] = result.routing.code_findings
    if result.routing.code_flags:
        blind_pack["code_flags"] = [f.value for f in result.routing.code_flags]
    return blind_pack


def _full_pack(result: TriageResult, claim: ClaimSubmission) -> dict:
    extraction = result.extraction
    return {
        "claim_id": result.claim_id,
        "submitted_at": claim.submitted_at.isoformat(),
        "documents": [a.filename for a in claim.attachments],
        "extraction": extraction.model_dump(mode="json") if extraction else None,
        "coverage": result.coverage.model_dump(mode="json") if result.coverage else None,
        "risk": result.risk.model_dump(mode="json") if result.risk else None,
        "recommendation": result.recommendation.model_dump(mode="json"),
        "routing_reasons": result.routing.reasons,
        "critic_changes": [
            {
                "stage": r.stage.value,
                "round": r.round,
                "changed": {f: [r.before.get(f), r.after.get(f)] for f in r.changed_fields},
            }
            for r in result.revision_history
            if r.changed_fields
        ],
        "critic_unresolved": result.critic_unresolved,
        "code_corrections": result.code_corrections,
        "records_looked_up": [
            {
                "actor": t.actor,
                "tool": t.tool,
                "allowed": t.allowed,
                # Only when a result addressed the AI, so a pack built before this field
                # existed hashes the same (ADR 0035).
                **({"injection_signals": t.injection_signals} if t.injection_signals else {}),
            }
            for t in result.tool_calls
        ],
        "stopped_reason": result.stopped_reason,
        "injection_signals": result.injection_signals,
    }


def evidence_sha256(pack: dict) -> str:
    """The pack's hash: the same one the audit log stores it under."""
    return sha256(evidence_body(pack))


def ai_payout(result: TriageResult) -> float | None:
    return result.coverage.covered_amount if result.coverage else None


def changes_ai(decision: AdjusterDecision, result: TriageResult) -> bool:
    """The adjuster chose a different next step, or a different payout on a payment."""
    return decision.next_step is not result.recommendation.next_step or (
        decision.next_step is NextStep.PAY
        and abs(decision.payout_usd - (ai_payout(result) or 0)) > 0.005
    )


def _documents_bound(claim_text: str, extraction, in_usd: bool) -> float:
    """The largest dollar figure in what the claimant sent, however it is written ("$80k",
    "eighty thousand dollars"), with the intake's total when the claim is in USD: the bound on
    what may be refused when the total can't be traced."""
    figures = stated_figures(claim_text)
    if extraction is not None and in_usd:
        figures.append(extraction.total_claimed)
    return max(figures, default=0.0)


def validate_decision(
    decision: AdjusterDecision,
    result: TriageResult,
    pack_sha256: str,
    adjusters: dict[str, Adjuster],
    *,
    blind: bool = False,
    claim_text: str | None = None,
) -> Adjuster:
    """Return the adjuster if the decision may stand; otherwise raise DecisionRejected. blind
    (shadow mode): the adjuster didn't see the AI's answer, so every decision needs a reason."""
    adjuster = adjusters.get(decision.adjuster_id)
    if adjuster is None:
        raise DecisionRejected("the decision names an adjuster who isn't registered")
    message = signing.decision_message(result.claim_id, decision.model_dump(mode="json"))
    if not signing.verify(message, decision.signature, adjuster.public_key):
        raise DecisionRejected(f"the decision isn't signed with {adjuster.id}'s key")
    if decision.evidence_sha256 != pack_sha256:
        raise DecisionRejected("evidence hash doesn't match the current evidence pack")
    extraction = result.extraction
    in_usd = extraction is not None and extraction.currency.strip().upper() == "USD"
    traced = claimed_total_traced(result.routing, stopped=result.stopped_reason is not None)
    # The amount claimed, in USD, or None when it can't be compared with USD payouts and limits:
    # nothing was extracted, the claim is in another currency, or the documents don't support
    # the intake's total (or the claim stopped before they were checked). The limits never rest
    # on an agent's reading alone (Review 46).
    claimed = extraction.total_claimed if in_usd and traced else None
    senior = adjuster.may_pay_flagged
    if decision.next_step in (NextStep.PAY, NextStep.DENY) and claimed is None and not senior:
        if extraction is None:
            why = "has no amount extracted"
        elif not in_usd:
            why = f"is in {extraction.currency}"
        else:
            why = "has a claimed total the documents don't support (or it was never checked)"
        raise DecisionRejected(
            f"this claim {why}, so its amount can't be checked against USD limits; "
            "a senior adjuster must decide"
        )
    if decision.next_step is NextStep.DENY and claimed is not None:
        if claimed > adjuster.authority_limit_usd:
            raise DecisionRejected(
                f"denying {claimed:,.2f} exceeds {adjuster.id}'s authority of "
                f"{adjuster.authority_limit_usd:,.0f}; a senior adjuster must decide"
            )
    bounded = extraction is None or in_usd  # another currency has no dollar bound
    if decision.next_step is NextStep.DENY and claimed is None and claim_text and bounded:
        # The total can't be traced, so it can't bound the denial: the largest dollar figure in
        # what the claimant sent does, with the intake's total when the claim is in USD (the
        # workflow always passes claim_text). Above the senior adjuster's authority, nobody may
        # deny it here. A claim in another currency has no dollar bound (HM-05's gaps).
        # Any figure counts, a cover limit in a policy schedule too: a person with the authority
        # decides a claim whose documents show more than this adjuster may deny (review 55).
        at_most = _documents_bound(claim_text, extraction, in_usd)
        if at_most > adjuster.authority_limit_usd:
            raise DecisionRejected(
                f"this claim's total can't be traced and its documents show figures up to "
                f"{at_most:,.2f}, above {adjuster.id}'s authority of "
                f"{adjuster.authority_limit_usd:,.0f}; a person with that authority decides "
                "outside this step"
            )
    if decision.next_step is NextStep.PAY:
        if decision.payout_usd <= 0:
            raise DecisionRejected("a payment needs a payout above 0")
        if claimed is not None and decision.payout_usd > claimed + 0.005:
            raise DecisionRejected(f"payout exceeds the {claimed:,.2f} claimed")
        if decision.payout_usd > adjuster.authority_limit_usd:
            raise DecisionRejected(
                f"payout exceeds {adjuster.id}'s authority of "
                f"{adjuster.authority_limit_usd:,.0f}; a senior adjuster must decide"
            )
        # Paying less than was claimed refuses the rest: a partial denial, held to the same
        # authority as a denial (review 67), so a token payment can't refuse what the adjuster
        # couldn't deny outright.
        refused = claimed - decision.payout_usd if claimed is not None else 0.0
        if refused > adjuster.authority_limit_usd + 0.005:
            raise DecisionRejected(
                f"refusing {refused:,.2f} of the {claimed:,.2f} claimed exceeds {adjuster.id}'s "
                f"authority of {adjuster.authority_limit_usd:,.0f}; a senior adjuster must decide"
            )
        if claimed is None and claim_text and bounded:
            # The total can't be traced: the largest figure in the documents bounds what a
            # payment refuses, as it bounds a denial (review 67).
            at_most = _documents_bound(claim_text, extraction, in_usd)
            if at_most - decision.payout_usd > adjuster.authority_limit_usd + 0.005:
                raise DecisionRejected(
                    f"this claim's total can't be traced and its documents show figures up to "
                    f"{at_most:,.2f}, above {adjuster.id}'s authority of "
                    f"{adjuster.authority_limit_usd:,.0f}; a person with that authority decides "
                    "outside this step"
                )
        if result.risk is None and not senior:
            # Stopped before the fraud check (or before intake): nothing bounds or vets this
            # payment except the person, so it needs the senior authority.
            raise DecisionRejected(
                "paying a claim the AI never assessed for fraud needs a senior adjuster"
            )
        agent_flagged = result.risk and (
            result.risk.flags or result.risk.level is not RiskLevel.LOW
        )
        # Code's own fraud signals count like the agent's (ADR 0045, review 65), a duplicate of
        # an earlier claim's documents among them (review 67).
        if agent_flagged or result.routing.code_flags:
            if not senior:
                raise DecisionRejected(
                    "paying a claim with a fraud flag or above-low risk needs a senior adjuster"
                )
        # The schedule of benefits caps what the policy pays (benefits.py). Paying above it is
        # outside the contract: a senior adjuster may, with a written reason, in case code's
        # ceiling is wrong, but matching the AI's payout is no reason (review 67).
        ceiling = result.routing.payable_ceiling_usd
        if ceiling is not None and decision.payout_usd > ceiling + 0.005:
            above = (
                f"paying {decision.payout_usd:,.2f}, above the {ceiling:,.2f} the schedule of "
                "benefits allows,"
            )
            if not senior:
                raise DecisionRejected(f"{above} needs a senior adjuster")
            if len(decision.reason.strip()) < MIN_REASON_LENGTH:
                raise DecisionRejected(
                    f"{above} needs a reason of at least {MIN_REASON_LENGTH} characters"
                )
    elif decision.payout_usd != 0:
        raise DecisionRejected(f"{decision.next_step.value} can't carry a payout")
    partial = (
        decision.next_step is NextStep.PAY
        and claimed is not None
        and decision.payout_usd + 0.005 < claimed
    )
    needs_reason = (
        blind or changes_ai(decision, result) or decision.next_step is NextStep.DENY or partial
    )
    if needs_reason and len(decision.reason.strip()) < MIN_REASON_LENGTH:
        if partial and not blind:
            raise DecisionRejected(
                "paying less than was claimed is a partial denial and needs a reason of at least "
                f"{MIN_REASON_LENGTH} characters"
            )
        if blind:
            raise DecisionRejected(
                "in shadow mode every decision needs a reason of at least "
                f"{MIN_REASON_LENGTH} characters"
            )
        raise DecisionRejected(
            "overriding the AI or denying a claim needs a reason of at least "
            f"{MIN_REASON_LENGTH} characters"
        )
    return adjuster


def final_from_adjuster(
    decision: AdjusterDecision, adjuster: Adjuster, result: TriageResult, pack_sha256: str
) -> FinalDecision:
    payout = ai_payout(result)
    return FinalDecision(
        claim_id=result.claim_id,
        decided_by=f"adjuster:{adjuster.id}",
        adjuster_name=adjuster.name,
        next_step=decision.next_step,
        payout_usd=decision.payout_usd,
        ai_next_step=result.recommendation.next_step,
        ai_payout_usd=payout,
        overrode_ai=changes_ai(decision, result),
        reason=decision.reason,
        routing_reasons=result.routing.reasons,
        evidence_sha256=pack_sha256,
        decided_at=datetime.now(UTC).isoformat(timespec="seconds"),
        signed_with_demo_key=uses_demo_key(adjuster),
    )


def audit_payload(final: FinalDecision, reason_hmac: str, signature: str | None = None) -> dict:
    """The final decision as the audit log keeps it: the adjuster's ID, not their name, and a
    keyed hash of the written reason, not its text (it can hold medical detail, and the log
    can't be erased). The full decision stays in the workflow's record."""
    payload = final.model_dump(mode="json", exclude={"adjuster_name", "reason"})
    payload["reason_hmac"] = reason_hmac
    if signature is not None:
        payload["signature"] = signature
    return payload


def final_auto(result: TriageResult, pack_sha256: str) -> FinalDecision:
    """A claim the routing rule let through: the AI's recommendation stands, as routed."""
    if result.routing.route is not Route.AUTO or result.coverage is None:
        raise ValueError(f"{result.claim_id} wasn't routed automatically; a person must decide")
    return FinalDecision(
        claim_id=result.claim_id,
        decided_by="auto",
        adjuster_name=None,
        next_step=result.recommendation.next_step,
        payout_usd=result.coverage.covered_amount,
        ai_next_step=result.recommendation.next_step,
        ai_payout_usd=result.coverage.covered_amount,
        overrode_ai=False,
        reason="Small, clean claim: routed automatically by the routing rule.",
        routing_reasons=[],
        evidence_sha256=pack_sha256,
        decided_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
