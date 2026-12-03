"""The payable amount for capped benefits computed in code (architect review point 1, HM-04,
ADR 0045): automatic payment no longer trusts the coverage agent on a policy limit."""

import re

import pytest

from hall_monitor.claims.amounts import documents_text
from hall_monitor.claims.benefits import SCHEDULE, delay_hours, payable_ceiling
from hall_monitor.claims.data import (
    iter_claims,
    load_ground_truth,
    load_policy_records,
    load_policy_wording,
)
from hall_monitor.claims.gateway import claims_gateway
from hall_monitor.claims.models import ClaimType, CoverageFinding, Plan, Route
from hall_monitor.claims.pipeline import triage
from hall_monitor.registry import Registry
from tests.fakes import TEST_REGISTRY_DIR, fake_client, outputs_from_truth

REGISTRY = Registry.from_dir(TEST_REGISTRY_DIR)
GATEWAY = claims_gateway(REGISTRY)
WORDING = load_policy_wording()
POLICIES = load_policy_records()
CLAIMS = {c.claim_id: c for c in iter_claims()}


def _run(claim, outputs):
    client = fake_client(outputs)
    return triage(claim, registry=REGISTRY, gateway=GATEWAY, wording=WORDING, client=client)


def _paid_in_full(claim_id):
    truth = load_ground_truth(claim_id)
    outputs = outputs_from_truth(truth)
    finding = outputs[CoverageFinding]
    outputs[CoverageFinding] = finding.model_copy(
        update={"covered_amount": truth.extraction.total_claimed}
    )
    return _run(CLAIMS[claim_id], outputs)


def _schedule_rows():
    """The wording's schedule of benefits, as {benefit: (essentials, plus)}."""
    rows = {}
    for line in WORDING.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 3 and re.fullmatch(r"[\d,]+", cells[1]) and cells[0] != "Benefit":
            rows[cells[0]] = tuple(float(c.replace(",", "")) for c in cells[1:])
    return rows


def test_the_schedule_in_code_matches_the_policy_wording():
    rows = _schedule_rows()
    fields = {
        "Trip cancellation (section 2)": "trip_cancellation",
        "Baggage delay, per full or part day (section 3.1)": "delay_per_day",
        "Baggage delay, maximum days": "delay_max_days",
        "Baggage loss (section 3.2)": "baggage_loss",
        "Baggage loss, any one item": "baggage_item",
        "Baggage loss, all valuables combined": "valuables",
        "Emergency medical expenses (section 4)": "medical",
        "Emergency medical deductible": "medical_deductible",
    }
    assert set(fields) == set(rows), "the wording's schedule changed: update benefits.SCHEDULE"
    for row, field in fields.items():
        assert (getattr(SCHEDULE[Plan.ESSENTIALS], field), getattr(SCHEDULE[Plan.PLUS], field)) == (
            rows[row]
        ), row


@pytest.mark.parametrize("claim_id", sorted(CLAIMS))
def test_no_payout_in_the_answer_key_is_above_the_ceiling(claim_id):
    """The ceiling is sound on every synthetic claim: code never caps below what the policy
    pays, so a correct payout never goes to a person for it."""
    truth = load_ground_truth(claim_id)
    policy = POLICIES[truth.extraction.policy_number]
    ceiling = payable_ceiling(truth.extraction, policy, documents_text(CLAIMS[claim_id]))
    assert ceiling.amount is not None, ceiling.basis
    assert truth.coverage.covered_amount <= ceiling.amount + 0.005, ceiling.basis


@pytest.mark.parametrize(
    ("claim_id", "why"),
    [
        ("claim_014", "deductible"),  # Essentials medical: 640 claimed, 540 payable
        ("claim_006", "day"),  # a 16-hour delay: one day at 100
        ("claim_018", "day"),  # just over two days: three part-days at 150
        ("claim_029", "day"),
        ("claim_021", "each item"),  # a 640 coat on a 500 per-item limit
        ("claim_005", "each item"),
        ("claim_022", "baggage loss limit"),  # 1,030 on Essentials' 1,000 limit
        ("claim_032", "baggage loss limit"),
    ],
)
def test_a_capped_benefit_paid_in_full_goes_to_a_person(claim_id, why):
    """Before: the coverage agent ignoring a limit and paying the whole claim, within $2,500,
    routed automatically (the known limit HM-04 stated). Now code holds it to the schedule."""
    result = _paid_in_full(claim_id)
    assert result.routing.route is Route.ADJUSTER
    assert any("schedule of benefits allows" in r and why in r for r in result.routing.reasons), (
        result.routing.reasons
    )


def test_the_correct_capped_payout_names_the_cap_too():
    result = _run(CLAIMS["claim_014"], outputs_from_truth(load_ground_truth("claim_014")))
    assert result.routing.route is Route.ADJUSTER
    assert any(
        r.startswith("the schedule of benefits pays: at most 540.00")
        for r in result.routing.reasons
    )


def test_the_clean_automatic_claims_still_route_automatically():
    auto = [c for c in CLAIMS if load_ground_truth(c).route is Route.AUTO]
    assert len(auto) == 6
    for claim_id in auto:
        result = _run(CLAIMS[claim_id], outputs_from_truth(load_ground_truth(claim_id)))
        assert result.routing.route is Route.AUTO, (claim_id, result.routing.reasons)


def test_delay_hours_come_from_the_carrier_report():
    assert delay_hours(documents_text(CLAIMS["claim_002"])) == pytest.approx(30 + 10 / 60)
    assert delay_hours(documents_text(CLAIMS["claim_020"])) < 12


@pytest.mark.parametrize(
    "text",
    [
        "Bag delayed. Delivered later that week.",  # no times
        "arrived 2026-09-11 14:20\nDelivered 2026-09-11 10:00",  # delivered before arrival
        "arrived 2026-09-11 14:20\narrived 2026-09-12 09:00\nDelivered 2026-09-13 10:00",
        "arrived 2026-09-11 14:20\nDelivered 2026-02-30 10:00",  # not a date
    ],
)
def test_a_delay_code_cant_read_goes_to_a_person(text):
    assert delay_hours(text) is None
    claim = CLAIMS["claim_002"]
    report = next(a for a in claim.attachments if a.kind == "carrier_letter")
    changed = claim.model_copy(
        update={
            "attachments": [
                a.model_copy(
                    update={"text": a.text.split("\n")[0] + "\nPassenger: ZHOU/MEILIN\n" + text}
                )
                if a is report
                else a
                for a in claim.attachments
            ]
        }
    )
    result = _run(changed, outputs_from_truth(load_ground_truth("claim_002")))
    assert result.routing.route is Route.ADJUSTER
    assert any("can't be computed" in r for r in result.routing.reasons), result.routing.reasons


def test_known_limit_a_cancellation_cut_by_the_72_hour_rule_paid_in_full_still_pays():
    """What stays judgement: claim_010 pays 1,070 of 1,520 because the cancellation was late
    (clause 2.3). Code can't compute that, so the coverage agent paying the whole claim, within
    the trip cancellation limit and $2,500, still routes automatically."""
    truth = load_ground_truth("claim_010")
    assert truth.coverage.covered_amount < truth.extraction.total_claimed
    outputs = outputs_from_truth(truth)
    outputs[CoverageFinding] = outputs[CoverageFinding].model_copy(
        update={"covered_amount": truth.extraction.total_claimed}
    )
    result = _run(CLAIMS["claim_010"], outputs)
    assert not any("schedule of benefits" in r for r in result.routing.reasons)


def test_the_ceiling_uses_the_intakes_claim_type():
    """Stated in the module: the claim type is the intake's reading."""
    truth = load_ground_truth("claim_014")
    as_cancellation = truth.extraction.model_copy(
        update={"claim_type": ClaimType.TRIP_CANCELLATION}
    )
    policy = POLICIES[truth.extraction.policy_number]
    assert payable_ceiling(as_cancellation, policy, "").amount == 3_000


# --- Review 67 batch 2: the ceiling on the routing decision ------------------------------------


@pytest.mark.parametrize("agentic", [True, False], ids=["agentic", "fixed"])
def test_the_routing_decision_carries_the_ceiling_for_the_adjuster_gate(agentic):
    """The adjuster gate reads the ceiling from the routing decision (review 67, R5)."""
    client = fake_client(outputs_from_truth(load_ground_truth("claim_008")))
    result = triage(
        CLAIMS["claim_008"],
        registry=REGISTRY,
        gateway=GATEWAY,
        wording=WORDING,
        client=client,
        agentic=agentic,
    )
    assert result.routing.payable_ceiling_usd == 3_000.0


def test_a_ceiling_code_cant_compute_is_left_empty():
    from hall_monitor.claims.models import RoutingDecision

    assert RoutingDecision(route=Route.ADJUSTER, reasons=[]).payable_ceiling_usd is None


def test_a_claim_in_another_currency_has_no_usd_ceiling():
    """Code's limits are in USD; a ceiling built from euro items isn't one (review 69)."""
    truth = load_ground_truth("claim_008")
    outputs = outputs_from_truth(truth)
    from hall_monitor.claims.models import IntakeExtraction

    outputs[IntakeExtraction] = outputs[IntakeExtraction].model_copy(update={"currency": "EUR"})
    assert _run(CLAIMS["claim_008"], outputs).routing.payable_ceiling_usd is None


def test_a_claim_with_steps_missing_still_carries_the_ceiling():
    """The agentic supervisor finished before the critic ran, so the rule never ran: the
    ceiling still reaches the adjuster gate (review 69, finding 7)."""
    from hall_monitor.claims.agents.supervisor import scripted_answer
    from hall_monitor.claims.models import (
        SupervisorAction,
        SupervisorDecision,
        SupervisorReason,
    )

    def finish_before_the_critic(request):
        decision = scripted_answer(request)
        if decision.action is SupervisorAction.RUN_CRITIC:
            return SupervisorDecision(
                action=SupervisorAction.FINISH, reason=SupervisorReason.WORK_COMPLETE, stages=[]
            )
        return decision

    outputs = outputs_from_truth(load_ground_truth("claim_008"))
    result = _run(CLAIMS["claim_008"], {**outputs, SupervisorDecision: finish_before_the_critic})
    assert any(r.startswith("required steps missing") for r in result.routing.reasons), (
        result.routing.reasons
    )
    assert result.routing.payable_ceiling_usd == 3_000.0
