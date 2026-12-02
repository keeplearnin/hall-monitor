"""Shadow before auto (HM-39, architect review point 8): in a deployment, claims run
automatically only once a shadow run's agreement, approved by the claims owner and a risk
approver, meets the bar held in code, on the agents and routing code it measured. Outside a
deployment the demo runs in auto as before."""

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

COUNTS = {
    "report_sha256": "a" * 64,
    "decided": 250,
    "same_payout": 243,  # 97.2%
    "would_auto": 60,
    "would_auto_changed": 0,
}


@pytest.fixture
def registry_dir(tmp_path):
    path = tmp_path / "registry"
    shutil.copytree(TEST_REGISTRY_DIR, path)
    return path


def _sign(kind, item, entry, people, keys):
    entry["signatures"] = [
        rules.sign_item(kind, item, entry, p, keys[p], "2026-12-01") for p in people
    ]


def _deploy(registry_dir, monkeypatch, counts=None, signers=("own-301", "risk-101"), **change):
    """A deployment with its own root and keys, every approval re-signed with them, the rollout
    set to auto, and optionally a shadow agreement (counts, measured on the approved agents and
    the routing code as they are, unless `change` says otherwise) signed by `signers`."""
    monkeypatch.setenv(DEPLOYMENT_ENV, "1")
    monkeypatch.setenv("HALL_MONITOR_MIN_OWNERS_GENERATION", "1")  # a deployment pins it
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
    path = registry_dir / APPROVALS_FILENAME
    approvals = yaml.safe_load(path.read_text())
    approvals["owners"] = rules.sign_owners(doc, root)
    approvals["rollout"] = {"digest": rollout.load_rollout(registry_dir / "rollout.yaml").digest()}
    budgets = yaml.safe_load((registry_dir / "budgets.yaml").read_text())["workflows"]
    for agent, entry in approvals["agents"].items():
        owner = yaml.safe_load((registry_dir / f"{agent}.yaml").read_text())["owner"]
        _sign("agent", agent, entry, (owner, "risk-101"), keys)
    owners = sorted({w["owner"] for w in budgets.values()}) + ["risk-101"]
    _sign("budgets", "budgets", approvals["budgets"], owners, keys)
    _sign("rollout", "rollout", approvals["rollout"], ("own-301", "risk-101"), keys)
    path.write_text(yaml.safe_dump(approvals))
    if counts is not None:
        agreement = (
            counts
            | {
                "agents": rollout.measured_agents(registry_dir),
                "routing_sha256": rollout.routing_digest(),
            }
            | change
        )
        file = registry_dir / rollout.SHADOW_AGREEMENT_FILENAME
        file.write_text(yaml.safe_dump(agreement))
        entry = {"digest": rollout.load_shadow_agreement(file).digest()}
        _sign("shadow_agreement", "shadow_agreement", entry, signers, keys)
        approvals["shadow_agreement"] = entry
        path.write_text(yaml.safe_dump(approvals))


def test_outside_a_deployment_the_approved_auto_setting_stands():
    assert rollout.approved_mode(TEST_REGISTRY_DIR) is RolloutMode.AUTO


def test_in_a_deployment_auto_without_a_shadow_agreement_runs_in_shadow(registry_dir, monkeypatch):
    _deploy(registry_dir, monkeypatch)
    assert rollout.approved_mode(registry_dir) is RolloutMode.SHADOW
    assert "no approved shadow agreement" in rollout.auto_refused(registry_dir)


def test_in_a_deployment_an_approved_agreement_over_the_bar_allows_auto(registry_dir, monkeypatch):
    _deploy(registry_dir, monkeypatch, counts=COUNTS)
    assert rollout.auto_refused(registry_dir) is None
    assert rollout.approved_mode(registry_dir) is RolloutMode.AUTO


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"decided": 120, "same_payout": 118}, "decided in shadow"),
        ({"same_payout": 225}, "agreement"),
        ({"would_auto_changed": 1}, "decided differently"),
        ({"would_auto": 0}, "would pay automatically"),  # review 62: nothing to measure auto on
        ({"would_auto": 20}, "would pay automatically"),
    ],
)
def test_an_agreement_below_the_bar_keeps_claims_in_shadow(
    registry_dir, monkeypatch, change, reason
):
    _deploy(registry_dir, monkeypatch, counts=COUNTS | change)
    assert rollout.approved_mode(registry_dir) is RolloutMode.SHADOW
    assert reason in rollout.auto_refused(registry_dir)


def test_a_rate_just_under_the_bar_isnt_rounded_up(registry_dir, monkeypatch):
    """Review 62: 379 of 399 is 94.99%, which a rate rounded to three places would call 95%."""
    _deploy(registry_dir, monkeypatch, counts=COUNTS | {"decided": 399, "same_payout": 379})
    assert "agreement" in rollout.auto_refused(registry_dir)


def test_an_agreement_measured_on_other_agent_versions_keeps_claims_in_shadow(
    registry_dir, monkeypatch
):
    """Review 62: evidence from one set of agents doesn't carry over to another."""
    _deploy(registry_dir, monkeypatch, counts=COUNTS, agents={"intake": "0" * 64})
    assert "other agent versions" in rollout.auto_refused(registry_dir)


def test_an_agreement_measured_on_other_routing_code_keeps_claims_in_shadow(
    registry_dir, monkeypatch
):
    _deploy(registry_dir, monkeypatch, counts=COUNTS, routing_sha256="0" * 64)
    assert "routing code" in rollout.auto_refused(registry_dir)


def test_an_agreement_signed_by_the_owner_alone_isnt_approved(registry_dir, monkeypatch):
    _deploy(registry_dir, monkeypatch, counts=COUNTS, signers=("own-301",))
    assert rollout.approved_mode(registry_dir) is RolloutMode.SHADOW


def test_an_agreement_edited_after_it_was_signed_isnt_approved(registry_dir, monkeypatch):
    _deploy(registry_dir, monkeypatch, counts=COUNTS)
    path = registry_dir / rollout.SHADOW_AGREEMENT_FILENAME
    edited = yaml.safe_load(path.read_text()) | {"same_payout": 249}
    path.write_text(yaml.safe_dump(edited))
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
    shadow_report.write_agreement(report, out, TEST_REGISTRY_DIR)
    agreement = rollout.load_shadow_agreement(out)
    assert agreement.decided == 9 and agreement.same_payout == 9
    assert agreement.agents == rollout.measured_agents(TEST_REGISTRY_DIR)
    assert agreement.routing_sha256 == rollout.routing_digest()
    assert len(agreement.report_sha256) == 64
