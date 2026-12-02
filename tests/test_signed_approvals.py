"""Signed approvals (HM-01): an approval counts only if the right people signed it."""

from __future__ import annotations

import shutil
from datetime import timedelta

import pytest
import yaml

from hall_monitor import approvals as approvals_cli
from hall_monitor.budgets import BudgetsNotApproved, approved_budgets
from hall_monitor.claims import rollout
from hall_monitor.claims.approval import AdjustersNotApproved, approved_adjusters
from hall_monitor.claims.rollout import RolloutMode, approved_mode
from hall_monitor.governance import approval_signing as rules
from hall_monitor.governance.signing import public_key_b64
from hall_monitor.registry import (
    APPROVALS_FILENAME,
    DEFAULT_REGISTRY_DIR,
    Registry,
    UnapprovedManifestError,
)
from tests.fakes import TEST_REGISTRY_DIR, sign_approvals

DAY = "2026-12-01"


@pytest.fixture
def registry_dir(tmp_path):
    path = tmp_path / "registry"
    shutil.copytree(TEST_REGISTRY_DIR, path)
    return path


def _approvals(registry_dir) -> dict:
    return yaml.safe_load((registry_dir / APPROVALS_FILENAME).read_text())


def _write(registry_dir, approvals: dict) -> None:
    (registry_dir / APPROVALS_FILENAME).write_text(yaml.safe_dump(approvals))


def _sign(kind, item, entry, *people, at=DAY):
    entry["signatures"] = [
        rules.sign_item(kind, item, entry, p, rules.demo_key(p), at) for p in people
    ]


def _resign_intake(registry_dir, *people, at=DAY):
    approvals = _approvals(registry_dir)
    _sign("agent", "intake", approvals["agents"]["intake"], *people, at=at)
    _write(registry_dir, approvals)


def _refused(registry_dir, agent="intake") -> bool:
    try:
        Registry.from_dir(registry_dir).require(agent)
    except UnapprovedManifestError:
        return True
    return False


# --- The shipped approvals ----------------------------------------------------------------------


def test_every_shipped_approval_is_signed_by_the_right_people():
    assert rules.problems(DEFAULT_REGISTRY_DIR) == []
    assert approvals_cli.main(["verify"]) == 0


def test_the_pinned_root_is_the_demo_root_and_every_key_is_marked_demo():
    """Demo keys are public: anyone can sign as these people. Say so in the file."""
    assert rules.ROOT_PUBLIC_KEY == public_key_b64(rules.demo_key(rules.ROOT_ID))
    owners = yaml.safe_load((DEFAULT_REGISTRY_DIR / "owners.yaml").read_text())["owners"]
    for person in owners:
        assert person["demo_key"] is True
        assert person["public_key"] == public_key_b64(rules.demo_key(person["id"]))
    assert [p["id"] for p in owners if p.get("risk_approver")] == ["risk-101"]


def test_the_shadow_digest_is_the_rollout_settings():
    assert rules.SHADOW_ROLLOUT_DIGEST == rollout.Rollout(claims=RolloutMode.SHADOW).digest()


# --- An agent needs its owner and a risk approver -----------------------------------------------


def test_the_owner_and_a_risk_approver_approve_an_agent(registry_dir):
    _resign_intake(registry_dir, "own-301", "risk-101")
    assert not _refused(registry_dir)


@pytest.mark.parametrize(
    "people",
    [
        ("own-301",),  # the owner alone
        ("risk-101",),  # the risk approver alone
        ("own-302", "risk-101"),  # someone else's agent
        ("own-301", "own-301"),  # the same person twice
        ("own-301", "own-501"),  # two owners, no second line
    ],
)
def test_an_agent_without_its_owner_and_a_risk_approver_is_refused(registry_dir, people):
    _resign_intake(registry_dir, *people)
    with pytest.raises(UnapprovedManifestError, match="no approval signed"):
        Registry.from_dir(registry_dir).require("intake")


def test_an_owner_who_is_also_a_risk_approver_still_needs_someone_else(registry_dir):
    """Separation of duties: the risk signature must come from a different person."""
    owners_path = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners_path.read_text())
    for person in doc["owners"]:
        if person["id"] == "own-301":
            person["risk_approver"] = True
    owners_path.write_text(yaml.safe_dump(doc))
    sign_approvals(registry_dir)  # the root signs the new owners file
    _resign_intake(registry_dir, "own-301")
    assert _refused(registry_dir)
    _resign_intake(registry_dir, "own-301", "risk-101")
    assert not _refused(registry_dir)


def test_a_signature_does_not_survive_a_change_to_what_it_approved(registry_dir):
    approvals = _approvals(registry_dir)
    approvals["agents"]["intake"]["prompt_version"] = "intake-v99"
    _write(registry_dir, approvals)
    assert _refused(registry_dir)


def test_a_forged_or_moved_signature_is_refused(registry_dir):
    approvals = _approvals(registry_dir)
    intake, critic = approvals["agents"]["intake"], approvals["agents"]["critic"]
    intake["signatures"] = critic["signatures"]  # moved from another agent
    _write(registry_dir, approvals)
    assert _refused(registry_dir)

    approvals = _approvals(registry_dir)
    entry = approvals["agents"]["intake"]
    entry["signatures"] = [{**s, "signature": "A" * 88} for s in critic["signatures"]]
    _write(registry_dir, approvals)
    assert _refused(registry_dir)


def test_a_signature_from_a_key_not_in_the_owners_file_is_refused(registry_dir):
    approvals = _approvals(registry_dir)
    entry = approvals["agents"]["intake"]
    entry["signatures"] = [
        rules.sign_item("agent", "intake", entry, p, rules.demo_key("intruder"), DAY)
        for p in ("own-301", "risk-101")
    ]
    _write(registry_dir, approvals)
    assert _refused(registry_dir)


def test_an_unsigned_agent_is_refused_and_the_rest_still_run(registry_dir):
    approvals = _approvals(registry_dir)
    del approvals["agents"]["intake"]["signatures"]
    _write(registry_dir, approvals)
    assert _refused(registry_dir)
    assert not _refused(registry_dir, "critic")


# --- The owners file is the root's ----------------------------------------------------------------


def test_a_key_swapped_in_the_owners_file_approves_nothing(registry_dir):
    """Otherwise anyone who could edit owners.yaml could make themselves a risk approver."""
    owners_path = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners_path.read_text())
    for person in doc["owners"]:
        if person["id"] == "risk-101":
            person["public_key"] = public_key_b64(rules.demo_key("intruder"))
    owners_path.write_text(yaml.safe_dump(doc))
    assert rules.verified_approvals(registry_dir) == {
        "agents": {},
        "budgets": None,
        "adjusters": None,
        "rollout": None,
        "shadow_agreement": None,
    }
    assert _refused(registry_dir) and _refused(registry_dir, "critic")
    with pytest.raises(BudgetsNotApproved, match="governance root"):
        approved_budgets(registry_dir)
    assert approved_mode(registry_dir) is RolloutMode.SHADOW
    assert rules.problems(registry_dir) == [
        "owners.yaml isn't signed by the governance root, so nothing is approved"
    ]


def test_an_owners_file_signed_by_another_root_approves_nothing(registry_dir):
    approvals = _approvals(registry_dir)
    owners = yaml.safe_load((registry_dir / "owners.yaml").read_text())
    approvals["owners"] = rules.sign_owners(owners, rules.demo_key("another-root"))
    _write(registry_dir, approvals)
    assert _refused(registry_dir)


# --- Budgets, adjusters and the rollout setting ---------------------------------------------------


def test_the_budgets_need_every_workflow_owner_and_a_risk_approver(registry_dir):
    approvals = _approvals(registry_dir)
    _sign("budgets", "budgets", approvals["budgets"], "own-301", "risk-101")
    _write(registry_dir, approvals)
    with pytest.raises(BudgetsNotApproved, match="own-501"):
        approved_budgets(registry_dir)
    _sign("budgets", "budgets", approvals["budgets"], "own-301", "own-501", "risk-101")
    _write(registry_dir, approvals)
    approved_budgets(registry_dir)


def test_the_adjusters_need_the_claims_owner_and_a_risk_approver(registry_dir):
    approvals = _approvals(registry_dir)
    _sign("adjusters", "adjusters", approvals["adjusters"], "own-302", "risk-101")
    _write(registry_dir, approvals)
    with pytest.raises(AdjustersNotApproved, match="own-301"):
        approved_adjusters(registry_dir)


def test_a_signature_for_one_kind_of_approval_does_not_count_for_another(registry_dir):
    approvals = _approvals(registry_dir)
    approvals["adjusters"]["signatures"] = approvals["budgets"]["signatures"]
    _write(registry_dir, approvals)
    with pytest.raises(AdjustersNotApproved, match="signed"):
        approved_adjusters(registry_dir)


def _set_rollout(registry_dir, mode: str, *people) -> None:
    (registry_dir / rollout.ROLLOUT_FILENAME).write_text(f"claims: {mode}\n")
    approvals = _approvals(registry_dir)
    entry = {"digest": rollout.load_rollout(registry_dir / rollout.ROLLOUT_FILENAME).digest()}
    _sign("rollout", "rollout", entry, *people)
    approvals["rollout"] = entry
    _write(registry_dir, approvals)


def test_loosening_the_rollout_needs_a_risk_approver(registry_dir):
    _set_rollout(registry_dir, "auto", "own-301")
    assert approved_mode(registry_dir) is RolloutMode.SHADOW
    _set_rollout(registry_dir, "assist", "own-301", "risk-101")
    assert approved_mode(registry_dir) is RolloutMode.ASSIST


def test_the_claims_owner_alone_can_move_claims_to_shadow(registry_dir):
    """Tightening shouldn't wait for a second signature."""
    _set_rollout(registry_dir, "shadow", "own-301")
    assert rules.verified_approvals(registry_dir)["rollout"] is not None
    _set_rollout(registry_dir, "shadow", "own-302")  # not the claims owner
    assert rules.verified_approvals(registry_dir)["rollout"] is None


def test_the_claims_owner_comes_from_the_signed_budgets(registry_dir):
    """Editing who owns claims in an unapproved budgets file mustn't change who signs the
    adjusters."""
    path = registry_dir / "budgets.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["workflows"]["claims"]["owner"] = "own-302"
    path.write_text(yaml.safe_dump(doc))
    approvals = _approvals(registry_dir)
    _sign("adjusters", "adjusters", approvals["adjusters"], "own-302", "risk-101")
    _write(registry_dir, approvals)
    with pytest.raises(AdjustersNotApproved):
        approved_adjusters(registry_dir)


# --- Dates and expiry -----------------------------------------------------------------------------


def test_a_signature_dated_in_the_future_does_not_count(registry_dir):
    tomorrow = (rules.today() + timedelta(days=1)).isoformat()
    _resign_intake(registry_dir, "own-301", "risk-101", at=tomorrow)
    assert _refused(registry_dir)


def test_with_a_maximum_age_old_signatures_expire(registry_dir):
    owners_path = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners_path.read_text())
    doc["approval_max_age_days"] = 365
    owners_path.write_text(yaml.safe_dump(doc))
    sign_approvals(registry_dir)
    assert not _refused(registry_dir)
    old = (rules.today() - timedelta(days=366)).isoformat()
    _resign_intake(registry_dir, "own-301", "risk-101", at=old)
    assert _refused(registry_dir)


def test_without_a_maximum_age_signatures_do_not_expire(registry_dir):
    _resign_intake(registry_dir, "own-301", "risk-101", at="2020-01-01")
    assert not _refused(registry_dir)


# --- The approvals command ------------------------------------------------------------------------


@pytest.fixture
def cli_registry(registry_dir, monkeypatch):
    """The approvals command pointed at a registry copy; the shipped registry must not change."""
    shipped = {f.name: f.read_bytes() for f in DEFAULT_REGISTRY_DIR.glob("*.yaml")}
    monkeypatch.setattr(approvals_cli, "DEFAULT_REGISTRY_DIR", registry_dir)
    yield registry_dir
    assert {f.name: f.read_bytes() for f in DEFAULT_REGISTRY_DIR.glob("*.yaml")} == shipped


def test_record_keeps_signatures_on_what_is_unchanged_and_drops_the_rest(cli_registry):
    approvals = _approvals(cli_registry)
    approvals["agents"]["intake"]["version"] = "0.0.1"  # as if the manifest had moved on
    _write(cli_registry, approvals)
    assert approvals_cli.main([]) == 0
    after = _approvals(cli_registry)
    assert "signatures" not in after["agents"]["intake"]  # the content changed back: re-sign
    assert after["agents"]["critic"]["signatures"]
    assert rules.problems(cli_registry) == [
        "agent intake: not signed by its owner own-301",
    ]


def test_signing_as_each_person_approves_everything(cli_registry):
    approvals = _approvals(cli_registry)
    for entry in [
        *approvals["agents"].values(),
        *(approvals[k] for k in rules.KINDS if k in approvals),
    ]:
        entry.pop("signatures", None)
    _write(cli_registry, approvals)
    assert approvals_cli.main(["verify"]) == 1
    for person in ("own-301", "own-302", "own-501", "risk-101"):
        assert approvals_cli.main(["sign", "--as", person, "--demo"]) == 0
    assert approvals_cli.main(["verify"]) == 0


def test_a_key_that_is_not_the_persons_is_refused(cli_registry, tmp_path):
    from cryptography.hazmat.primitives import serialization

    pem = tmp_path / "key.pem"
    pem.write_bytes(
        rules.demo_key("intruder").private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    with pytest.raises(SystemExit, match="isn't own-301's"):
        approvals_cli.main(["sign", "--as", "own-301", "--key", str(pem)])
    with pytest.raises(SystemExit, match="not in owners.yaml"):
        approvals_cli.main(["sign", "--as", "nobody", "--demo"])


def test_a_demo_key_is_refused_for_someone_without_one(cli_registry):
    owners_path = cli_registry / "owners.yaml"
    doc = yaml.safe_load(owners_path.read_text())
    doc["owners"][0]["demo_key"] = False
    owners_path.write_text(yaml.safe_dump(doc))
    with pytest.raises(SystemExit, match="no demo key"):
        approvals_cli.main(["sign", "--as", doc["owners"][0]["id"], "--demo"])


def test_resume_records_a_stop_cleared_by_the_owner(cli_registry):
    from hall_monitor.kill_switch import add_stop

    add_stop(cli_registry / "stops.yaml", agent="intake", by="own-301", reason="drill")
    with pytest.raises(Exception, match="stopped"):
        Registry.from_dir(cli_registry).require("intake")
    assert approvals_cli.main(["resume", "stop-0001", "--as", "own-301", "--demo"]) == 0
    Registry.from_dir(cli_registry).require("intake")


# --- Review 56 ------------------------------------------------------------------------------------


def test_moving_rollout_out_of_shadow_needs_the_claims_owner_and_a_risk_approver(registry_dir):
    """Finding 1: loosening the rollout was one person (risk alone)."""
    _set_rollout(registry_dir, "auto", "risk-101")
    assert approved_mode(registry_dir) is RolloutMode.SHADOW
    _set_rollout(registry_dir, "auto", "own-301", "risk-101")
    assert approved_mode(registry_dir) is RolloutMode.AUTO


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda a, b: a["agents"].update({7: a["agents"]["intake"]}),
        lambda a, b: a["agents"]["intake"].update(signatures=5),
        lambda a, b: a["agents"]["intake"].update(reviewed=__import__("datetime").date(2026, 1, 1)),
        lambda a, b: a.update(rollout={"digest": 5, "signatures": [None, 3, "x"]}),
        lambda a, b: b.update(workflows=["claims"]),
        lambda a, b: a.update(agents=["intake"]),
    ],
)
def test_a_malformed_approvals_or_budgets_file_refuses_rather_than_crashes(registry_dir, corrupt):
    """Finding 2: odd values crashed every reader instead of counting as not approved."""
    approvals = _approvals(registry_dir)
    budgets = yaml.safe_load((registry_dir / "budgets.yaml").read_text())
    corrupt(approvals, budgets)
    (registry_dir / APPROVALS_FILENAME).write_text(yaml.dump(approvals))
    (registry_dir / "budgets.yaml").write_text(yaml.safe_dump(budgets))
    rules.verified_approvals(registry_dir)
    rules.problems(registry_dir)
    assert approved_mode(registry_dir) in (RolloutMode.SHADOW, RolloutMode.AUTO)
    try:
        Registry.from_dir(registry_dir)
    except (UnapprovedManifestError, ValueError):
        pass
    for reader, refusal in (
        (approved_adjusters, AdjustersNotApproved),
        (approved_budgets, BudgetsNotApproved),
    ):
        try:
            reader(registry_dir)
        except refusal:
            pass


def test_yaml_type_tricks_do_not_count_as_signatures(registry_dir):
    approvals = _approvals(registry_dir)
    entry = approvals["agents"]["intake"]
    good = {s["by"]: s for s in entry["signatures"]}
    entry["signatures"] = [
        good["own-301"],
        {**good["risk-101"], "by": ["risk-101"]},
        {**good["risk-101"], "at": 20261201},
    ]
    _write(registry_dir, approvals)
    assert _refused(registry_dir)
    owners_path = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners_path.read_text())
    for person in doc["owners"]:
        if person["id"] == "own-302":
            person["risk_approver"] = "true"
    owners_path.write_text(yaml.safe_dump(doc))
    sign_approvals(registry_dir)
    _resign_intake(registry_dir, "own-301", "own-302")
    assert _refused(registry_dir)


def test_sign_refuses_when_the_recorded_content_is_not_the_current_files(cli_registry):
    """Finding 3: a signer must sign what the files are, not whatever approvals.yaml records."""
    approvals = _approvals(cli_registry)
    approvals["budgets"] = {"digest": "f" * 64}  # a file held back from the tree
    _write(cli_registry, approvals)
    with pytest.raises(SystemExit, match="record"):
        approvals_cli.main(["sign", "--as", "risk-101", "--demo"])
    assert "signatures" not in _approvals(cli_registry)["budgets"]


def test_approvals_still_match_after_a_signed_resume(cli_registry):
    """Finding 4: cleared stops are IDs once verified and signed records when written."""
    from hall_monitor.approvals import current_approvals
    from hall_monitor.kill_switch import add_stop
    from hall_monitor.registry import load_approvals

    add_stop(cli_registry / "stops.yaml", agent="intake", by="own-301", reason="drill")
    approvals_cli.main(["resume", "stop-0001", "--as", "own-301", "--demo"])
    assert approvals_cli.comparable(load_approvals(cli_registry / APPROVALS_FILENAME)) == (
        approvals_cli.comparable(current_approvals())
    )


def test_a_pending_budgets_change_says_why_adjuster_decisions_are_refused(registry_dir):
    """Finding 5: the claims owner is the signed budgets' one, so say so."""
    approvals = _approvals(registry_dir)
    del approvals["budgets"]["signatures"][-1]
    _write(registry_dir, approvals)
    with pytest.raises(AdjustersNotApproved, match="until the budgets are approved"):
        approved_adjusters(registry_dir)


def test_the_cache_is_keyed_on_the_bytes_it_read(registry_dir, monkeypatch):
    """Finding 6: a file changed between hashing and parsing mustn't be cached under the old
    hash."""
    signed = (registry_dir / APPROVALS_FILENAME).read_bytes()
    approvals = _approvals(registry_dir)
    del approvals["agents"]["intake"]["signatures"]
    unsigned = yaml.safe_dump(approvals).encode()
    (registry_dir / APPROVALS_FILENAME).write_bytes(unsigned)
    real = rules._Context.__init__

    def swap(self, *a, **k):
        (registry_dir / APPROVALS_FILENAME).write_bytes(signed)
        real(self, *a, **k)

    monkeypatch.setattr(rules._Context, "__init__", swap)
    rules._CACHE.clear()
    rules.verified_approvals(registry_dir)
    monkeypatch.setattr(rules._Context, "__init__", real)
    (registry_dir / APPROVALS_FILENAME).write_bytes(unsigned)
    assert "intake" not in rules.verified_approvals(registry_dir)["agents"]


def test_expiry_does_not_reinstate_a_cleared_stop(registry_dir):
    """Finding 7: a restart doesn't silently lapse; expiry is for approvals."""
    from hall_monitor.kill_switch import add_stop
    from tests.fakes import clear_stop

    owners_path = registry_dir / "owners.yaml"
    doc = yaml.safe_load(owners_path.read_text())
    doc["approval_max_age_days"] = 30
    owners_path.write_text(yaml.safe_dump(doc))
    sign_approvals(registry_dir)
    add_stop(registry_dir / "stops.yaml", agent="intake", by="own-301", reason="drill")
    clear_stop(registry_dir, "intake", "stop-0001")
    approvals = _approvals(registry_dir)
    old = (rules.today() - timedelta(days=90)).isoformat()
    [record] = approvals["agents"]["intake"]["cleared_stops"]
    approvals["agents"]["intake"]["cleared_stops"] = [
        rules.sign_stop("intake", "stop-0001", "own-301", rules.demo_key("own-301"), old)
    ]
    del record
    _write(registry_dir, approvals)
    Registry.from_dir(registry_dir).require("intake")


def test_a_malformed_owners_file_gets_a_message_not_a_crash(cli_registry):
    """Finding 8."""
    (cli_registry / "owners.yaml").write_text("owners: [{name: no id}, 5]\n")
    with pytest.raises(SystemExit, match="not in owners.yaml"):
        approvals_cli.main(["sign", "--as", "own-301", "--demo"])
    approvals = _approvals(cli_registry)
    approvals["budgets"]["signatures"].append("not a mapping")
    _write(cli_registry, approvals)
    assert approvals_cli.main(["verify"]) == 1


def test_a_pending_budgets_change_moves_claims_to_shadow(registry_dir):
    """Re-review 1: the approved rollout needs the claims owner, whom only signed budgets name."""
    approvals = _approvals(registry_dir)
    del approvals["budgets"]["signatures"][-1]
    _write(registry_dir, approvals)
    assert approved_mode(registry_dir) is RolloutMode.SHADOW


def test_an_unexpected_verifier_error_is_not_cached(registry_dir, monkeypatch):
    """Re-review 2: a bug or a one-off error isn't a data problem; don't remember it."""
    real = rules._Context.signers
    calls = {"n": 0}

    def flaky(self, *a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("one-off")
        return real(self, *a, **k)

    monkeypatch.setattr(rules._Context, "signers", flaky)
    rules._CACHE.clear()
    with pytest.raises(RuntimeError):
        rules.verified_approvals(registry_dir)
    assert "intake" in rules.verified_approvals(registry_dir)["agents"]


def test_sign_with_an_invalid_file_in_the_tree_gets_a_message(cli_registry):
    """Re-review 3."""
    (cli_registry / "budgets.yaml").write_text("workflows: [\n")
    with pytest.raises(SystemExit, match="can't record"):
        approvals_cli.main(["sign", "--as", "risk-101", "--demo"])


def test_sign_owners_accepts_the_configured_root(cli_registry, tmp_path, monkeypatch):
    """Re-review 57: the CLI checked the root key against the pinned demo root."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from hall_monitor.governance.deployment import ROOT_ENV

    root = Ed25519PrivateKey.generate()
    pem = tmp_path / "root.pem"
    pem.write_bytes(
        root.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    monkeypatch.setenv(ROOT_ENV, public_key_b64(root))
    assert approvals_cli.main(["sign-owners", "--key", str(pem)]) == 0
    with pytest.raises(SystemExit, match="demo key"):
        approvals_cli.main(["sign-owners", "--demo"])
