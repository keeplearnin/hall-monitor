"""CI supply chain (hardening plan step 4): what the workflows may run, read and hold.

Static checks on .github/workflows/*.yml and the build settings, so a change that loosens one
fails its own pull request:

- every action is pinned to a full commit SHA, with the version it was in a comment (a tag can
  be moved to other code; a SHA can't);
- every workflow's token is read-only, and no job runs on pull_request_target (which would give
  a fork's code the base repository's secrets and write token);
- checkout keeps no credentials on disk for later steps to read;
- uv is a pinned version, installs exactly the lockfile (hashes included) and builds no
  locked dependency from source (the project itself is still built, by hatchling), and no
  run step installs anything outside the lockfile;
- no `${{ }}` expression is pasted into a shell command (inputs go through the environment);
- every job has a time limit;
- the project's own build backend is an exact version.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


def _load(path: Path) -> dict:
    # PyYAML reads the key `on` as True.
    data = yaml.safe_load(path.read_text())
    if True in data:
        data["on"] = data.pop(True)
    return data


def _steps(path: Path):
    for job in _load(path)["jobs"].values():
        yield from job.get("steps", [])


def test_there_are_workflows_to_check():
    assert {p.name for p in WORKFLOWS} >= {"ci.yml", "live-eval.yml"}


def _uses(path: Path) -> list[str]:
    """Every action or reusable workflow a file runs, read from the parsed YAML: steps in any
    form (block or flow) and job-level uses."""
    found = []
    for job in _load(path)["jobs"].values():
        if "uses" in job:
            found.append(job["uses"])
        found += [s["uses"] for s in job.get("steps", []) if "uses" in s]
    return found


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_is_pinned_to_a_commit_with_its_version_noted(path):
    uses = _uses(path)
    assert uses and all(PINNED.match(u) for u in uses), uses
    # The version comment sits on the line; each pinned SHA has one.
    text = path.read_text()
    for ref in uses:
        line = next(line for line in text.splitlines() if ref in line)
        assert re.search(r"#\s*v\d+\.\d+\.\d+\s*$", line), line


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_the_token_is_read_only_and_no_fork_gets_secrets(path):
    data = _load(path)
    assert data.get("permissions") == {"contents": "read"}
    for job in data["jobs"].values():
        assert "permissions" not in job or all(
            v in ("read", "none") for v in job["permissions"].values()
        )
    triggers = data["on"] if isinstance(data["on"], (dict, list)) else [data["on"]]
    assert "pull_request_target" not in triggers and "workflow_run" not in triggers


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_checkout_keeps_no_credentials(path):
    checkouts = [s for s in _steps(path) if s.get("uses", "").startswith("actions/checkout@")]
    assert checkouts
    assert all(s.get("with", {}).get("persist-credentials") is False for s in checkouts)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_uv_is_pinned_and_installs_only_the_locked_wheels(path):
    steps = list(_steps(path))
    setups = [s for s in steps if s.get("uses", "").startswith("astral-sh/setup-uv@")]
    assert setups and all(re.fullmatch(r"\d+\.\d+\.\d+", s["with"]["version"]) for s in setups)
    runs = [s.get("run", "") for s in steps]
    syncs = [r for r in runs if "uv sync" in r]
    assert syncs and all("--locked" in r and "--no-build" in r for r in syncs)
    # Nothing installed outside the lockfile.
    for r in runs:
        assert not re.search(r"\b(pip3?\s+install|uv\s+pip|uvx\b|uv\s+tool|uv\s+add)", r), r


def test_the_job_holding_the_api_key_uses_no_shared_cache():
    """A cache restored into the job with the key could carry code a pull request wrote."""
    steps = list(_steps(ROOT / ".github" / "workflows" / "live-eval.yml"))
    setups = [s for s in steps if s.get("uses", "").startswith("astral-sh/setup-uv@")]
    assert all(s["with"].get("enable-cache") is False for s in setups)
    assert not any(s.get("uses", "").startswith("actions/cache@") for s in steps)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_expression_is_pasted_into_a_shell_command(path):
    """Nor into a script an action runs (actions/github-script's `script`)."""
    for step in _steps(path):
        assert "${{" not in step.get("run", ""), step.get("name")
        assert "${{" not in str(step.get("with", {}).get("script", "")), step.get("name")


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_job_has_a_time_limit(path):
    for job in _load(path)["jobs"].values():
        assert isinstance(job.get("timeout-minutes"), int) and job["timeout-minutes"] <= 60


def test_the_build_backend_is_an_exact_version():
    build = tomllib.loads((ROOT / "pyproject.toml").read_text())["build-system"]
    assert build["requires"] and all(re.fullmatch(r"[\w.-]+==[\d.]+", r) for r in build["requires"])


def test_ci_keeps_the_full_history_the_eval_gate_reads():
    """Review 62: the gate ties results to commits in git history, so checkout fetches it all
    and no later step makes the clone shallow again."""
    text = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "fetch-depth: 0" in text
    assert "--depth" not in text.replace("fetch-depth: 0", "")
