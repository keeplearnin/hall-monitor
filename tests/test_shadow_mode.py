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
from tests.fakes import TEST_REGISTRY_DIR, fake_client, outputs_from_truth, signed_decision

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
    _submit(db, "claim_010")  # also auto under the rule
    _decide(
        db,
        "claim_010",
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
    assert case["rule_route"] == "auto" and case["rollout_mode"] == "shadow"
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
