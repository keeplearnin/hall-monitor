"""The adjuster decision rules, checked directly (no workflow, no network)."""

import pytest

from hall_monitor.claims.approval import (
    DecisionRejected,
    audit_payload,
    final_auto,
    final_from_adjuster,
    load_adjusters,
    validate_decision,
)
from hall_monitor.claims.data import load_ground_truth
from hall_monitor.claims.models import (
    CoverageAssessment,
    NextStep,
    Recommendation,
    RiskAssessment,
    RiskLevel,
    Route,
    RoutingDecision,
    TriageResult,
)
from hall_monitor.claims.routing import (
    ITEMS_DONT_ADD_UP,
    STEPS_MISSING,
    UNTRACED_AMOUNTS,
    route_stopped,
)
from tests.fakes import signed_decision

ADJUSTERS = load_adjusters()
PACK = "e" * 64
REASON = "Checked the documents myself; payment is supported."


def _triaged(claim_id: str, route: Route = Route.ADJUSTER) -> TriageResult:
    truth = load_ground_truth(claim_id)
    return TriageResult(
        claim_id=claim_id,
        extraction=truth.extraction,
        coverage=CoverageAssessment(**truth.coverage.model_dump()),
        risk=RiskAssessment(**truth.risk.model_dump(), reasoning=""),
        recommendation=Recommendation(next_step=truth.next_step, reasons=[]),
        routing=RoutingDecision(route=route, reasons=[]),
        agent_calls=[],
    )


def _stopped(claim_id: str, *, extracted: bool) -> TriageResult:
    truth = load_ground_truth(claim_id)
    reason = "agent refused or returned no usable output"
    return TriageResult(
        claim_id=claim_id,
        extraction=truth.extraction if extracted else None,
        coverage=None,
        risk=None,
        recommendation=Recommendation(next_step=NextStep.REQUEST_INFORMATION, reasons=[reason]),
        routing=route_stopped(reason),
        agent_calls=[],
        stopped_reason=reason,
    )


def _decide(result: TriageResult, adjuster: str, step: NextStep, payout: float = 0.0, **extra):
    decision = signed_decision(
        result.claim_id,
        adjuster_id=adjuster,
        next_step=step,
        payout_usd=payout,
        reason=extra.get("reason", REASON),
        evidence_sha256=PACK,
    )
    return decision, validate_decision(decision, result, PACK, ADJUSTERS)


@pytest.mark.parametrize("extracted", [True, False], ids=["risk-unassessed", "nothing-extracted"])
def test_paying_a_claim_the_ai_never_assessed_needs_a_senior_adjuster(extracted):
    result = _stopped("claim_001", extracted=extracted)
    with pytest.raises(DecisionRejected, match="senior adjuster"):
        _decide(result, "adj-101", NextStep.PAY, 100.0)
    _decide(result, "adj-201", NextStep.PAY, 100.0)  # the senior adjuster may


def test_denying_more_than_your_authority_needs_a_senior_adjuster():
    result = _triaged("claim_003")  # 6,480 claimed; adj-101's authority is 5,000
    with pytest.raises(DecisionRejected, match="authority"):
        _decide(result, "adj-101", NextStep.DENY)
    _decide(result, "adj-201", NextStep.DENY)


@pytest.mark.parametrize(
    "reason",
    [
        f"{UNTRACED_AMOUNTS} in USD: 820.00",
        f"{ITEMS_DONT_ADD_UP} (820.00) don't add up",
        # The agentic path's supervisor handed off before coverage ran: route_claim never
        # traced the amounts, and nothing stopped (review 46 re-review).
        f"{STEPS_MISSING}: coverage_check, risk_fraud",
    ],
    ids=["untraced", "items-dont-add-up", "steps-missing"],
)
def test_a_claimed_total_the_documents_dont_support_needs_a_senior_adjuster(reason):
    """Review 46, H2: claim_016 is 8,200 in its documents; an intake that read 820 let adj-101
    (authority 5,000) deny it, though routing had already said 820 wasn't in the documents."""
    truth = load_ground_truth("claim_016")
    understated = truth.extraction.model_copy(update={"total_claimed": 820.0})
    result = _triaged("claim_016").model_copy(
        update={
            "extraction": understated,
            "routing": RoutingDecision(route=Route.ADJUSTER, reasons=[reason]),
        }
    )
    for step, payout in ((NextStep.DENY, 0.0), (NextStep.PAY, 100.0)):
        with pytest.raises(DecisionRejected, match="senior adjuster"):
            _decide(result, "adj-101", step, payout)
    _decide(result, "adj-201", NextStep.DENY)


def test_denying_a_claim_that_stopped_before_its_amounts_were_checked_needs_a_senior():
    result = _stopped("claim_001", extracted=True)  # the total is the intake's, never traced
    with pytest.raises(DecisionRejected, match="senior adjuster"):
        _decide(result, "adj-101", NextStep.DENY)
    _decide(result, "adj-201", NextStep.DENY)


def test_a_demo_key_signature_is_marked_in_the_record():
    result = _triaged("claim_003")
    decision, adjuster = _decide(result, "adj-201", NextStep.PAY, 6480.0)
    final = final_from_adjuster(decision, adjuster, result, PACK)
    assert final.signed_with_demo_key is True
    assert audit_payload(final, "h", decision.signature)["signed_with_demo_key"] is True


@pytest.mark.parametrize(
    ("step", "payout", "overrode"),
    [(NextStep.PAY, 6480.0, False), (NextStep.PAY, 6000.0, True), (NextStep.INVESTIGATE, 0, True)],
)
def test_the_recorded_override_matches_the_rule_that_demanded_a_reason(step, payout, overrode):
    result = _triaged("claim_003")  # the AI recommends paying 6,480
    decision, adjuster = _decide(result, "adj-201", step, payout)
    assert final_from_adjuster(decision, adjuster, result, PACK).overrode_ai is overrode
    if overrode:
        with pytest.raises(DecisionRejected, match="reason"):
            _decide(result, "adj-201", step, payout, reason="")


def test_an_automatic_decision_needs_an_automatic_route():
    with pytest.raises(ValueError, match="routed automatically"):
        final_auto(_triaged("claim_003", route=Route.ADJUSTER), PACK)


# --- Phase A5: from the end-of-phase review ---------------------------------------------


def _in_currency(claim_id: str, currency: str, total: float) -> TriageResult:
    result = _triaged(claim_id)
    extraction = result.extraction.model_copy(update={"currency": currency, "total_claimed": total})
    return result.model_copy(update={"extraction": extraction})


@pytest.mark.parametrize(
    ("step", "payout"), [(NextStep.PAY, 500.0), (NextStep.DENY, 0.0)], ids=["pay", "deny"]
)
def test_a_claim_not_in_usd_needs_a_senior_adjuster(step, payout):
    # JPY 100,000 is about $650. Limits are in USD and nothing converts currency, so only a
    # senior adjuster may decide; the payout is capped by their authority, not by the claim.
    result = _in_currency("claim_001", "JPY", 100_000)
    with pytest.raises(DecisionRejected, match="senior adjuster"):
        _decide(result, "adj-101", step, payout)
    _decide(result, "adj-201", step, payout)


def test_denying_a_claim_nothing_was_extracted_from_needs_a_senior_adjuster():
    result = _stopped("claim_001", extracted=False)  # the amount claimed is unknown
    with pytest.raises(DecisionRejected, match="senior adjuster"):
        _decide(result, "adj-101", NextStep.DENY)
    _decide(result, "adj-201", NextStep.DENY)


def test_paying_a_risky_claim_with_no_flags_needs_a_senior_adjuster():
    result = _triaged("claim_001")
    risky = RiskAssessment(level=RiskLevel.HIGH, flags=[], reasoning="")
    result = result.model_copy(update={"risk": risky})
    with pytest.raises(DecisionRejected, match="senior adjuster"):
        _decide(result, "adj-101", NextStep.PAY, 100.0)


# --- Review finding 10: the adjusters file -----------------------------------------------------

_ADJ = (
    "  - {{id: {id}, name: N, role: R, authority_limit_usd: {limit}, may_pay_flagged: false, "
    "public_key: k}}\n"
)


@pytest.mark.parametrize(
    "body",
    [
        _ADJ.format(id="adj-1", limit=5000) + _ADJ.format(id="adj-1", limit=25000),
        _ADJ.format(id="adj-1", limit=".nan"),
        _ADJ.format(id="adj-1", limit=".inf"),
        _ADJ.format(id="adj-1", limit=-1),
        _ADJ.format(id="adj-1", limit=0),
    ],
    ids=["duplicate id", "nan limit", "inf limit", "negative limit", "zero limit"],
)
def test_a_bad_adjusters_file_is_refused(tmp_path, body):
    """A later duplicate could raise someone's authority, and a NaN limit lets any payout pass
    (every comparison with NaN is false)."""
    bad = tmp_path / "adjusters.yaml"
    bad.write_text("adjusters:\n" + body)
    with pytest.raises(ValueError, match="adj-1|adjusters.yaml"):
        load_adjusters(bad)


def test_the_shipped_adjusters_are_approved():
    from hall_monitor.claims.approval import approved_adjusters

    assert approved_adjusters() == ADJUSTERS


def test_a_changed_adjusters_file_is_not_approved(tmp_path):
    import shutil

    from hall_monitor.claims.approval import AdjustersNotApproved, approved_adjusters
    from hall_monitor.registry import ADJUSTERS_FILENAME, APPROVALS_FILENAME, DEFAULT_REGISTRY_DIR

    shutil.copy(DEFAULT_REGISTRY_DIR / APPROVALS_FILENAME, tmp_path / APPROVALS_FILENAME)
    text = (DEFAULT_REGISTRY_DIR / ADJUSTERS_FILENAME).read_text()
    (tmp_path / ADJUSTERS_FILENAME).write_text(text.replace("5000", "50000"))
    with pytest.raises(AdjustersNotApproved, match="not the approved version"):
        approved_adjusters(tmp_path)
    (tmp_path / ADJUSTERS_FILENAME).write_text("adjusters: [")
    with pytest.raises(AdjustersNotApproved, match="can't be read"):
        approved_adjusters(tmp_path)


def test_an_unreadable_approvals_file_refuses_the_adjusters(tmp_path):
    """Review 38b: a broken or missing approvals.yaml raised a raw YAML or OS error; it refuses
    the adjusters like any other unapproved file, so the claim waits for a person."""
    import shutil

    from hall_monitor.claims.approval import AdjustersNotApproved, approved_adjusters
    from hall_monitor.registry import ADJUSTERS_FILENAME, APPROVALS_FILENAME, DEFAULT_REGISTRY_DIR

    shutil.copy(DEFAULT_REGISTRY_DIR / ADJUSTERS_FILENAME, tmp_path / ADJUSTERS_FILENAME)
    with pytest.raises(AdjustersNotApproved, match="approvals.yaml can't be read"):
        approved_adjusters(tmp_path)  # missing
    (tmp_path / APPROVALS_FILENAME).write_text("adjusters: [")
    with pytest.raises(AdjustersNotApproved, match="approvals.yaml can't be read"):
        approved_adjusters(tmp_path)
    (tmp_path / APPROVALS_FILENAME).write_text("- a list, not a mapping\n")
    with pytest.raises(AdjustersNotApproved, match="approvals.yaml can't be read"):
        approved_adjusters(tmp_path)


def test_a_senior_adjusters_denial_of_an_untraced_claim_is_bounded_by_the_documents():
    """Claims gaps: a senior adjuster could deny an untraced claim of any size. The documents'
    largest dollar figure now bounds it: above their authority, they can't deny it here."""
    truth = load_ground_truth("claim_016")
    understated = truth.extraction.model_copy(update={"total_claimed": 8_000.0})
    result = _triaged("claim_016").model_copy(
        update={
            "extraction": understated,
            "routing": RoutingDecision(
                route=Route.ADJUSTER, reasons=[f"{UNTRACED_AMOUNTS} in USD: 8,000.00"]
            ),
        }
    )
    decision = signed_decision(
        "claim_016",
        adjuster_id="adj-201",
        next_step=NextStep.DENY,
        payout_usd=0.0,
        reason=REASON,
        evidence_sha256=PACK,
    )
    big = "Hospital invoice. Surgery and stay: USD 80,000.00. Total due $80,000.00."
    with pytest.raises(DecisionRejected, match="authority"):
        validate_decision(decision, result, PACK, ADJUSTERS, claim_text=big)
    small = "Hospital invoice. Surgery $5,800.00, stay $2,400.00. Total $8,200.00."
    validate_decision(decision, result, PACK, ADJUSTERS, claim_text=small)


# --- Review 55 ----------------------------------------------------------------------------------


def _untraced(currency: str = "USD", total: float = 8_000.0) -> TriageResult:
    truth = load_ground_truth("claim_016")
    understated = truth.extraction.model_copy(update={"total_claimed": total, "currency": currency})
    return _triaged("claim_016").model_copy(
        update={
            "extraction": understated,
            "routing": RoutingDecision(
                route=Route.ADJUSTER, reasons=[f"{UNTRACED_AMOUNTS} in USD: 8,000.00"]
            ),
        }
    )


def _senior_denial():
    return signed_decision(
        "claim_016",
        adjuster_id="adj-201",
        next_step=NextStep.DENY,
        payout_usd=0.0,
        reason=REASON,
        evidence_sha256=PACK,
    )


@pytest.mark.parametrize(
    "text",
    ["Total due: 80,000 dollars", "All amounts in USD.\nSurgery and stay: 80,000.00"],
    ids=["in-words", "bare-under-usd-header"],
)
def test_a_denial_is_bounded_by_figures_written_in_words_or_under_a_usd_header(text):
    with pytest.raises(DecisionRejected, match="authority"):
        validate_decision(_senior_denial(), _untraced(), PACK, ADJUSTERS, claim_text=text)


def test_a_denial_of_a_claim_in_another_currency_isnt_bounded_by_its_dollar_signs():
    """HK$, C$ and the like are other currencies; a claim in one has no dollar bound."""
    text = "Total due HK$80,000.00"
    validate_decision(_senior_denial(), _untraced("HKD"), PACK, ADJUSTERS, claim_text=text)
    from hall_monitor.claims.amounts import usd_figures

    assert usd_figures("Fare C$9,000.00, A$9,000.00, NZ$9,000.00") == []


# --- Review 65: code's own fraud signals -------------------------------------------------------


def test_paying_a_claim_code_flagged_for_fraud_needs_a_senior_adjuster():
    """The risk agent saw nothing; code found the policy was bought days before the incident.
    The senior rule reads code's flags as well as the agent's (ADR 0045)."""
    from hall_monitor.claims.models import RiskFlag

    result = _triaged("claim_001")
    flagged = RoutingDecision(
        route=Route.ADJUSTER,
        reasons=["fraud signals code found: policy_purchased_shortly_before_incident"],
        code_flags=[RiskFlag.POLICY_PURCHASED_SHORTLY_BEFORE_INCIDENT],
    )
    result = result.model_copy(update={"routing": flagged})
    with pytest.raises(DecisionRejected, match="senior adjuster"):
        _decide(result, "adj-101", NextStep.PAY, 100.0)


# --- Review 67: a partial payment is a partial denial -----------------------------------------


def test_a_token_payment_on_a_claim_above_your_authority_needs_a_senior_adjuster():
    """Paying $1 of claim_003's 6,480 refuses 6,479: a junior adjuster who may not deny it
    outright may not refuse it this way either."""
    result = _triaged("claim_003")
    with pytest.raises(DecisionRejected, match="senior adjuster"):
        _decide(result, "adj-101", NextStep.PAY, 1.0)
    _decide(result, "adj-201", NextStep.PAY, 1.0)  # the senior adjuster may


def test_a_partial_payment_within_your_authority_stands():
    result = _triaged("claim_014")  # 640 claimed, the policy pays 540
    _decide(result, "adj-101", NextStep.PAY, 540.0)


def test_a_partial_payment_needs_a_reason():
    result = _triaged("claim_014")
    with pytest.raises(DecisionRejected, match="reason"):
        _decide(result, "adj-101", NextStep.PAY, 540.0, reason="ok")


def test_a_token_payment_on_an_untraced_claim_is_bounded_by_the_documents():
    """The total can't be traced, so the largest figure in the documents bounds the refusal,
    as it bounds a denial (review 67 batch 1, finding 1)."""
    result = _untraced()
    big = "Hospital invoice. Surgery and stay: USD 80,000.00. Total due $80,000.00."
    decision = signed_decision(
        result.claim_id,
        adjuster_id="adj-201",
        next_step=NextStep.PAY,
        payout_usd=1.0,
        reason=REASON,
        evidence_sha256=PACK,
    )
    with pytest.raises(DecisionRejected, match="authority"):
        validate_decision(decision, result, PACK, ADJUSTERS, claim_text=big)


def test_a_partial_payment_without_a_reason_is_named_as_one():
    result = _triaged("claim_014")
    with pytest.raises(DecisionRejected, match="partial denial"):
        _decide(result, "adj-101", NextStep.PAY, 540.0, reason="ok")


# --- Review 67 batch 2 ------------------------------------------------------------------------


def test_paying_duplicate_documents_needs_a_senior_adjuster():
    """claim_001's receipts filed again under a new ID: the duplicate is a code flag, so a junior
    adjuster can't pay the same receipts twice (review 67, R2)."""
    from hall_monitor.claims.models import RiskFlag
    from hall_monitor.claims.routing import route_duplicate_documents

    result = _triaged("claim_001", Route.AUTO)
    routing = route_duplicate_documents(result.routing)
    assert routing.route is Route.ADJUSTER and RiskFlag.DUPLICATE_RECEIPT in routing.code_flags
    result = result.model_copy(update={"routing": routing})
    with pytest.raises(DecisionRejected, match="senior adjuster"):
        _decide(result, "adj-101", NextStep.PAY, 1992.0)
    _decide(result, "adj-201", NextStep.PAY, 1992.0)


def _above_the_schedule() -> TriageResult:
    """claim_008: 3,640 claimed, the Essentials cancellation limit is 3,000; the AI pays it all."""
    result = _triaged("claim_008")
    coverage = result.coverage.model_copy(update={"covered_amount": 3_640.0})
    routing = RoutingDecision(
        route=Route.ADJUSTER, reasons=["schedule"], payable_ceiling_usd=3_000.0
    )
    return result.model_copy(update={"coverage": coverage, "routing": routing})


def test_a_payout_above_the_schedule_ceiling_needs_a_senior_adjuster():
    """Matching the AI isn't enough: the schedule of benefits caps the payout (review 67, R5)."""
    with pytest.raises(DecisionRejected, match="schedule of benefits"):
        _decide(_above_the_schedule(), "adj-101", NextStep.PAY, 3_640.0)


def test_a_payout_above_the_schedule_ceiling_needs_a_reason_from_the_senior_adjuster():
    result = _above_the_schedule()
    with pytest.raises(DecisionRejected, match="schedule of benefits"):
        _decide(result, "adj-201", NextStep.PAY, 3_640.0, reason="ok")
    _decide(result, "adj-201", NextStep.PAY, 3_640.0)  # with a reason, the senior may


def test_a_payout_within_the_schedule_ceiling_is_unaffected():
    result = _above_the_schedule()
    _decide(result, "adj-101", NextStep.PAY, 3_000.0)


@pytest.mark.parametrize(
    "text",
    [
        "Total due: $80k",
        "Total due: USD 80K",
        "Total due: $1.2m",
        "Total due: eighty thousand dollars",
        "Surgery and stay: eighty-two thousand five hundred US dollars",
    ],
    ids=["k", "USD-K", "m", "words", "words-hyphenated"],
)
def test_a_denial_is_bounded_by_figures_written_with_a_suffix_or_in_words(text):
    """The bound on denying an untraced claim missed "$80k" and "eighty thousand dollars"
    (backlog #14): a senior adjuster could deny an $80,000 claim above their authority."""
    decision = signed_decision(
        "claim_016",
        adjuster_id="adj-201",
        next_step=NextStep.DENY,
        payout_usd=0.0,
        reason=REASON,
        evidence_sha256=PACK,
    )
    with pytest.raises(DecisionRejected, match="authority"):
        validate_decision(decision, _untraced(total=20_000.0), PACK, ADJUSTERS, claim_text=text)


def test_figures_in_words_read_as_numbers():
    from hall_monitor.claims.amounts import stated_figures

    assert 80_000 in stated_figures("eighty thousand dollars")
    assert 1_250 in stated_figures("twelve hundred and fifty dollars")
    assert 2_500_000 in stated_figures("$2.5 million")
    assert stated_figures("one of the bags; two thousand miles away") == []


def test_a_hyphenated_figure_in_words_bounds_a_denial():
    """Review 70: "a forty-thousand-dollar necklace" read as nothing, so the bound on denying an
    untraced claim was 0 and a senior adjuster could deny it above their authority."""
    from hall_monitor.claims.amounts import stated_figures

    assert 40_000 in stated_figures("a forty-thousand-dollar necklace")
    assert 10_000 in stated_figures("a ten-thousand-US-dollar watch")
    decision = signed_decision(
        "claim_016",
        adjuster_id="adj-201",
        next_step=NextStep.DENY,
        payout_usd=0.0,
        reason=REASON,
        evidence_sha256=PACK,
    )
    with pytest.raises(DecisionRejected, match="authority"):
        validate_decision(
            decision,
            _untraced(total=20_000.0),
            PACK,
            ADJUSTERS,
            claim_text="I lost a forty-thousand-dollar necklace.",
        )


@pytest.mark.parametrize(
    "text",
    ["Polo shirt $35.00 M\nJeans $60.00 L", "Sales tax $4.50 MN", "Gift card $12.99 K"],
    ids=["size", "state", "letter"],
)
def test_a_size_or_state_code_after_a_price_isnt_a_scale(text):
    """A letter after a price is a size or a code, not thousands or millions (review 69)."""
    from hall_monitor.claims.amounts import stated_figures

    assert max(stated_figures(text)) < 100


def test_more_scales_and_forms_are_read():
    from hall_monitor.claims.amounts import stated_figures

    assert 1_200_000_000 in stated_figures("$1.2 billion")
    assert 1_000_000_000 in stated_figures("$1bn")
    assert 1_500_000 in stated_figures("$1,500k")
    assert 80_000 in stated_figures("an eighty thousand dollar necklace")
    assert 2_000_000_000 in stated_figures("two billion dollars")
