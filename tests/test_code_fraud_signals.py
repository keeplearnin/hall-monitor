"""Fraud signals code finds itself (architect review point 2, HM-04, ADR 0045): a policy bought
just before the incident, a late claim and a receipt number written twice go to a person even
when the risk agent misses them."""

from datetime import timedelta

import pytest

from hall_monitor.claims.data import (
    iter_claims,
    load_ground_truth,
    load_policy_records,
    load_policy_wording,
)
from hall_monitor.claims.fraud_signals import code_fraud_flags, repeated_receipts
from hall_monitor.claims.gateway import claims_gateway
from hall_monitor.claims.models import RiskAssessment, RiskFlag, RiskLevel, Route
from hall_monitor.claims.pipeline import triage
from hall_monitor.claims.tool_server import build_server
from hall_monitor.registry import Registry
from tests.fakes import TEST_REGISTRY_DIR, fake_client, outputs_from_truth

REGISTRY = Registry.from_dir(TEST_REGISTRY_DIR)
WORDING = load_policy_wording()
POLICIES = load_policy_records()
CLAIMS = {c.claim_id: c for c in iter_claims()}
AUTO = sorted(c for c in CLAIMS if load_ground_truth(c).route is Route.AUTO)


def _run(claim, outputs, policies=None):
    gateway = claims_gateway(REGISTRY, build_server(policies=policies) if policies else None)
    client = fake_client(outputs)
    return triage(
        claim,
        registry=REGISTRY,
        gateway=GATEWAY if policies is None else gateway,
        wording=WORDING,
        client=client,
    )


GATEWAY = claims_gateway(REGISTRY)


def _risk_agent_sees_nothing(claim_id):
    outputs = outputs_from_truth(load_ground_truth(claim_id))
    outputs[RiskAssessment] = RiskAssessment(level=RiskLevel.LOW, flags=[], reasoning="Fine.")
    return outputs


@pytest.mark.parametrize("claim_id", AUTO)
def test_a_policy_bought_days_before_the_incident_goes_to_a_person(claim_id):
    truth = load_ground_truth(claim_id)
    policy = POLICIES[truth.extraction.policy_number]
    late = policy.model_copy(
        update={"purchase_date": truth.extraction.incident_date - timedelta(days=5)}
    )
    result = _run(
        CLAIMS[claim_id],
        _risk_agent_sees_nothing(claim_id),
        POLICIES | {policy.policy_number: late},
    )
    assert result.routing.route is Route.ADJUSTER
    assert any(
        "fraud signals code found" in r and "policy_purchased_shortly_before_incident" in r
        for r in result.routing.reasons
    ), result.routing.reasons
    # Kept as a field, not only reason text, so the senior-adjuster rule reads it (review 65).
    assert RiskFlag.POLICY_PURCHASED_SHORTLY_BEFORE_INCIDENT in result.routing.code_flags


@pytest.mark.parametrize("claim_id", AUTO)
def test_a_claim_sent_more_than_90_days_after_the_incident_goes_to_a_person(claim_id):
    claim = CLAIMS[claim_id]
    incident = load_ground_truth(claim_id).extraction.incident_date
    late = claim.model_copy(
        update={
            "submitted_at": claim.submitted_at.replace(
                year=incident.year, month=incident.month, day=incident.day
            )
            + timedelta(days=91)
        }
    )
    result = _run(late, _risk_agent_sees_nothing(claim_id))
    assert result.routing.route is Route.ADJUSTER
    assert any("late_submission" in r for r in result.routing.reasons), result.routing.reasons


def test_the_same_receipt_filed_twice_goes_to_a_person():
    claim = CLAIMS["claim_036"]
    receipt = next(a for a in claim.attachments if a.kind == "receipt")
    numbered = receipt.model_copy(update={"text": receipt.text + "\nReceipt no. 88-1204"})
    twice = claim.model_copy(
        update={
            "attachments": [numbered if a is receipt else a for a in claim.attachments]
            + [numbered.model_copy(update={"filename": "copy_" + receipt.filename})]
        }
    )
    result = _run(twice, _risk_agent_sees_nothing("claim_036"))
    assert result.routing.route is Route.ADJUSTER
    assert any("duplicate_receipt" in r for r in result.routing.reasons), result.routing.reasons


def test_claim_006s_repeated_receipt_is_found_by_code():
    from hall_monitor.claims.amounts import documents_text

    assert repeated_receipts(documents_text(CLAIMS["claim_006"]))[0] == "44712290"


@pytest.mark.parametrize("claim_id", sorted(CLAIMS))
def test_code_never_flags_what_the_answer_key_doesnt(claim_id):
    from hall_monitor.claims.amounts import documents_text

    truth = load_ground_truth(claim_id)
    claim = CLAIMS[claim_id]
    found = code_fraud_flags(
        truth.extraction,
        POLICIES[truth.extraction.policy_number],
        claim.submitted_at.date(),
        documents_text(claim),
    )
    assert set(found) <= set(truth.risk.flags), found


def test_without_a_submission_date_the_claim_goes_to_a_person():
    from hall_monitor.claims.amounts import documents_text, source_text
    from hall_monitor.claims.models import CoverageAssessment, Recommendation
    from hall_monitor.claims.routing import route_claim

    truth = load_ground_truth(AUTO[0])
    claim = CLAIMS[AUTO[0]]
    routing = route_claim(
        truth.extraction,
        CoverageAssessment(**truth.coverage.model_dump()),
        RiskAssessment(**truth.risk.model_dump(), reasoning=""),
        Recommendation(next_step=truth.next_step, reasons=[]),
        policy=POLICIES[truth.extraction.policy_number],
        claim_text=source_text(claim),
        documents_text=documents_text(claim),
    )
    assert routing.route is Route.ADJUSTER
    assert routing.reasons == ["no submission date to check for a late claim"]


def test_known_limit_a_history_only_signal_still_rests_on_the_risk_agent():
    """claim_035's camera receipt was claimed and paid in 2025; only the claims history shows
    it. Code doesn't read the history, so a risk agent that misses it leaves only the payout
    (a partial payment here) between the claim and automatic payment."""
    from hall_monitor.claims.amounts import documents_text

    truth = load_ground_truth("claim_035")
    claim = CLAIMS["claim_035"]
    found = code_fraud_flags(
        truth.extraction,
        POLICIES[truth.extraction.policy_number],
        claim.submitted_at.date(),
        documents_text(claim),
    )
    assert found == [] and truth.risk.flags


# --- Review 65 ---------------------------------------------------------------------------------


def test_an_identical_unnumbered_invoice_filed_twice_goes_to_a_person():
    """claim_011's hotel invoice, which carries no receipt number, attached twice and claimed
    twice: the same document block appears twice in the documents."""
    claim = CLAIMS["claim_011"]
    invoice = next(a for a in claim.attachments if "1,240" in a.text or "1240" in a.text)
    twice = claim.model_copy(
        update={
            "attachments": [
                *claim.attachments,
                invoice.model_copy(update={"filename": "copy_" + invoice.filename}),
            ]
        }
    )
    from hall_monitor.claims.amounts import documents_text

    assert repeated_receipts(documents_text(twice))


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Invoice: INV-2291\nInvoice: INV-2291", ["INV2291"]),
        ("Receipt ref 88123\nReceipt ref 88123", ["88123"]),
        ("Rcpt # 5521\nRcpt # 5521", ["5521"]),
        ("Receipt no. 4471-2290\nReceipt no. 44712290", ["44712290"]),
        ("Invoice number: see attached\nInvoice number: see attached", []),
        ("Receipt notarised\nReceipt notarised", []),
    ],
)
def test_receipt_numbers_are_read_in_common_forms(text, found):
    assert repeated_receipts(text) == found


def test_a_claim_sent_on_day_90_by_the_utc_clock_counts_as_late():
    """Judged on the UTC submission date, a claimant east of UTC could be on local day 91
    while UTC says 90; the signal flags from day 90 so a time zone can't hide a late claim."""
    truth = load_ground_truth(AUTO[0])
    policy = POLICIES[truth.extraction.policy_number]
    day_90 = truth.extraction.incident_date + timedelta(days=90)
    assert RiskFlag.LATE_SUBMISSION in code_fraud_flags(truth.extraction, policy, day_90, "")
    day_89 = truth.extraction.incident_date + timedelta(days=89)
    assert RiskFlag.LATE_SUBMISSION not in code_fraud_flags(truth.extraction, policy, day_89, "")


@pytest.mark.parametrize("offset_hours", [-8, 0, 9])
def test_a_submission_time_in_any_offset_counts_by_the_utc_date(offset_hours):
    """The same moment, UTC day 90 after the incident, written in any offset (review 67)."""
    from datetime import UTC, datetime, timezone

    claim_id = AUTO[0]
    claim = CLAIMS[claim_id]
    incident = load_ground_truth(claim_id).extraction.incident_date
    moment = datetime(incident.year, incident.month, incident.day, 4, tzinfo=UTC) + timedelta(
        days=90
    )
    written = moment.astimezone(timezone(timedelta(hours=offset_hours)))
    result = _run(
        claim.model_copy(update={"submitted_at": written}), _risk_agent_sees_nothing(claim_id)
    )
    assert RiskFlag.LATE_SUBMISSION in result.routing.code_flags, written


# --- Review 67 batch 2: code's checks read the claim as sent -----------------------------------


@pytest.mark.parametrize("agentic", [True, False], ids=["agentic", "fixed"])
def test_a_receipt_number_shaped_like_a_phone_number_written_twice_is_caught(agentic):
    """Redaction turns "555-010-0199" into a placeholder before the agents read the claim; code
    isn't a model, so its checks read the claim as sent and still see the number twice (review
    67, R6). The reasons carry flag names only, never the number."""
    claim = CLAIMS["claim_001"]
    first, second, third = claim.attachments
    numbered = [
        first,
        second.model_copy(update={"text": second.text + "\nReceipt no. 555-010-0199"}),
        third.model_copy(update={"text": third.text + "\nInvoice no. 555-010-0199"}),
    ]
    result = triage(
        claim.model_copy(update={"attachments": numbered}),
        registry=REGISTRY,
        gateway=GATEWAY,
        wording=WORDING,
        client=fake_client(_risk_agent_sees_nothing("claim_001")),
        agentic=agentic,
    )
    assert RiskFlag.DUPLICATE_RECEIPT in result.routing.code_flags
    assert result.routing.route is Route.ADJUSTER
    assert "555" not in " ".join(result.routing.reasons)


@pytest.mark.parametrize("agentic", [True, False], ids=["agentic", "fixed"])
@pytest.mark.parametrize(
    "line",
    [
        "Charged to account number 123456789 USD",
        "Paid with card ending 4242 USD",
        "Call us on 555-010-0199 USD hotline",
    ],
    ids=["account", "card", "phone"],
)
def test_an_identifier_redaction_removes_never_reaches_a_routing_reason(agentic, line):
    """Only the receipt-number signal reads the claim as sent; the amount checks, whose reasons
    list figures, read the redacted claim, so an identifier written like an amount can't reach
    the reasons, the audit log or a blind pack (review 69, finding 1)."""
    claim = CLAIMS["claim_001"]
    first, second, third = claim.attachments
    marked = [first, second.model_copy(update={"text": second.text + "\n" + line}), third]
    result = triage(
        claim.model_copy(update={"attachments": marked}),
        registry=REGISTRY,
        gateway=GATEWAY,
        wording=WORDING,
        client=fake_client(_risk_agent_sees_nothing("claim_001")),
        agentic=agentic,
    )
    shown = " ".join(result.routing.reasons + result.routing.code_findings).replace(",", "")
    for digits in ("123456789", "4242", "5550100199", "0100199"):
        assert digits not in shown, shown
