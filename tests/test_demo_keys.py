"""Review 57: a deployment can't run on the public demo keys by leaving one in place."""

from __future__ import annotations

import shutil

import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from hall_monitor.claims.approval import (
    AdjustersNotApproved,
    approved_adjusters,
    load_adjusters,
    uses_demo_key,
)
from hall_monitor.governance import approval_signing as rules
from hall_monitor.governance.deployment import DEPLOYMENT_ENV, ROOT_ENV
from hall_monitor.governance.signing import public_key_b64
from hall_monitor.registry import APPROVALS_FILENAME, DEFAULT_REGISTRY_DIR
from tests.fakes import TEST_REGISTRY_DIR


@pytest.fixture
def deployment(monkeypatch):
    monkeypatch.setenv(DEPLOYMENT_ENV, "1")
    monkeypatch.delenv(ROOT_ENV, raising=False)
    monkeypatch.setenv("HALL_MONITOR_MIN_OWNERS_GENERATION", "1")  # a deployment pins it


@pytest.fixture
def registry_dir(tmp_path):
    path = tmp_path / "registry"
    shutil.copytree(TEST_REGISTRY_DIR, path)
    return path


def test_in_a_deployment_the_demo_root_approves_nothing(deployment):
    assert rules.verified_approvals(DEFAULT_REGISTRY_DIR)["agents"] == {}
    assert any("demo" in p for p in rules.problems(DEFAULT_REGISTRY_DIR))


def test_outside_a_deployment_the_demo_keys_still_work():
    assert rules.verified_approvals(DEFAULT_REGISTRY_DIR)["agents"]


def _real_keys(registry_dir, monkeypatch, *, keep_demo_for: str | None = None) -> None:
    """Give everyone a fresh key and the registry a fresh root, as a deployment would."""
    root = Ed25519PrivateKey.generate()
    monkeypatch.setenv(ROOT_ENV, public_key_b64(root))
    owners_path = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners_path.read_text())
    keys = {}
    for person in doc["owners"]:
        key = (
            rules.demo_key(person["id"])
            if person["id"] == keep_demo_for
            else Ed25519PrivateKey.generate()
        )
        keys[person["id"]] = key
        person["public_key"] = public_key_b64(key)
        person["demo_key"] = False
    owners_path.write_text(yaml.safe_dump(doc))
    approvals = yaml.safe_load((registry_dir / APPROVALS_FILENAME).read_text())
    approvals["owners"] = rules.sign_owners(doc, root)
    budgets = yaml.safe_load((registry_dir / "budgets.yaml").read_text())["workflows"]
    claims_owner = budgets["claims"]["owner"]
    for agent, entry in approvals["agents"].items():
        owner = yaml.safe_load((registry_dir / f"{agent}.yaml").read_text())["owner"]
        entry["signatures"] = [
            rules.sign_item("agent", agent, entry, p, keys[p], "2026-12-01")
            for p in (owner, "risk-101")
        ]
    for kind, people in (
        ("budgets", sorted({w["owner"] for w in budgets.values()}) + ["risk-101"]),
        ("adjusters", [claims_owner, "risk-101"]),
        ("rollout", [claims_owner, "risk-101"]),
    ):
        approvals[kind]["signatures"] = [
            rules.sign_item(kind, kind, approvals[kind], p, keys[p], "2026-12-01") for p in people
        ]
    (registry_dir / APPROVALS_FILENAME).write_text(yaml.safe_dump(approvals))


def test_a_deployment_with_its_own_root_and_keys_is_approved(deployment, registry_dir, monkeypatch):
    _real_keys(registry_dir, monkeypatch)
    assert rules.problems(registry_dir) == []
    assert rules.verified_approvals(registry_dir)["agents"]


def test_in_a_deployment_a_key_derived_from_the_public_seed_doesnt_count(
    deployment, registry_dir, monkeypatch
):
    """The YAML says demo_key: false, but the key is the public one: refused all the same."""
    _real_keys(registry_dir, monkeypatch, keep_demo_for="risk-101")
    assert rules.verified_approvals(registry_dir)["agents"] == {}


def test_the_root_comes_from_configuration(registry_dir, monkeypatch):
    _real_keys(registry_dir, monkeypatch)
    assert rules.verified_approvals(registry_dir)["agents"]
    monkeypatch.delenv(ROOT_ENV)  # back to the pinned demo root: the new owners file isn't its
    assert rules.verified_approvals(registry_dir)["agents"] == {}


def test_a_demo_adjuster_key_is_known_from_the_key_not_the_label(registry_dir):
    path = registry_dir / "adjusters.yaml"
    doc = yaml.safe_load(path.read_text())
    for adjuster in doc["adjusters"]:
        adjuster["demo_key"] = False  # the label lies
    path.write_text(yaml.safe_dump(doc))
    assert all(uses_demo_key(a) for a in load_adjusters(path).values())


def test_in_a_deployment_demo_adjuster_keys_are_refused(deployment):
    with pytest.raises(AdjustersNotApproved, match="demo"):
        approved_adjusters(DEFAULT_REGISTRY_DIR)


def test_in_a_deployment_the_boundary_wont_serve_with_the_demo_issuer(deployment):
    from hall_monitor.boundary.__main__ import main

    with pytest.raises(SystemExit, match="demo issuer"):
        main(["serve"])


def test_a_differently_spelled_demo_root_is_still_refused(deployment, monkeypatch):
    """Re-review 57: base64 decodes leniently, so compare keys, not strings."""
    spelled = rules.ROOT_PUBLIC_KEY[:10] + " " + rules.ROOT_PUBLIC_KEY[10:]
    monkeypatch.setenv(ROOT_ENV, spelled)
    assert rules.root_public_key() is None
    assert rules.verified_approvals(DEFAULT_REGISTRY_DIR)["agents"] == {}


def test_any_demo_derived_key_is_refused_whoever_it_was_derived_for(registry_dir):
    """Another person's demo key, or the adjuster seed's key for this ID, is just as public."""
    from hall_monitor.governance.signing import demo_private_key

    assert rules.is_demo_key("own-301", public_key_b64(rules.demo_key("own-302")))
    assert rules.is_demo_key("own-301", public_key_b64(demo_private_key("own-301")))
    assert rules.is_demo_key("own-301", public_key_b64(demo_private_key("adj-201")))
    assert not rules.is_demo_key("own-301", public_key_b64(Ed25519PrivateKey.generate()))
