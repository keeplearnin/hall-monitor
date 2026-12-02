"""Signed approvals can't be rolled back (architect review point 7, HM-01): the owners file
carries a generation the governance root signs, and an owners file older than the floor (a
deployment's pinned minimum, or the highest generation `approvals verify` has recorded here) is
refused, so an earlier owners file and approvals restored together approve nothing."""

import shutil

import pytest
import yaml

from hall_monitor.governance import approval_signing as rules
from hall_monitor.governance.deployment import GENERATION_FLOOR_ENV
from hall_monitor.registry import APPROVALS_FILENAME
from tests.fakes import TEST_REGISTRY_DIR, sign_approvals


@pytest.fixture
def registry_dir(tmp_path, monkeypatch):
    path = tmp_path / "registry"
    shutil.copytree(TEST_REGISTRY_DIR, path)
    monkeypatch.setattr(rules, "GENERATION_MARK", tmp_path / "var" / "owners_generation")
    monkeypatch.delenv(GENERATION_FLOOR_ENV, raising=False)
    return path


def _set_generation(registry_dir, generation):
    owners = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners.read_text())
    doc["generation"] = generation
    owners.write_text(yaml.safe_dump(doc))
    sign_approvals(registry_dir)  # the root signs the owners file again, and every approval


def test_the_shipped_owners_file_has_a_generation():
    doc = yaml.safe_load((TEST_REGISTRY_DIR / "owners.yaml").read_text())
    assert isinstance(doc.get("generation"), int) and doc["generation"] >= 1


def test_an_owners_file_at_the_floor_approves(registry_dir, monkeypatch):
    monkeypatch.setenv(GENERATION_FLOOR_ENV, "1")
    assert rules.verified_approvals(registry_dir)["agents"]


def test_an_owners_file_below_the_pinned_floor_approves_nothing(registry_dir, monkeypatch):
    monkeypatch.setenv(GENERATION_FLOOR_ENV, "2")
    assert rules.verified_approvals(registry_dir)["agents"] == {}
    assert any("generation" in p for p in rules.problems(registry_dir))


def test_restoring_an_older_owners_file_and_approvals_together_approves_nothing(registry_dir):
    """The review's scenario: both files rolled back to a version that verified before."""
    old_owners = (registry_dir / "owners.yaml").read_text()
    old_approvals = (registry_dir / APPROVALS_FILENAME).read_text()
    _set_generation(registry_dir, 2)
    assert rules.verified_approvals(registry_dir)["agents"]
    rules.record_generation(registry_dir)  # what `approvals verify` does
    (registry_dir / "owners.yaml").write_text(old_owners)
    (registry_dir / APPROVALS_FILENAME).write_text(old_approvals)
    assert rules.verified_approvals(registry_dir)["agents"] == {}


def test_the_mark_only_rises(registry_dir):
    _set_generation(registry_dir, 3)
    rules.record_generation(registry_dir)
    _set_generation(registry_dir, 1)
    rules.record_generation(registry_dir)  # an older file doesn't lower it
    assert rules.generation_floor() == 3


def test_a_generation_that_isnt_a_whole_number_approves_nothing(registry_dir):
    for bad in ("2", 1.5, True, None):
        _set_generation(registry_dir, bad)
        assert rules.verified_approvals(registry_dir)["agents"] == {}, bad


def test_a_deployment_must_pin_its_floor(registry_dir, monkeypatch):
    """Like the root key: a deployment that hasn't pinned a minimum generation approves
    nothing, so it can't forget the setting and run without rollback protection."""
    from tests.test_demo_keys import _real_keys

    monkeypatch.setenv("HALL_MONITOR_DEPLOYMENT", "1")
    _real_keys(registry_dir, monkeypatch)
    assert rules.verified_approvals(registry_dir)["agents"] == {}
    assert any(GENERATION_FLOOR_ENV in p for p in rules.problems(registry_dir))
    monkeypatch.setenv(GENERATION_FLOOR_ENV, "1")
    assert rules.verified_approvals(registry_dir)["agents"]
