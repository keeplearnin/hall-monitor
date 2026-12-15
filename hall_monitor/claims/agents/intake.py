"""Intake agent: turn a claim submission into structured fields."""

from __future__ import annotations

import anthropic

from hall_monitor import tracing
from hall_monitor.agents.base import (
    AgentRun,
    default_client,
    escape,
    join_content,
    render_feedback,
    rendering_sha256,
    run_agent,
)
from hall_monitor.claims.agents.rendering import UNTRUSTED_CLAIM_NOTICE, render_claim
from hall_monitor.claims.models import ClaimSubmission, IntakeExtraction
from hall_monitor.registry import Registry

AGENT_ID = "intake"
PROMPT_VERSION = "intake-v4"
# The schema the model must fill: pinned by hash in the agent's approval (P1-6).
OUTPUT_FORMAT = IntakeExtraction
# The code that renders the claim and earlier answers into its request: pinned by hash in
# its approval (rendering_sha256), so an edit to it needs a new approval.
RENDERERS = (render_claim, join_content, render_feedback, escape)


def request_rendering_sha256() -> str:
    return rendering_sha256(*RENDERERS)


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


# Agent spans, not generations: the Anthropic SDK emits its own generation span with model and
# token usage nested under each agent span, so recording usage here would count it twice.
@tracing.observe(name=AGENT_ID, as_type="agent")
def run_intake(
    claim: ClaimSubmission,
    registry: Registry,
    client: anthropic.Anthropic | None = None,
    feedback: str | None = None,
) -> AgentRun[IntakeExtraction]:
    return run_agent(
        AGENT_ID,
        registry=registry,
        client=client or default_client(),
        system=SYSTEM_PROMPT,
        content=join_content(render_claim(claim), feedback),
        output_format=OUTPUT_FORMAT,
        prompt_version=PROMPT_VERSION,
        rendering_sha256=request_rendering_sha256(),
        claim_id=claim.claim_id,
    )
