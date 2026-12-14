"""Staged rollout for claims (shadow, assist, auto): the setting, the workflow, the agreement.

Shadow mode sends every claim to an adjuster, who decides without the AI's recommendation,
payout or coverage reasoning; the log keeps where the routing rule would have sent it, and the
agreement report compares the two. Offline: the Claude client is faked.
"""

from __future__ import annotations

import shutil

import pytest
import yaml

from hall_monitor.claims import rollout
from hall_monitor.claims.data import iter_claims, load_ground_truth, load_policy_wording
from hall_monitor.claims.gateway import claims_gateway
from hall_monitor.claims.models import NextStep
from hall_monitor.claims.rollout import RolloutMode, approved_mode
from hall_monitor.claims.workflow import open_workflow
from hall_monitor.registry import APPROVALS_FILENAME, Registry
from tests.fakes import (
    TEST_REGISTRY_DIR,
    fake_client,
    outputs_from_truth,
    sign_approvals,
    signed_decision,
)

REGISTRY = Registry.from_dir(TEST_REGISTRY_DIR)
GATEWAY = claims_gateway(REGISTRY)
WORDING = load_policy_wording()
CLAIMS = {c.claim_id: c for c in iter_claims()}
AI_JUDGEMENT = {"coverage", "recommendation", "critic_changes"}
REASON = "Checked the receipts and the policy wording against the claim."


def _open(db, claim_id=None, mode=RolloutMode.SHADOW):
    client = fake_client(outputs_from_truth(load_ground_truth(claim_id))) if claim_id else None
    return open_workflow(
        db,
        audit_db=db.with_name("audit.sqlite"),
        registry=REGISTRY,
        gateway=GATEWAY,
        wording=WORDING,
        client=client,
        rollout_mode=mode,
    )


def _submit(db, claim_id, mode=RolloutMode.SHADOW):
    with _open(db, claim_id, mode) as workflow:
        return workflow.submit(CLAIMS[claim_id])


def _decide(db, claim_id, **fields):
    with _open(db) as workflow:
        status = workflow.status(claim_id)
        fields.setdefault("evidence_sha256", status["evidence_sha256"])
        return workflow.decide(claim_id, signed_decision(claim_id, **fields))


def _pack_entry(db, claim_id):
    with _open(db) as workflow:
        return next(
            e["payload"] for e in workflow.audit.entries(claim_id) if e["event"] == "evidence_pack"
        )


@pytest.fixture
def db(tmp_path):
    return tmp_path / "checkpoints.sqlite"


# --- The setting ----------------------------------------------------------------------------


def test_the_shipped_setting_is_approved():
    assert approved_mode() is rollout.load_rollout().claims


def _registry_copy(tmp_path):
    path = tmp_path / "registry"
    shutil.copytree(TEST_REGISTRY_DIR, path)
    return path


@pytest.mark.parametrize(
    "change",
    ["edit", "delete", "garbage", "unknown_mode"],
)
def test_a_setting_that_isn_t_the_approved_one_falls_back_to_shadow(tmp_path, change):
    """The most cautious mode: every claim to a person, blind to the AI's answer."""
    registry_dir = _registry_copy(tmp_path)
    path = registry_dir / rollout.ROLLOUT_FILENAME
    other = "shadow" if rollout.load_rollout().claims is not RolloutMode.SHADOW else "auto"
    if change == "edit":
        path.write_text(f"claims: {other}\n")
    elif change == "delete":
        path.unlink()
    elif change == "garbage":
        path.write_text(": : :\n")
    else:
        path.write_text("claims: yolo\n")
    if change == "edit" and other == "shadow":
        # An unapproved switch to shadow still lands on shadow; check the approval is missing.
        approvals = yaml.safe_load((registry_dir / APPROVALS_FILENAME).read_text())
        assert approvals["rollout"]["digest"] != rollout.load_rollout(path).digest()
    assert approved_mode(registry_dir) is RolloutMode.SHADOW


def test_an_approved_setting_is_read_from_the_file(tmp_path):
    registry_dir = _registry_copy(tmp_path)
    path = registry_dir / rollout.ROLLOUT_FILENAME
    path.write_text("claims: assist\n")
    approvals = yaml.safe_load((registry_dir / APPROVALS_FILENAME).read_text())
    approvals["rollout"] = {"digest": rollout.load_rollout(path).digest()}
    (registry_dir / APPROVALS_FILENAME).write_text(yaml.safe_dump(approvals))
    assert approved_mode(registry_dir) is RolloutMode.SHADOW  # recorded, not yet signed
    sign_approvals(registry_dir)
    assert approved_mode(registry_dir) is RolloutMode.ASSIST


# --- Shadow ---------------------------------------------------------------------------------


def test_in_shadow_a_claim_the_rule_would_pay_goes_to_an_adjuster_blind(db):
    """claim_001 is small and clean: auto under the rule, an adjuster's in shadow."""
    status = _submit(db, "claim_001")
    assert status["state"] == "waiting_for_adjuster"
    assert not AI_JUDGEMENT & set(status["evidence"]) and status["evidence"]["blind"] is True
    assert status["evidence"]["extraction"] and "risk" in status["evidence"]
    logged = _pack_entry(db, "claim_001")
    assert logged["rollout_mode"] == "shadow" and logged["would_route"] == "auto"


def test_a_blind_decision_needs_a_reason_even_when_it_agrees(db):
    """The adjuster can't see whether they are overriding the AI, so every decision gives one."""
    _submit(db, "claim_001")
    truth = load_ground_truth("claim_001")
    agree = {
        "adjuster_id": "adj-201",
        "next_step": NextStep.PAY,
        "payout_usd": truth.coverage.covered_amount,
    }
    rejected = _decide(db, "claim_001", **agree)
    assert rejected["state"] == "waiting_for_adjuster"
    assert "reason" in rejected["previous_decision_rejected"]
    decided = _decide(db, "claim_001", **agree, reason=REASON)
    assert decided["state"] == "decided" and decided["final"]["overrode_ai"] is False


def test_the_mode_is_fixed_when_the_claim_is_triaged(db):
    """A claim triaged in shadow stays blind and with a person after the mode changes."""
    _submit(db, "claim_001", RolloutMode.SHADOW)
    with _open(db, mode=RolloutMode.AUTO) as workflow:
        status = workflow.status("claim_001")
    assert status["state"] == "waiting_for_adjuster" and status["evidence"]["blind"] is True


# --- Assist and auto ------------------------------------------------------------------------


def test_in_assist_every_claim_goes_to_an_adjuster_with_the_ai_s_answer(db):
    status = _submit(db, "claim_001", RolloutMode.ASSIST)
    assert status["state"] == "waiting_for_adjuster"
    assert AI_JUDGEMENT - {"critic_changes"} <= set(status["evidence"])
    assert "blind" not in status["evidence"]
    assert _pack_entry(db, "claim_001")["would_route"] == "auto"


def test_in_auto_the_rule_decides_as_before(db):
    assert _submit(db, "claim_001", RolloutMode.AUTO)["state"] == "decided"
    assert _pack_entry(db, "claim_001")["rollout_mode"] == "auto"


# --- The agreement report -------------------------------------------------------------------


def test_the_agreement_report_counts_disagreement_on_claims_the_rule_would_pay(db):
    from hall_monitor.claims.shadow_report import agreement

    truth = load_ground_truth("claim_001")
    _submit(db, "claim_001")
    _decide(
        db,
        "claim_001",
        adjuster_id="adj-201",
        next_step=NextStep.PAY,
        payout_usd=truth.coverage.covered_amount,
        reason=REASON,
    )
    _submit(db, "claim_002")  # also auto under the rule
    _decide(
        db,
        "claim_002",
        adjuster_id="adj-201",
        next_step=NextStep.REQUEST_INFORMATION,
        payout_usd=0,
        reason="The receipt date doesn't match the trip; asking for the boarding pass.",
    )
    _submit(db, "claim_004")  # a person's anyway
    with _open(db) as workflow:
        report = agreement(workflow.audit)
    shadow = report["shadow"]
    assert shadow["decided"] == 2 and shadow["waiting"] == 1
    assert shadow["same_next_step"] == 1 and shadow["same_payout"] == 1
    assert shadow["would_auto"] == 2 and shadow["would_auto_changed"] == 1
    assert report["assist"]["decided"] == 0


def test_the_report_holds_no_claim_content(db):
    from hall_monitor.claims.shadow_report import agreement

    _submit(db, "claim_001")
    with _open(db) as workflow:
        text = str(agreement(workflow.audit))
    assert "claim_001" not in text and CLAIMS["claim_001"].narrative[:20] not in text


# --- The panel ------------------------------------------------------------------------------


def _panel_case(db, claim_id):
    from hall_monitor.panel import views

    src = views.Sources(audit_db=db.with_name("audit.sqlite"), registry_dir=TEST_REGISTRY_DIR)
    case = next(c for c in views.cases(src) if c["claim_id"] == claim_id)
    return src, case


def test_the_panel_queues_a_shadow_claim_the_rule_would_pay_and_hides_the_ai_s_answer(db):
    from hall_monitor.panel import views

    _submit(db, "claim_001")
    src, case = _panel_case(db, "claim_001")
    assert case["state"] == "waiting for a person" and case["route"] == "adjuster"
    # Where the rule would have sent it says what the AI concluded: hidden until decided.
    assert case["rule_route"] is None and case["rollout_mode"] == "shadow"
    assert case["recommended_next_step"] is None and case["covered_amount"] is None
    assert "claim_001" in {c["claim_id"] for c in views.review_queue(src)}
    trace = views.case_trace(src, "claim_001")
    shown = next(e["payload"] for e in trace["entries"] if e["event"] == "triage_result")
    assert "recommended_next_step" not in shown and "covered_amount" not in shown


def test_the_panel_shows_the_ai_s_answer_once_the_shadow_claim_is_decided(db):
    truth = load_ground_truth("claim_001")
    _submit(db, "claim_001")
    _decide(
        db,
        "claim_001",
        adjuster_id="adj-201",
        next_step=NextStep.PAY,
        payout_usd=truth.coverage.covered_amount,
        reason=REASON,
    )
    _, case = _panel_case(db, "claim_001")
    assert case["state"] == "decided" and case["recommended_next_step"] == "pay"


def test_in_assist_the_panel_queues_the_claim_with_the_ai_s_answer(db):
    _submit(db, "claim_001", RolloutMode.ASSIST)
    _, case = _panel_case(db, "claim_001")
    assert case["state"] == "waiting for a person" and case["recommended_next_step"] == "pay"


def test_the_review_cli_refuses_to_accept_an_answer_the_adjuster_wasn_t_shown(
    db, monkeypatch, capsys
):
    """--accept takes the AI's answer from the pack; a blind pack has none to take."""
    from hall_monitor.claims import review

    status = _submit(db, "claim_001")
    monkeypatch.setattr(review, "open_workflow", lambda *a, **k: _open(db))
    args = ["--checkpoints", str(db), "decide", "claim_001", "--adjuster", "adj-201"]
    code = review.main([*args, "--evidence-sha256", status["evidence_sha256"], "--accept"])
    assert code == 1 and "shadow" in capsys.readouterr().err
    with _open(db) as workflow:
        assert workflow.status("claim_001")["state"] == "waiting_for_adjuster"


# --- Review 53 ------------------------------------------------------------------------------

LEAKS = ("recommended", "payout", "nothing covered", "covered_amount", "would_route")


@pytest.mark.parametrize("claim_id", ["claim_004", "claim_028", "claim_001"])
def test_a_blind_pack_and_panel_hold_no_ai_conclusion(db, claim_id):
    """The routing reasons spell out the AI's answer ("recommended deny", "payout 7,500.00
    above ..."), and an empty list or a rule route of auto says "the AI would pay"."""
    import json

    from hall_monitor.panel import views

    status = _submit(db, claim_id)
    assert "routing_reasons" not in status["evidence"] and not status.get("routing_reasons")
    src, case = _panel_case(db, claim_id)
    # Only what code's own checks found, never the agents' conclusions (review 67).
    assert case["routing_reasons"] == status["evidence"].get("code_findings", [])
    assert case["rule_route"] is None
    queued = next(c for c in views.review_queue(src) if c["claim_id"] == claim_id)
    trace = views.case_trace(src, claim_id)
    for shown in (case, queued):
        assert shown["recommended_next_step"] is None and shown["covered_amount"] is None
    seen = json.dumps([status["evidence"], queued["routing_reasons"], trace["entries"]]).lower()
    leaked = [word for word in LEAKS if word in seen]
    assert not leaked, leaked


def test_the_mode_is_read_from_the_registry_the_run_is_given(db, tmp_path):
    registry_dir = _registry_copy(tmp_path)
    path = registry_dir / rollout.ROLLOUT_FILENAME
    path.write_text("claims: shadow\n")
    approvals = yaml.safe_load((registry_dir / APPROVALS_FILENAME).read_text())
    approvals["rollout"] = {"digest": rollout.load_rollout(path).digest()}
    (registry_dir / APPROVALS_FILENAME).write_text(yaml.safe_dump(approvals))
    registry = Registry.from_dir(registry_dir)
    client = fake_client(outputs_from_truth(load_ground_truth("claim_001")))
    with open_workflow(
        db,
        audit_db=db.with_name("audit.sqlite"),
        registry=registry,
        gateway=claims_gateway(registry),
        wording=WORDING,
        client=client,
    ) as workflow:
        assert workflow.submit(CLAIMS["claim_001"])["state"] == "waiting_for_adjuster"


def test_an_edited_checkpoint_cant_take_a_shadow_claim_out_of_shadow(db):
    """The log records the mode, and the log is what counts: an edit to the checkpoint can't
    let a claim be paid automatically, or decided without a reason."""
    _submit(db, "claim_001")
    with _open(db) as workflow:
        config = workflow._config("claim_001")
        workflow.app.update_state(config, {"rollout_mode": "auto"}, as_node="triage")
        try:
            workflow.app.invoke(None, config)
        except Exception:
            pass
        assert workflow.status("claim_001")["state"] != "decided"
        assert not any(e["event"] == "final_decision" for e in workflow.audit.entries("claim_001"))
    truth = load_ground_truth("claim_001")
    rejected = _decide(
        db,
        "claim_001",
        adjuster_id="adj-201",
        next_step=NextStep.PAY,
        payout_usd=truth.coverage.covered_amount,
    )
    assert rejected["state"] != "decided"


def test_the_report_counts_a_shadow_claim_decided_by_anyone_but_an_adjuster(db):
    from hall_monitor.claims.approval import audit_payload, final_auto
    from hall_monitor.claims.models import TriageResult
    from hall_monitor.claims.shadow_report import agreement

    _submit(db, "claim_001")
    with _open(db) as workflow:
        values = workflow.app.get_state(workflow._config("claim_001")).values
        final = final_auto(TriageResult.model_validate(values["result"]), values["evidence_sha256"])
        payload = audit_payload(final, workflow.audit.keyed_hash(final.reason))
        workflow.audit.append("claim_001", "final_decision", "auto", payload)
        report = agreement(workflow.audit)
    assert report["shadow"]["decided_outside_mode"] == 1


def test_the_demo_builds_whatever_the_shipped_mode(tmp_path, monkeypatch):
    from hall_monitor.claims import workflow as workflow_module
    from hall_monitor.panel import demo

    monkeypatch.setattr(workflow_module, "approved_mode", lambda *a, **k: RolloutMode.SHADOW)
    demo.build(tmp_path / "demo")


def test_unkeyed_rows_dont_count_towards_shadow_agreement(tmp_path):
    """Pairs of pack and decision rows written into the log without the audit key mustn't
    build the evidence a deployment needs to move to auto (review 67)."""
    from hall_monitor.claims.shadow_report import agreement
    from hall_monitor.governance.audit import AuditLog
    from tests.test_workflow import _append_unkeyed

    db = tmp_path / "checkpoints.sqlite"
    log = AuditLog(tmp_path / "audit.sqlite")
    log.append("seed", "claim_submitted", "pipeline", {})
    log.close()
    for i in range(3):
        pack = {"rollout_mode": "shadow", "would_route": "auto", "evidence_sha256": "0" * 64}
        _append_unkeyed(db, f"claim_f{i}", "evidence_pack", pack)
        final = {
            "decided_by": "adjuster:adj-201",
            "next_step": "pay",
            "payout_usd": 10.0,
            "ai_next_step": "pay",
            "ai_payout_usd": 10.0,
        }
        _append_unkeyed(db, f"claim_f{i}", "final_decision", final)
    report = agreement(AuditLog(tmp_path / "audit.sqlite"))
    assert report["shadow"]["triaged"] == 0 and report["shadow"]["decided"] == 0, report


# --- Review 67 batch 2: the blind pack keeps what code found -----------------------------------


def test_a_blind_pack_keeps_the_facts_code_found(db):
    """Blind hides the AI's answer, not code's checks: an adjuster deciding a refiled claim in
    shadow must see that its receipts were filed before (review 67, R2)."""
    from hall_monitor.claims.routing import DUPLICATE_DOCUMENTS

    _submit(db, "claim_001")
    refiled = CLAIMS["claim_001"].model_copy(update={"claim_id": "claim_001b"})
    with _open(db, "claim_001") as workflow:
        status = workflow.submit(refiled)
    assert status["evidence"]["blind"] is True
    assert DUPLICATE_DOCUMENTS in status["evidence"]["code_findings"]
    assert "duplicate_receipt" in status["evidence"]["code_flags"]
    assert not AI_JUDGEMENT & set(status["evidence"])
    seen = str(status["evidence"]["code_findings"]).lower()
    assert not [word for word in LEAKS if word in seen]
    _, case = _panel_case(db, "claim_001b")
    assert DUPLICATE_DOCUMENTS in case["routing_reasons"] and case["rule_route"] is None


def test_a_full_pack_has_no_code_findings_key():
    """The full pack already shows every reason; packs built before this field hash the same."""
    from hall_monitor.claims.approval import build_evidence_pack
    from hall_monitor.claims.models import (
        CoverageAssessment,
        Recommendation,
        RiskAssessment,
        Route,
        RoutingDecision,
        TriageResult,
    )

    truth = load_ground_truth("claim_001")
    result = TriageResult(
        claim_id="claim_001",
        extraction=truth.extraction,
        coverage=CoverageAssessment(**truth.coverage.model_dump()),
        risk=RiskAssessment(**truth.risk.model_dump(), reasoning=""),
        recommendation=Recommendation(next_step=truth.next_step, reasons=[]),
        routing=RoutingDecision(route=Route.AUTO, reasons=[]),
        agent_calls=[],
    )
    pack = build_evidence_pack(result, CLAIMS["claim_001"])
    assert "code_findings" not in pack and "code_flags" not in pack


def test_code_findings_never_hold_an_ai_reason():
    """Every reason that restates an agent's answer stays out of code_findings, whatever the
    agents said (review 69, finding 4)."""
    from hall_monitor.claims.data import load_policy_records
    from hall_monitor.claims.models import (
        CoverageAssessment,
        CoverageDecision,
        NextStep,
        Recommendation,
        RiskAssessment,
        RiskLevel,
    )
    from hall_monitor.claims.routing import route_claim

    truth = load_ground_truth("claim_008")
    policy = load_policy_records()[truth.extraction.policy_number]
    for decision, amount, step in [
        (CoverageDecision.NOT_COVERED, 0.0, NextStep.DENY),
        (CoverageDecision.PARTIALLY_COVERED, 3_000.0, NextStep.PAY),
        (CoverageDecision.COVERED, 3_640.0, NextStep.INVESTIGATE),
        (CoverageDecision.COVERED, 9_999.0, NextStep.PAY),
    ]:
        routing = route_claim(
            truth.extraction,
            CoverageAssessment(
                decision=decision, applicable_clauses=["2.1"], covered_amount=amount, reasoning=""
            ),
            RiskAssessment(level=RiskLevel.HIGH, flags=["dates_inconsistent"], reasoning=""),
            Recommendation(next_step=step, reasons=[]),
            critic_unresolved=True,
            critic_changed=["covered_amount"],
            policy=policy,
            claim_text="",
            documents_text="",
        )
        assert routing.code_findings, "code finds the cap and the untraced amounts here"
        seen = " ".join(routing.code_findings).lower()
        for word in (*LEAKS, "partial denial", "fraud flags", "high risk", "critic", "deny"):
            assert word not in seen, (word, routing.code_findings)
