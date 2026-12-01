"""CI supply chain (hardening plan step 4): what the workflows may run, read and hold.

Static checks on .github/workflows/*.yml and the build settings, so a change that loosens one
fails its own pull request:

- every action is pinned to a full commit SHA, with the version it was in a comment (a tag can
  be moved to other code; a SHA can't);
- every workflow's token is read-only, and no job runs on pull_request_target (which would give
  a fork's code the base repository's secrets and write token);
- checkout keeps no credentials on disk for later steps to read;
- uv is a pinned version, installs exactly the lockfile (hashes included) and builds no
  third-party source distribution (no package's build code runs);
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


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_is_pinned_to_a_commit_with_its_version_noted(path):
    lines = path.read_text().splitlines()
    uses = [line for line in lines if re.match(r"^\s*(- )?uses:", line)]
    assert uses
    for line in uses:
        ref, _, comment = line.split("uses:", 1)[1].partition("#")
        assert PINNED.match(ref.strip()), line
        assert re.fullmatch(r"\s*v\d+\.\d+\.\d+\s*", comment), line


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
    syncs = [s["run"] for s in steps if "uv sync" in s.get("run", "")]
    assert syncs and all("--locked" in r and "--no-build" in r for r in syncs)


def test_the_job_holding_the_api_key_uses_no_shared_cache():
    """A cache restored into the job with the key could carry code a pull request wrote."""
    steps = list(_steps(ROOT / ".github" / "workflows" / "live-eval.yml"))
    setups = [s for s in steps if s.get("uses", "").startswith("astral-sh/setup-uv@")]
    assert all(s["with"].get("enable-cache") is False for s in setups)
    assert not any(s.get("uses", "").startswith("actions/cache@") for s in steps)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_expression_is_pasted_into_a_shell_command(path):
    for step in _steps(path):
        assert "${{" not in step.get("run", ""), step.get("name")


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_job_has_a_time_limit(path):
    for job in _load(path)["jobs"].values():
        assert isinstance(job.get("timeout-minutes"), int) and job["timeout-minutes"] <= 60


def test_the_build_backend_is_an_exact_version():
    build = tomllib.loads((ROOT / "pyproject.toml").read_text())["build-system"]
    assert build["requires"] and all(re.fullmatch(r"[\w.-]+==[\d.]+", r) for r in build["requires"])
