"""Change control as code (Bounded Autonomy Standard A1, ADR 0047): the ruleset main should have.

.github/rulesets/main.json is the ruleset to apply to main (a repository setting only the owner
can change; the command is in ADR 0047). These tests keep the file meaning what the docs say: no
bypass, a pull request, the CI jobs as required checks, merge commits only. Whether GitHub holds
this ruleset is a setting the tests can't see. GitHub has enforced it on main since 14 December
2026; the independent verifier (bounded-autonomy-verifier) checks daily that the pull request,
the required checks and the deletion and force-push blocks are in force, and that the review
count and code-owner review are the ones it records.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
RULESET = ROOT / ".github" / "rulesets" / "main.json"
GITHUB_ACTIONS_APP = 15368


def _ruleset() -> dict:
    return json.loads(RULESET.read_text())


def _rules() -> dict:
    return {r["type"]: r.get("parameters", {}) for r in _ruleset()["rules"]}


def pull_request_checks(workflows: Path) -> set[str]:
    """The check name of every job that runs on every pull request. Raises AssertionError on a
    workflow shape that would make that set wrong (review 76 #1): a matrix (GitHub then reports
    "name (value)"), a pull_request filter (types, paths, branches: the check doesn't run on
    every pull request), a job with no name, or a job-level condition."""
    names = set()
    for path in sorted([*workflows.glob("*.yml"), *workflows.glob("*.yaml")]):
        data = yaml.safe_load(path.read_text())
        triggers = data.get(True, data.get("on"))
        if isinstance(triggers, str):
            triggers = [triggers]
        if "pull_request" not in triggers:
            continue
        pr = triggers["pull_request"] if isinstance(triggers, dict) else None
        assert not pr, (
            f"{path.name}: pull_request is filtered ({pr}), so a required check may not run"
        )
        for key, job in data["jobs"].items():
            assert "name" in job, f"{path.name}: job {key} has no name"
            assert "matrix" not in job.get("strategy", {}), f"{path.name}: {key} has a matrix"
            assert "if" not in job, f"{path.name}: {key} runs only under a condition"
            names.add(job["name"])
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
    assert contexts == pull_request_checks(ROOT / ".github" / "workflows")
    assert {"Lint and tests", "Dependency scan and SBOM"} <= contexts


def test_no_review_required_is_recorded_as_a_governance_exception():
    """One maintainer can't get an independent review, so the ruleset requires none (decision
    D5, ADR 0047). That is a governance exception, not independent review: the register says so
    exactly while it holds, and a ruleset that requires review requires code-owner review and
    approval of the last push with it (review 76 #7)."""
    pr = _rules()["pull_request"]
    register = (ROOT / "controls" / "controls.yaml").read_text()
    excepted = "Governance exception (single maintainer)" in register
    if pr["required_approving_review_count"] == 0:
        assert excepted
        assert pr["require_code_owner_review"] is False
    else:
        assert not excepted
        assert pr["require_code_owner_review"] is True
        assert pr["require_last_push_approval"] is True


def _workflow(tmp_path: Path, name: str, body: str) -> Path:
    (tmp_path / name).write_text(body)
    return tmp_path


_JOB = "jobs:\n  checks:\n    name: Lint and tests\n    runs-on: ubuntu-latest\n"


@pytest.mark.parametrize(
    "name, body",
    [
        (
            "ci.yml",
            "on: [pull_request]\n" + _JOB + "    strategy:\n      matrix:\n        py: [a]\n",
        ),
        ("ci.yml", "on:\n  pull_request:\n    types: [labeled]\n" + _JOB),
        ("ci.yml", "on:\n  pull_request:\n    paths: [src/**]\n" + _JOB),
        ("ci.yml", "on: [pull_request]\n" + _JOB + "    if: github.actor != 'x'\n"),
        ("ci.yaml", "on: [pull_request]\njobs:\n  checks:\n    runs-on: ubuntu-latest\n"),
    ],
    ids=["matrix", "types-filter", "paths-filter", "job-condition", "unnamed-in-yaml"],
)
def test_a_workflow_shape_that_changes_the_reported_checks_is_refused(tmp_path, name, body):
    with pytest.raises(AssertionError):
        pull_request_checks(_workflow(tmp_path, name, body))


def test_the_check_set_reads_every_pull_request_job(tmp_path):
    _workflow(tmp_path, "a.yml", "on: [pull_request]\n" + _JOB)
    _workflow(
        tmp_path,
        "b.yaml",
        "on: {pull_request: null, push: {branches: [main]}}\n"
        "jobs:\n  s:\n    name: Scan\n    runs-on: x\n",
    )
    _workflow(tmp_path, "c.yml", "on: [workflow_dispatch]\njobs:\n  l:\n    name: Live\n")
    assert pull_request_checks(tmp_path) == {"Lint and tests", "Scan"}
