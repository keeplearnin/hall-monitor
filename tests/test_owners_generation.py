"""Signed approvals can't be rolled back (architect review point 7, HM-01): the owners file
carries a generation the governance root signs, and an owners file older than the floor (a
deployment's pinned minimum, or the highest generation `approvals verify` has recorded here) is
refused, so an earlier owners file and approvals restored together approve nothing."""

import shutil
from pathlib import Path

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


# --- Review 64 --------------------------------------------------------------------------------


def test_a_fresh_checkout_has_no_floor_so_a_restored_pair_verifies(registry_dir):
    """The limit the docs state: without a pinned floor or a recorded mark (a fresh clone, a CI
    run), an earlier signed owners file and approvals verify again."""
    old_owners = (registry_dir / "owners.yaml").read_text()
    old_approvals = (registry_dir / APPROVALS_FILENAME).read_text()
    _set_generation(registry_dir, 2)
    (registry_dir / "owners.yaml").write_text(old_owners)
    (registry_dir / APPROVALS_FILENAME).write_text(old_approvals)
    assert rules.verified_approvals(registry_dir)["agents"]


def test_the_mark_is_found_whatever_the_working_directory(registry_dir, tmp_path, monkeypatch):
    _set_generation(registry_dir, 2)
    rules.record_generation(registry_dir)
    monkeypatch.chdir(tmp_path)
    assert rules.generation_floor() == 2


def test_the_default_mark_is_anchored_to_the_repository():
    root = Path(rules.__file__).resolve().parents[2]
    assert rules.DEFAULT_GENERATION_MARK == root / "var" / "owners_generation"


@pytest.mark.parametrize("content", [b"garbage\n", "²\n".encode(), b"\xff\xfe", b"-1\n", b""])
def test_a_corrupt_mark_approves_nothing(registry_dir, content):
    rules.GENERATION_MARK.parent.mkdir(parents=True, exist_ok=True)
    rules.GENERATION_MARK.write_bytes(content)
    assert rules.verified_approvals(registry_dir)["agents"] == {}
    assert any("mark" in p for p in rules.problems(registry_dir))


@pytest.mark.parametrize("value", ["²", "two", "-1", "1.5"])
def test_a_floor_that_isnt_a_whole_number_approves_nothing_without_crashing(
    registry_dir, monkeypatch, value
):
    monkeypatch.setenv(GENERATION_FLOOR_ENV, value)
    assert rules.verified_approvals(registry_dir)["agents"] == {}
    assert any(GENERATION_FLOOR_ENV in p for p in rules.problems(registry_dir))


def test_a_deployment_floor_of_zero_approves_nothing(registry_dir, monkeypatch):
    from tests.test_demo_keys import _real_keys

    monkeypatch.setenv("HALL_MONITOR_DEPLOYMENT", "1")
    _real_keys(registry_dir, monkeypatch)
    monkeypatch.setenv(GENERATION_FLOOR_ENV, "0")
    assert rules.verified_approvals(registry_dir)["agents"] == {}


def test_a_missing_generation_is_reported_as_missing(registry_dir):
    owners = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners.read_text())
    del doc["generation"]
    owners.write_text(yaml.safe_dump(doc))
    sign_approvals(registry_dir)
    [problem] = rules.problems(registry_dir)
    assert "no whole-number generation" in problem


def test_ci_requires_a_generation_bump_when_owners_changes(tmp_path):
    from hall_monitor import approvals as cli

    base = tmp_path / "base.yaml"
    head = tmp_path / "head.yaml"
    doc = yaml.safe_load((TEST_REGISTRY_DIR / "owners.yaml").read_text())
    base.write_text(yaml.safe_dump(doc))
    head.write_text(yaml.safe_dump(doc))
    assert cli.main(["check-generation", str(base), str(head)]) == 0  # unchanged
    changed = doc | {"owners": doc["owners"][:-1]}
    head.write_text(yaml.safe_dump(changed))
    assert cli.main(["check-generation", str(base), str(head)]) == 1  # changed, not raised
    head.write_text(yaml.safe_dump(changed | {"generation": doc["generation"] + 1}))
    assert cli.main(["check-generation", str(base), str(head)]) == 0


def test_ci_runs_the_generation_check():
    from pathlib import Path

    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml").read_text()
    assert "approvals check-generation" in workflow


def test_sign_owners_refuses_a_changed_file_that_keeps_its_generation(registry_dir, monkeypatch):
    from hall_monitor import approvals as cli

    monkeypatch.setattr(cli, "DEFAULT_REGISTRY_DIR", registry_dir)
    rules.record_generation(registry_dir)  # mark 1
    owners = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners.read_text())
    owners.write_text(yaml.safe_dump(doc | {"owners": doc["owners"][:-1]}))
    with pytest.raises(SystemExit, match="generation"):
        cli.main(["sign-owners", "--demo"])


def test_verify_reports_an_unwritable_mark(registry_dir, monkeypatch, tmp_path, capsys):
    from hall_monitor import approvals as cli

    monkeypatch.setattr(cli, "DEFAULT_REGISTRY_DIR", registry_dir)
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    monkeypatch.setattr(rules, "GENERATION_MARK", blocked / "owners_generation")
    blocked.chmod(0o500)  # readable (no mark yet), not writable
    try:
        assert cli.main(["verify"]) != 0
    finally:
        blocked.chmod(0o700)
    assert "not recorded" in capsys.readouterr().out


# --- Review 67 --------------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["0", 0.0, "0d", -1, True])
def test_a_malformed_approval_max_age_approves_nothing(registry_dir, bad):
    """A typo in approval_max_age_days mustn't switch expiry off: nothing is approved, and
    problems() says why."""
    owners = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners.read_text())
    doc["approval_max_age_days"] = bad
    owners.write_text(yaml.safe_dump(doc))
    sign_approvals(registry_dir)
    assert rules.verified_approvals(registry_dir)["agents"] == {}
    assert any("approval_max_age_days" in p for p in rules.problems(registry_dir))


def test_a_registry_file_with_a_key_twice_approves_nothing(registry_dir):
    """YAML keeps the last of two keys, so a second key added below a comment block would
    mislead a reviewer of the diff: refused, as the stop list already is."""
    owners = registry_dir / "owners.yaml"
    owners.write_text(owners.read_text() + "\ngeneration: 1\n")
    assert rules.verified_approvals(registry_dir)["agents"] == {}


def test_a_manifest_with_a_key_twice_is_refused(tmp_path):
    import shutil

    from hall_monitor.registry import Registry, RegistryError

    path = tmp_path / "registry"
    shutil.copytree(TEST_REGISTRY_DIR, path)
    manifest = next(p for p in sorted(path.glob("*.yaml")) if "allowed_tools" in p.read_text())
    manifest.write_text(manifest.read_text() + "\nallowed_tools: [claims_history]\n")
    with pytest.raises((RegistryError, ValueError)):
        Registry.from_dir(path)
