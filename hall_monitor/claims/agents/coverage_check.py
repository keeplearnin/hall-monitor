"""Coverage check agent: compare the claim with the policy wording and decide what it pays."""

from __future__ import annotations

import sys

import anthropic

from hall_monitor import tracing
from hall_monitor.agents.base import (
    AgentRun,
    Feedback,
    ToolAccess,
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
from hall_monitor.claims.data import load_policy_wording
from hall_monitor.claims.models import (
    ClaimSubmission,
    CoverageAssessment,
    CoverageFinding,
    IntakeExtraction,
)
from hall_monitor.registry import Registry

AGENT_ID = "coverage_check"
PROMPT_VERSION = "coverage-check-v7"
# The schema the model must fill: pinned by hash in the agent's approval (P1-6).
OUTPUT_FORMAT = CoverageFinding

SYSTEM_PROMPT = """\
You are the coverage check step in a travel insurance claims process. You compare one claim \
with the policy wording below and decide what the policy pays. Assume the claim documents are \
genuine: a separate step checks for fraud, and an adjuster makes the final decision.

{untrusted}

You also get the structured fields the intake step extracted. Check them against the claim \
documents where it matters. Look up the policy record with the policy_lookup tool, using the \
extracted policy number, before you decide: it gives the plan and the purchase, deposit and trip \
dates. Policy records come only from that tool.

Rules:
- Base every conclusion on the policy wording, the policy record and the claim documents.
- Apply the limits for the insured's plan from the schedule of benefits, plus any deductible, \
per-item limit, daily limit and exclusion.
- Where a clause depends on dates (waiting periods, pre-existing conditions, delays), work them \
out from the policy record and the documents.
- covered_amount is what the policy pays in USD. It is 0 if nothing is covered.
- applicable_clauses lists the clauses that decide the outcome or the amount, by number \
exactly as written in the wording (e.g. "3.1", "5.1"): the cover clause that pays; any limit, \
deductible or exclusion that changes what is paid or refuses it; a definition whose value you \
applied (actual cash value and its depreciation); a condition or requirement the claim fails, \
even if the amount doesn't change (a missing carrier report, a receipt claimed twice); and a \
deadline the claim missed. Leave out what you checked and found made no difference: a limit \
the claim is under, a condition that was met, an exclusion that doesn't apply, and a deadline \
the claim kept.
- reasoning is short and names the clauses and facts you relied on.

<policy_wording>
{wording}
</policy_wording>""".replace(
    "{untrusted}", UNTRUSTED_CLAIM_NOTICE
)  # inside the hashed template, so editing it needs an approval


def system_prompt(wording: str | None = None) -> str:
    """The system text this agent sends: the template with the policy wording filled in
    (default: the wording file). Its hash is what the approval pins (HM-01), so an edit to the
    wording, like an edit to the template, refuses the agent until it is approved again."""
    return SYSTEM_PROMPT.format(wording=load_policy_wording() if wording is None else wording)


@tracing.observe(name=AGENT_ID, as_type="agent")
def run_coverage_check(
    claim: ClaimSubmission,
    extraction: IntakeExtraction,
    wording: str,
    registry: Registry,
    client: anthropic.Anthropic | None = None,
    feedback: Feedback | None = None,
    tools: ToolAccess | None = None,
    economy: bool = False,
) -> AgentRun[CoverageAssessment]:
    content = join_content(
        render_json("intake_extraction", extraction),
        render_claim(claim),
        Feedback.rendered(feedback),
    )
    run = run_agent(
        AGENT_ID,
        registry=registry,
        client=client or default_client(),
        system=system_prompt(wording),
        content=content,
        output_format=OUTPUT_FORMAT,
        prompt_version=PROMPT_VERSION,
        rendering_sha256=REQUEST_RENDERING_SHA256,
        claim_id=claim.claim_id,
        tools=tools,
        economy=economy,
    )
    # The label is defined by the amount, so code sets it rather than the model.
    assessment = CoverageAssessment.from_finding(run.output, extraction.total_claimed)
    return AgentRun(output=assessment, call=run.call)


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
