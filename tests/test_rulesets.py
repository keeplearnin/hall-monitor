"""Change control as code (Bounded Autonomy Standard A1, ADR 0047): the ruleset main should have.

.github/rulesets/main.json is the ruleset to apply to main (a repository setting only the owner
can change; the command is in ADR 0047). These tests keep the file meaning what the docs say: no
bypass, a pull request, the CI jobs as required checks, merge commits only. Whether GitHub holds
this ruleset is a setting the tests can't see; the verification suite compares the two.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RULESET = ROOT / ".github" / "rulesets" / "main.json"
GITHUB_ACTIONS_APP = 15368


def _ruleset() -> dict:
    return json.loads(RULESET.read_text())


def _rules() -> dict:
    return {r["type"]: r.get("parameters", {}) for r in _ruleset()["rules"]}


def _pull_request_jobs() -> set[str]:
    """The name of every job that runs on every pull request, with no condition on the job."""
    names = set()
    for path in (ROOT / ".github" / "workflows").glob("*.yml"):
        data = yaml.safe_load(path.read_text())
        triggers = data.get(True, data.get("on"))
        if "pull_request" not in triggers:
            continue
        pr = triggers["pull_request"] if isinstance(triggers, dict) else None
        if pr and ("paths" in pr or "branches" in pr or "paths-ignore" in pr):
            continue
        names |= {job["name"] for job in data["jobs"].values() if "if" not in job}
    return names


def test_the_ruleset_covers_main_is_active_and_nobody_bypasses_it():
    ruleset = _ruleset()
    assert ruleset["target"] == "branch" and ruleset["enforcement"] == "active"
    assert ruleset["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]
    assert ruleset["bypass_actors"] == []


def test_main_can_t_be_deleted_or_force_pushed():
    assert {"deletion", "non_fast_forward"} <= set(_rules())


def test_every_change_comes_through_a_pull_request_merged_with_a_merge_commit():
    pr = _rules()["pull_request"]
    assert pr["allowed_merge_methods"] == ["merge"]
    assert pr["required_review_thread_resolution"] is True
    assert pr["dismiss_stale_reviews_on_push"] is True


def test_the_required_checks_are_ci_jobs_that_run_on_every_pull_request():
    """A required check no workflow produces would block every pull request; one left out
    would let a failing job merge."""
    checks = _rules()["required_status_checks"]
    assert checks["strict_required_status_checks_policy"] is True
    contexts = {c["context"] for c in checks["required_status_checks"]}
    assert all(c["integration_id"] == GITHUB_ACTIONS_APP for c in checks["required_status_checks"])
    assert contexts == _pull_request_jobs()
    assert {"Lint and tests", "Dependency scan and SBOM"} <= contexts


def test_no_review_required_is_recorded_as_a_governance_exception():
    """One maintainer can't get an independent review, so the ruleset requires none (decision
    D5). That is a governance exception, not independent review, and the register says so."""
    reviews = _rules()["pull_request"]["required_approving_review_count"]
    register = (ROOT / "controls" / "controls.yaml").read_text()
    if reviews == 0:
        assert "Governance exception (single maintainer)" in register
        assert _rules()["pull_request"]["require_code_owner_review"] is False
