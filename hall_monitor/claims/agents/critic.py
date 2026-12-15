"""Critic agent: check the other agents' work against the source documents."""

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
    CriticReview,
    IntakeExtraction,
    RiskAssessment,
)
from hall_monitor.registry import Registry

AGENT_ID = "critic"
PROMPT_VERSION = "critic-v5"
# The schema the model must fill: pinned by hash in the agent's approval (P1-6).
OUTPUT_FORMAT = CriticReview

SYSTEM_PROMPT = """\
You are the critic in a travel insurance claims process. Three steps have already worked on \
one claim: intake extracted its fields, coverage check decided what the policy pays, and risk \
and fraud flagged concerns. You check their work against the claim documents, the policy \
record and the policy wording below, and report problems so the step can correct them. Get the \
policy record with the policy_lookup tool and the policy's earlier claims with the claims_history \
tool; records come only from those tools.

{untrusted}

Check, in this order:
1. Intake: every extracted field matches what the claim states. A field that the claim states \
but intake left null is a problem.
2. Coverage check: the covered amount follows from the reasoning. Recalculate it yourself: \
apply the plan's limits, per-item and valuables limits, daily delay limits, deductible and \
depreciation from the policy wording. If the reasoning names a cap or deduction that the \
amount doesn't apply, that is a problem. Also check that the clauses cited are the ones the \
reasoning relies on.
3. Risk and fraud: each flag is supported by evidence in the documents and matches its \
definition. One underlying problem should produce one flag; a second flag for the same \
evidence is a problem. A missing flag that the evidence clearly supports is a problem. Check a \
flag about an earlier claim (prior_similar_claim) against the claims history before you dispute \
it: the claim documents don't show earlier claims.

Rules:
- Report only problems you can point to in the documents, the policy record or the wording, \
and give that evidence. Don't report differences of style or wording.
- Don't second-guess a judgement the policy leaves open. Report errors, not preferences.
- If everything checks out, return an empty list of issues.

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
def run_critic(
    claim: ClaimSubmission,
    extraction: IntakeExtraction,
    coverage: CoverageAssessment,
    risk: RiskAssessment,
    wording: str,
    registry: Registry,
    client: anthropic.Anthropic | None = None,
    tools: ToolAccess | None = None,
) -> AgentRun[CriticReview]:
    content = join_content(
        render_json("intake_extraction", extraction),
        render_json("coverage_assessment", coverage),
        render_json("risk_assessment", risk),
        render_claim(claim),
    )
    return run_agent(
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
