"""How far claims routing is trusted: shadow, assist or auto (registry/rollout.yaml).

- **shadow:** every claim goes to an adjuster, who decides without the AI's recommendation,
  payout or coverage reasoning (the evidence pack leaves them out), so their decision is a fair
  check on the AI's; every decision needs a written reason, since the adjuster can't see whether
  it overrides the AI. The log records where the routing rule would have sent each claim, and
  the agreement report (claims/shadow_report.py) compares the two.
- **assist:** every claim goes to an adjuster, with the AI's answer in the pack.
- **auto:** the routing rule decides (HM-04): small, clean claims are paid automatically.

The setting is approved by digest, like the budgets: a change is recorded with
`python -m hall_monitor.approvals` and reviewed as one. A setting that can't be read, isn't
valid or isn't the approved one counts as shadow, the most cautious mode. The mode is read when
a claim is triaged and kept with it, so a change doesn't move a claim already waiting.

In a deployment (HALL_MONITOR_DEPLOYMENT=1), auto also needs evidence: a shadow agreement
(registry/shadow_agreement.yaml, written by `python -m hall_monitor.claims.shadow_report
--agreement-out`) approved by the claims owner and a risk approver, that meets the bar below.
Without one, an approved auto setting runs in shadow. The demo outside a deployment runs in auto
with no shadow run behind it (architect review, point 8).
"""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from hall_monitor import strict_yaml
from hall_monitor.governance.approval_signing import verified_approvals
from hall_monitor.governance.deployment import in_deployment
from hall_monitor.registry import DEFAULT_REGISTRY_DIR, ROLLOUT_FILENAME, SHADOW_AGREEMENT_FILENAME

# The bar a shadow run must meet before claims may run automatically in a deployment. Set here,
# in code, so moving it is a reviewed change; these are placeholders for the risk function to
# set, not numbers anyone has agreed.
MIN_SHADOW_DECIDED = 200  # claims decided blind by adjusters
MIN_AGREEMENT_RATE = 0.95  # same payout as the AI's
MIN_WOULD_AUTO = 50  # of them, claims the rule would have paid automatically (review 62)
MAX_WOULD_AUTO_CHANGED = 0  # claims the rule would pay automatically that an adjuster changed


def routing_digest() -> str | None:
    """The routing code as it is now (evals/gate.py's `routing` set)."""
    from hall_monitor.evals.gate import CODE, code_digest  # the gate reads claims code

    return code_digest(CODE["routing"])


def measured_agents(registry_dir: Path = DEFAULT_REGISTRY_DIR) -> dict[str, str]:
    """The claims agents' approved versions now: agent ID to its manifest digest and prompt
    hash, from the signed approvals."""
    from hall_monitor.approvals import CLAIMS_AGENTS  # it imports this module

    agents = verified_approvals(registry_dir)["agents"]
    return {
        agent: f"{agents[agent].get('manifest_digest')}:{agents[agent].get('prompt_sha256')}"
        for agent in CLAIMS_AGENTS
        if agent in agents
    }


class RolloutMode(StrEnum):
    SHADOW = "shadow"
    ASSIST = "assist"
    AUTO = "auto"


class Rollout(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: RolloutMode

    def digest(self) -> str:
        """Hash of the canonical content, so comments and layout don't count as a change."""
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


class ShadowAgreement(BaseModel):
    """A shadow run's agreement figures (claims/shadow_report.py), as approved."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    decided: int = Field(ge=0)
    same_payout: int = Field(ge=0)  # counts, not a rounded rate (review 62)
    would_auto: int = Field(ge=0)
    would_auto_changed: int = Field(ge=0)
    # What the shadow run measured: evidence about one set of agents and routing code doesn't
    # carry over to another (review 62).
    agents: dict[str, str]
    routing_sha256: str | None

    def digest(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def short_of_bar(self) -> str | None:
        if self.decided < MIN_SHADOW_DECIDED:
            return f"{self.decided} claims decided in shadow, fewer than {MIN_SHADOW_DECIDED}"
        if self.same_payout > self.decided or self.same_payout < MIN_AGREEMENT_RATE * self.decided:
            return f"agreement {self.same_payout} of {self.decided}, below {MIN_AGREEMENT_RATE:.0%}"
        if self.would_auto < MIN_WOULD_AUTO:
            return (
                f"{self.would_auto} claims the rule would pay automatically, fewer than "
                f"{MIN_WOULD_AUTO}"
            )
        if self.would_auto_changed > MAX_WOULD_AUTO_CHANGED:
            return (
                f"{self.would_auto_changed} claims the rule would pay automatically were "
                "decided differently by an adjuster"
            )
        return None


def load_shadow_agreement(path: Path) -> ShadowAgreement:
    return ShadowAgreement.model_validate(strict_yaml.load(path.read_text()))


def auto_refused(registry_dir: Path = DEFAULT_REGISTRY_DIR) -> str | None:
    """Why a deployment may not run claims automatically, or None if it may: an approved shadow
    agreement must meet the bar. Outside a deployment, always None."""
    if not in_deployment():
        return None
    try:
        agreement = load_shadow_agreement(registry_dir / SHADOW_AGREEMENT_FILENAME)
    except Exception:
        return "no approved shadow agreement"
    approved = verified_approvals(registry_dir).get("shadow_agreement") or {}
    if agreement.digest() != approved.get("digest"):
        return "no approved shadow agreement"
    if agreement.agents != measured_agents(registry_dir):
        return "the shadow agreement was measured on other agent versions"
    if agreement.routing_sha256 is None or agreement.routing_sha256 != routing_digest():
        return "the shadow agreement was measured on other routing code"
    return agreement.short_of_bar()


def load_rollout(path: Path = DEFAULT_REGISTRY_DIR / ROLLOUT_FILENAME) -> Rollout:
    return Rollout.model_validate(strict_yaml.load(path.read_text()))


def approved_mode(registry_dir: Path = DEFAULT_REGISTRY_DIR) -> RolloutMode:
    """The approved claims mode; shadow if the file can't be read, isn't valid or isn't the
    approved version."""
    try:
        setting = load_rollout(registry_dir / ROLLOUT_FILENAME)
    except Exception:
        return RolloutMode.SHADOW
    # Only a signed approval counts: a risk approver's, or the claims owner's alone for shadow.
    approved = verified_approvals(registry_dir)["rollout"] or {}
    if setting.digest() != approved.get("digest"):
        return RolloutMode.SHADOW
    if setting.claims is RolloutMode.AUTO and auto_refused(registry_dir) is not None:
        return RolloutMode.SHADOW  # a deployment runs automatically only past the shadow bar
    return setting.claims
