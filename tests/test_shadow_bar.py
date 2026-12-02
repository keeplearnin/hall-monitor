"""Shadow before auto (HM-39, architect review point 8): in a deployment, claims run
automatically only once a shadow run's agreement, approved by the claims owner and a risk
approver, meets the bar held in code. Outside a deployment the demo runs in auto as before."""

import shutil

import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from hall_monitor.claims import rollout
from hall_monitor.claims.rollout import RolloutMode
from hall_monitor.governance import approval_signing as rules
from hall_monitor.governance.deployment import DEPLOYMENT_ENV, ROOT_ENV
from hall_monitor.governance.signing import public_key_b64
from hall_monitor.registry import APPROVALS_FILENAME
from tests.fakes import TEST_REGISTRY_DIR

GOOD = {
    "report_sha256": "a" * 64,
    "decided": 250,
    "agreement_rate": 0.97,
    "would_auto": 60,
    "would_auto_changed": 0,
}


@pytest.fixture
def registry_dir(tmp_path):
    path = tmp_path / "registry"
    shutil.copytree(TEST_REGISTRY_DIR, path)
    return path


def _deploy(registry_dir, monkeypatch, agreement=None, signers=("own-301", "risk-101")):
    """A deployment with its own root and keys, the rollout set to auto and signed, and
    optionally a shadow agreement signed by `signers`."""
    monkeypatch.setenv(DEPLOYMENT_ENV, "1")
    root = Ed25519PrivateKey.generate()
    monkeypatch.setenv(ROOT_ENV, public_key_b64(root))
    owners_path = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners_path.read_text())
    keys = {}
    for person in doc["owners"]:
        keys[person["id"]] = Ed25519PrivateKey.generate()
        person["public_key"] = public_key_b64(keys[person["id"]])
        person["demo_key"] = False
    owners_path.write_text(yaml.safe_dump(doc))
    (registry_dir / "rollout.yaml").write_text("claims: auto\n")
    approvals = yaml.safe_load((registry_dir / APPROVALS_FILENAME).read_text())
    approvals["owners"] = rules.sign_owners(doc, root)
    approvals["rollout"] = {"digest": rollout.load_rollout(registry_dir / "rollout.yaml").digest()}
    budgets = yaml.safe_load((registry_dir / "budgets.yaml").read_text())["workflows"]
    owners = sorted({w["owner"] for w in budgets.values()}) + ["risk-101"]
    approvals["budgets"]["signatures"] = [
        rules.sign_item("budgets", "budgets", approvals["budgets"], p, keys[p], "2026-12-01")
        for p in owners
    ]
    items = ["rollout"]
    if agreement is not None:
        path = registry_dir / rollout.SHADOW_AGREEMENT_FILENAME
        path.write_text(yaml.safe_dump(agreement))
        approvals["shadow_agreement"] = {"digest": rollout.load_shadow_agreement(path).digest()}
        items.append("shadow_agreement")
    for kind in items:
        people = ("own-301", "risk-101") if kind == "rollout" else signers
        approvals[kind]["signatures"] = [
            rules.sign_item(kind, kind, approvals[kind], p, keys[p], "2026-12-01") for p in people
        ]
    (registry_dir / APPROVALS_FILENAME).write_text(yaml.safe_dump(approvals))


def test_outside_a_deployment_the_approved_auto_setting_stands():
    assert rollout.approved_mode(TEST_REGISTRY_DIR) is RolloutMode.AUTO


def test_in_a_deployment_auto_without_a_shadow_agreement_runs_in_shadow(registry_dir, monkeypatch):
    _deploy(registry_dir, monkeypatch)
    assert rollout.approved_mode(registry_dir) is RolloutMode.SHADOW
    assert "no approved shadow agreement" in rollout.auto_refused(registry_dir)


def test_in_a_deployment_an_approved_agreement_over_the_bar_allows_auto(registry_dir, monkeypatch):
    _deploy(registry_dir, monkeypatch, agreement=GOOD)
    assert rollout.auto_refused(registry_dir) is None
    assert rollout.approved_mode(registry_dir) is RolloutMode.AUTO


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"decided": 120}, "decided"),
        ({"agreement_rate": 0.9}, "agreement"),
        ({"would_auto_changed": 1}, "automatically"),
    ],
)
def test_an_agreement_below_the_bar_keeps_claims_in_shadow(
    registry_dir, monkeypatch, change, reason
):
    _deploy(registry_dir, monkeypatch, agreement=GOOD | change)
    assert rollout.approved_mode(registry_dir) is RolloutMode.SHADOW
    assert reason in rollout.auto_refused(registry_dir)


def test_an_agreement_signed_by_the_owner_alone_isnt_approved(registry_dir, monkeypatch):
    _deploy(registry_dir, monkeypatch, agreement=GOOD, signers=("own-301",))
    assert rollout.approved_mode(registry_dir) is RolloutMode.SHADOW


def test_an_agreement_edited_after_it_was_signed_isnt_approved(registry_dir, monkeypatch):
    _deploy(registry_dir, monkeypatch, agreement=GOOD)
    path = registry_dir / rollout.SHADOW_AGREEMENT_FILENAME
    path.write_text(yaml.safe_dump(GOOD | {"agreement_rate": 0.99}))
    assert rollout.approved_mode(registry_dir) is RolloutMode.SHADOW


def test_the_shadow_report_writes_an_agreement_file(tmp_path):
    from hall_monitor.claims import shadow_report

    report = {
        "shadow": {
            "triaged": 10,
            "decided": 9,
            "waiting": 1,
            "same_next_step": 9,
            "same_payout": 9,
            "agreement_rate": 1.0,
            "would_auto": 3,
            "would_auto_changed": 0,
            "would_auto_changed_rate": 0.0,
            "decided_outside_mode": 0,
        }
    }
    out = tmp_path / "shadow_agreement.yaml"
    shadow_report.write_agreement(report, out)
    agreement = rollout.load_shadow_agreement(out)
    assert agreement.decided == 9 and agreement.would_auto_changed == 0
    assert len(agreement.report_sha256) == 64
