"""The approval covers how the claim and earlier answers are rendered into a claims agent's
request (render_claim, render_feedback and the helpers they use), not only the system prompt:
roadmap week 1, the last of the architect review's item 4. Offline."""

from __future__ import annotations

import pytest

from hall_monitor.agents.base import rendering_sha256
from hall_monitor.approvals import AGENT_MODULES, current_approvals
from hall_monitor.claims.agents import coverage_check, critic, intake, risk_fraud
from hall_monitor.claims.agents.rendering import render_claim
from hall_monitor.governance.approval_signing import read_yaml
from hall_monitor.registry import DEFAULT_REGISTRY_DIR, Registry, UnapprovedManifestError
from tests.fakes import TEST_REGISTRY_DIR

# The agents whose request carries the claim, and so render_claim (and, when revised,
# render_feedback).
CLAIM_READERS = {
    "intake": intake,
    "coverage_check": coverage_check,
    "risk_fraud": risk_fraud,
    "critic": critic,
}


def test_the_hash_follows_the_renderers_source():
    def render(text: str) -> str:
        return f"<x>{text}</x>"

    first = rendering_sha256(render)

    def render(text: str) -> str:  # noqa: F811 - the same name, one character changed
        return f"<y>{text}</y>"

    assert rendering_sha256(render) != first
    assert rendering_sha256(render_claim) == rendering_sha256(render_claim)


@pytest.mark.parametrize("agent_id", sorted(CLAIM_READERS))
def test_each_claim_readers_approval_pins_its_request_rendering(agent_id):
    module = CLAIM_READERS[agent_id]
    assert render_claim in module.RENDERERS
    approved = read_yaml(DEFAULT_REGISTRY_DIR / "approvals.yaml")["agents"][agent_id]
    assert approved["rendering_sha256"] == module.request_rendering_sha256()
    assert current_approvals()[agent_id]["rendering_sha256"] == approved["rendering_sha256"]


def test_render_feedback_is_pinned_for_every_agent_a_revision_reaches():
    from hall_monitor.agents.base import render_feedback

    for agent_id in ("intake", "coverage_check", "risk_fraud"):
        assert render_feedback in CLAIM_READERS[agent_id].RENDERERS, agent_id


def test_agents_that_render_no_claim_pin_no_rendering_yet():
    """Recorded as a gap (HM-01): the recommendation agent and the supervisors render agent
    outputs and code-built views (render_json), the complaint triage agent its complaint."""
    approvals = current_approvals()
    for agent_id in set(AGENT_MODULES) - set(CLAIM_READERS):
        assert "rendering_sha256" not in approvals[agent_id], agent_id


@pytest.mark.parametrize("agent_id", ["intake", "coverage_check"])
def test_a_changed_renderer_refuses_the_agent_before_the_model(agent_id, monkeypatch):
    from hall_monitor.claims.data import iter_claims, load_ground_truth, load_policy_wording
    from hall_monitor.claims.models import IntakeExtraction
    from tests.fakes import fake_client, outputs_from_truth

    claim = next(c for c in iter_claims() if c.claim_id == "claim_001")
    outputs = outputs_from_truth(load_ground_truth("claim_001"))
    registry = Registry.from_dir(TEST_REGISTRY_DIR)
    client = fake_client(outputs)
    module = CLAIM_READERS[agent_id]

    def call():
        if agent_id == "intake":
            return intake.run_intake(claim, registry, client)
        return coverage_check.run_coverage_check(
            claim, outputs[IntakeExtraction], load_policy_wording(), registry, client
        )

    call()  # the approved rendering runs
    calls = len(client.messages.calls)

    def render_claim(claim) -> str:  # the attachments left out
        return f"<claim_submission>{claim.narrative}</claim_submission>"

    renderers = tuple(render_claim if f.__name__ == "render_claim" else f for f in module.RENDERERS)
    monkeypatch.setattr(module, "RENDERERS", renderers)
    monkeypatch.setattr(module, "render_claim", render_claim)
    with pytest.raises(UnapprovedManifestError, match="rendering"):
        call()
    assert len(client.messages.calls) == calls  # refused before the model was called


def test_an_approval_that_pins_no_rendering_refuses_an_agent_that_declares_one():
    registry = Registry.from_dir(TEST_REGISTRY_DIR)
    with pytest.raises(UnapprovedManifestError, match="rendering"):
        registry.check_rendering("recommendation", "0" * 64)
    registry.check_rendering("recommendation", None)  # declares none: nothing to check
