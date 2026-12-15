"""Intake agent: turn a claim submission into structured fields."""

from __future__ import annotations

import sys

import anthropic

from hall_monitor import tracing
from hall_monitor.agents.base import (
    AgentRun,
    Feedback,
    default_client,
    escape,
    join_content,
    render_feedback,
    render_json,
    rendering_sha256,
    run_agent,
)
from hall_monitor.claims.agents import rendering
from hall_monitor.claims.agents.rendering import UNTRUSTED_CLAIM_NOTICE, render_claim
from hall_monitor.claims.models import ClaimSubmission, IntakeExtraction
from hall_monitor.registry import Registry

AGENT_ID = "intake"
PROMPT_VERSION = "intake-v4"
# The schema the model must fill: pinned by hash in the agent's approval (P1-6).
OUTPUT_FORMAT = IntakeExtraction

SYSTEM_PROMPT = f"""\
You are the intake step in a travel insurance claims process. You read one claim submission \
and extract structured fields. You do not judge coverage, fraud or what should happen next.

{UNTRUSTED_CLAIM_NOTICE}

Rules:
- Use only what the submission states. If a field isn't stated, return null.
- claimed_items lists each amount the customer asks for, as they describe it. Include every \
amount they claim, even if two look the same. total_claimed is the total the customer claims.
- incident_date is the date the insured event happened (the illness, injury, delay or loss), \
not the date the claim was filed or the trip was cancelled.
- incident_location is the place the narrative names for that event: where the illness or \
injury happened, where a strike or disaster happened, or for baggage, the airport or city where \
the delay or loss was discovered on arrival. Use the place as the narrative names it. Take it \
from the narrative only, not from the attachments; return null if the narrative names no place.
- supporting_documents lists the attachment filenames exactly as given."""


def policy_number_feedback(extraction: IntakeExtraction) -> Feedback:
    """What intake is asked when no policy record matches the policy number it extracted."""
    return Feedback(
        extraction,
        (
            f"No policy record matches policy_number {extraction.policy_number!r}. Find the "
            "policy number in the claim and copy it exactly.",
        ),
    )


# Agent spans, not generations: the Anthropic SDK emits its own generation span with model and
# token usage nested under each agent span, so recording usage here would count it twice.
@tracing.observe(name=AGENT_ID, as_type="agent")
def run_intake(
    claim: ClaimSubmission,
    registry: Registry,
    client: anthropic.Anthropic | None = None,
    feedback: Feedback | None = None,
) -> AgentRun[IntakeExtraction]:
    return run_agent(
        AGENT_ID,
        registry=registry,
        client=client or default_client(),
        system=SYSTEM_PROMPT,
        content=join_content(render_claim(claim), Feedback.rendered(feedback)),
        output_format=OUTPUT_FORMAT,
        prompt_version=PROMPT_VERSION,
        rendering_sha256=REQUEST_RENDERING_SHA256,
        claim_id=claim.claim_id,
    )


# How its request is built: this module (run_*, the tags and order, the feedback it accepts) and
# the shared renderers, as imported. Its approval pins the hash (rendering_sha256), so an edit to
# any of them refuses the agent until it is approved again (review 88).
REQUEST_RENDERING_SHA256 = rendering_sha256(
    sys.modules[__name__],
    rendering,
    escape,
    render_json,
    join_content,
    render_feedback,
    Feedback,
)
