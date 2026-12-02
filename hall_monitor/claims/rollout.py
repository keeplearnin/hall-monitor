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
"""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from hall_monitor.governance.approval_signing import verified_approvals
from hall_monitor.registry import DEFAULT_REGISTRY_DIR, ROLLOUT_FILENAME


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


def load_rollout(path: Path = DEFAULT_REGISTRY_DIR / ROLLOUT_FILENAME) -> Rollout:
    return Rollout.model_validate(yaml.safe_load(path.read_text()))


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
    return setting.claims
