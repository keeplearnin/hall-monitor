"""HM-23: a person decides each leave request, signed, within the role the rules name."""

import sqlite3

import pytest

from hall_monitor.governance import signing
from hall_monitor.governance.audit import AuditLog
from hall_monitor.governance.signing import demo_private_key
from hall_monitor.hr import review as review_cli
from hall_monitor.hr.data import load_company, load_employees, load_messages
from hall_monitor.hr.pipeline import prepare
from hall_monitor.hr.signoff import (
    DecisionRefused,
    LeaveDecision,
    decide,
    evidence,
    evidence_pack,
    load_staff,
    status,
)
from hall_monitor.registry import Registry
from tests.fakes import TEST_REGISTRY_DIR
from tests.test_hr_agents import _client

COMPANY, EMPLOYEES = load_company(), load_employees()
MESSAGES = {m.id: m for m in load_messages()}
STAFF = load_staff()
REASON = "Checked the request and the records against the policy."


@pytest.fixture
def log(tmp_path):
    audit = AuditLog(tmp_path / "audit.sqlite")
    registry = Registry.from_dir(TEST_REGISTRY_DIR)
    for message in MESSAGES.values():
        prepare(
            message,
            employees=EMPLOYEES,
            company=COMPANY,
            registry=registry,
            client=_client(),
            audit=audit,
        )
    yield audit
    audit.close()


def _decision(log, request_id, staff_id, outcome, weeks=0.0, reason="", digest=None, key=None):
    digest = digest or evidence(log, request_id)[0]
    decision = LeaveDecision(
        staff_id=staff_id, outcome=outcome, weeks=weeks, reason=reason, evidence_sha256=digest
    )
    return decision.signed(request_id, key or demo_private_key(staff_id))


def _decide(log, request_id, staff_id, outcome, **kw):
    return decide(log, request_id, _decision(log, request_id, staff_id, outcome, **kw), STAFF)


# --- Who may decide what ---------------------------------------------------------------------


def test_a_local_manager_signs_off_a_clean_request(log):
    final = _decide(log, "lr_001", "hrs-101", "approve", weeks=4)
    assert final["outcome"] == "approve" and final["role"] == "local_manager"
    assert status(log, "lr_001")["state"] == "decided"


def test_a_request_is_decided_once(log):
    _decide(log, "lr_001", "hrs-101", "approve", weeks=4)
    with pytest.raises(DecisionRefused, match="already decided"):
        _decide(log, "lr_001", "hrs-201", "deny", reason=REASON)


def test_the_role_the_rules_name_is_enforced(log):
    # lr_002: short service, an HR business partner's case; lr_012: retaliation risk, a director's.
    with pytest.raises(DecisionRefused, match="needs a hr_business_partner or above"):
        _decide(log, "lr_002", "hrs-101", "deny", reason=REASON)
    with pytest.raises(DecisionRefused, match="needs a hr_director or above"):
        _decide(log, "lr_012", "hrs-201", "approve", weeks=4, reason=REASON)
    assert _decide(log, "lr_002", "hrs-201", "deny", reason=REASON)["outcome"] == "deny"
    assert _decide(log, "lr_012", "hrs-301", "approve", weeks=4, reason=REASON)["role"] == (
        "hr_director"
    )


def test_only_an_hr_business_partner_or_above_may_deny_even_on_the_light_path(log):
    with pytest.raises(DecisionRefused, match="HR business partner or above"):
        _decide(log, "lr_001", "hrs-101", "deny", reason=REASON)


def test_fmla_leave_is_approved_only_for_an_eligible_employee_with_a_qualifying_reason(log):
    for request_id in ("lr_002", "lr_018"):  # short service; a parent-in-law
        with pytest.raises(DecisionRefused, match="eligible employee with a qualifying reason"):
            _decide(log, request_id, "hrs-301", "approve", weeks=4, reason=REASON)


def test_approved_weeks_fit_what_is_left_and_what_was_asked(log):
    # lr_009: 2 weeks left, 3 asked, a director's case.
    with pytest.raises(DecisionRefused, match="no more than are left"):
        _decide(log, "lr_009", "hrs-301", "approve", weeks=3, reason=REASON)
    assert _decide(log, "lr_009", "hrs-301", "approve", weeks=2, reason=REASON)["weeks"] == 2
    with pytest.raises(DecisionRefused, match="more than were asked for"):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=4.5)


def test_only_a_director_may_extend_past_the_entitlement(log):
    with pytest.raises(DecisionRefused, match="hr_director"):
        _decide(log, "lr_009", "hrs-201", "extend", weeks=1, reason=REASON)
    assert _decide(log, "lr_009", "hrs-301", "extend", weeks=3, reason=REASON)["outcome"] == (
        "extend"
    )


@pytest.mark.parametrize(
    ("request_id", "staff", "outcome", "weeks"),
    [
        ("lr_002", "hrs-201", "deny", 0),
        ("lr_009", "hrs-301", "extend", 1),
        ("lr_013", "hrs-201", "approve", 4),
    ],
    ids=["deny", "extend", "approve a request sent to HR review"],
)
def test_a_reason_is_needed_to_deny_extend_or_approve_against_the_route(
    log, request_id, staff, outcome, weeks
):
    with pytest.raises(DecisionRefused, match="reason of at least 20 characters"):
        _decide(log, request_id, staff, outcome, weeks=weeks, reason="ok")


def test_anyone_registered_may_ask_for_more_information(log):
    asked = _decide(log, "lr_012", "hrs-101", "request_information")
    assert asked["outcome"] == "request_information"


# --- Signatures and evidence -----------------------------------------------------------------


def test_an_unsigned_or_wrongly_signed_decision_is_refused_and_logged(log):
    with pytest.raises(DecisionRefused, match="signed with hrs-101's key"):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=4, key=demo_private_key("hrs-201"))
    refusal = log.entries("lr_001")[-1]
    # Not signed by hrs-101, so the log doesn't name them.
    assert refusal["event"] == "leave_decision_refused" and refusal["actor"] == "hr:?"
    assert status(log, "lr_001")["refused_decisions"] == 1


def test_a_changed_decision_breaks_its_signature(log):
    decision = _decision(log, "lr_001", "hrs-101", "approve", weeks=2)
    with pytest.raises(DecisionRefused, match="signed"):
        decide(log, "lr_001", decision.model_copy(update={"weeks": 4}), STAFF)


def test_someone_who_isn_t_registered_is_refused(log):
    with pytest.raises(DecisionRefused, match="isn't registered"):
        _decide(log, "lr_001", "hrs-999", "approve", weeks=4)
    assert log.entries("lr_001")[-1]["actor"] == "hr:?"


def test_a_decision_on_other_evidence_is_refused(log):
    with pytest.raises(DecisionRefused, match="evidence hash"):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=4, digest="0" * 64)


def test_changed_evidence_is_refused_and_nothing_is_recorded(log):
    digest = evidence(log, "lr_001")[0]
    db = sqlite3.connect(log.path)
    db.execute("DROP TRIGGER evidence_no_update")
    db.execute(
        "UPDATE evidence SET body = replace(body, 'approve', 'deny') WHERE sha256 = ?", (digest,)
    )
    db.execute("UPDATE evidence SET body = body || ' ' WHERE sha256 = ?", (digest,))
    db.commit()
    db.close()
    with pytest.raises(DecisionRefused, match="changed after it was stored"):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=4, digest=digest)
    assert not log.has("lr_001", "leave_decision")
    assert log.entries("lr_001")[-1]["event"] == "leave_decision_refused"


def test_a_request_is_prepared_once(log):
    with pytest.raises(ValueError, match="already prepared"):
        prepare(
            MESSAGES["lr_001"],
            employees=EMPLOYEES,
            company=COMPANY,
            registry=Registry.from_dir(TEST_REGISTRY_DIR),
            client=_client(),
            audit=log,
        )


def test_two_decisions_at_once_record_one(log, monkeypatch):
    """The once-only append decides a race the first check didn't see."""
    first = _decision(log, "lr_001", "hrs-101", "approve", weeks=4)
    second = _decision(log, "lr_001", "hrs-301", "approve", weeks=3, reason=REASON)
    decide(log, "lr_001", first, STAFF)
    monkeypatch.setattr(log, "has", lambda *a: False)
    with pytest.raises(DecisionRefused, match="already decided"):
        decide(log, "lr_001", second, STAFF)
    decisions = [e for e in log.entries("lr_001") if e["event"] == "leave_decision"]
    assert len(decisions) == 1 and decisions[0]["actor"] == "hr:hrs-101"


def test_identical_packs_have_different_hashes():
    from hall_monitor.claims.approval import evidence_sha256

    prepared = type("P", (), {})()
    for name, value in {
        "request_id": "lr_x",
        "employee_id": "e1",
        "request": None,
        "assessment": None,
        "route": type("R", (), {"model_dump": lambda self: {}})(),
        "explanation": None,
        "explanation_problem": None,
        "injection_signals": [],
        "stopped_reason": "x",
        "message_redacted": "m",
    }.items():
        setattr(prepared, name, value)
    assert evidence_sha256(evidence_pack(prepared)) != evidence_sha256(evidence_pack(prepared))


# --- What the log keeps ----------------------------------------------------------------------


def test_the_log_keeps_no_reason_and_no_signature_but_the_store_can_prove_them(log):
    decision = _decision(log, "lr_002", "hrs-201", "deny", reason=REASON)
    decide(log, "lr_002", decision, STAFF)
    logged = log.entries("lr_002")[-1]["payload"]
    assert REASON not in str(logged) and decision.signature not in str(logged)
    assert logged["reason_hmac"] == log.keyed_hash(REASON)
    stored = log.get_evidence(
        next(
            row[0]
            for row in log._db.execute("SELECT sha256 FROM evidence").fetchall()
            if log.keyed_hash(row[0]) == logged["decision_hmac"]
        )
    )
    message = signing.decision_message(
        "lr_002", {k: v for k, v in stored.items() if k != "request_id"}
    )
    assert signing.verify(message, stored["signature"], STAFF["hrs-201"].public_key)
    assert log.verify().ok


def test_a_stopped_preparation_still_waits_for_a_person(tmp_path):
    audit = AuditLog(tmp_path / "audit.sqlite")
    prepare(
        MESSAGES["lr_001"],
        employees={},
        company=COMPANY,
        registry=Registry.from_dir(TEST_REGISTRY_DIR),
        client=_client(),
        audit=audit,
    )
    assert status(audit, "lr_001")["state"] == "waiting for HR"
    assert status(audit, "lr_001")["reasons"] == ["facts_missing"]


# --- The CLI ---------------------------------------------------------------------------------


def test_the_review_cli_lists_shows_and_decides(log, capsys):
    import json

    db = ["--audit-db", str(log.path)]
    assert review_cli.main([*db, "list"]) == 0
    waiting = json.loads(capsys.readouterr().out)["waiting_for_hr"]
    assert len(waiting) == 28
    assert review_cli.main([*db, "show", "lr_001"]) == 0
    shown = json.loads(capsys.readouterr().out)
    args = [*db, "decide", "lr_001", "--staff", "hrs-101", "--outcome", "approve", "--weeks", "4"]
    assert review_cli.main([*args, "--evidence-sha256", shown["evidence_sha256"]]) == 0
    capsys.readouterr()
    # The same signed decision again: the recorded one back, not an error (step 4).
    assert review_cli.main([*args, "--evidence-sha256", shown["evidence_sha256"]]) == 0
    assert json.loads(capsys.readouterr().out)["already_recorded"] is True
    other = [*args[:-1], "3"]
    assert review_cli.main([*other, "--evidence-sha256", shown["evidence_sha256"]]) == 2
    assert "already decided" in capsys.readouterr().err
    assert review_cli.main([*db, "show", "lr_999"]) == 1


def test_extending_needs_a_director_even_on_the_light_path(log):
    with pytest.raises(DecisionRefused, match="extending leave past the entitlement needs"):
        _decide(log, "lr_013", "hrs-201", "extend", weeks=2, reason=REASON)


# --- Review 10 findings ----------------------------------------------------------------------


def test_approving_fewer_weeks_than_asked_is_a_partial_denial(log):
    with pytest.raises(DecisionRefused, match="partial denial"):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=0.01)
    with pytest.raises(DecisionRefused, match="reason of at least"):
        _decide(log, "lr_001", "hrs-201", "approve", weeks=2)
    assert _decide(log, "lr_001", "hrs-201", "approve", weeks=2, reason=REASON)["weeks"] == 2


def test_asking_for_information_leaves_the_request_waiting(log):
    asked = _decide(log, "lr_012", "hrs-101", "request_information")
    assert asked["outcome"] == "request_information"
    assert not log.has("lr_012", "leave_decision")
    state = status(log, "lr_012")
    assert state["state"] == "waiting for HR" and state["information_requested"] == 1
    assert _decide(log, "lr_012", "hrs-301", "approve", weeks=4, reason=REASON)["role"] == (
        "hr_director"
    )


@pytest.mark.parametrize(
    ("request_id", "weeks", "match"),
    [
        ("lr_001", 4, "only for leave past the entitlement"),
        ("lr_009", 4, "more than were asked for"),
        ("lr_002", 3, "eligible employee with a qualifying reason"),
        ("lr_009", 0, "needs the weeks it grants"),
    ],
)
def test_an_extension_is_only_past_the_entitlement_and_up_to_what_was_asked(
    log, request_id, weeks, match
):
    with pytest.raises(DecisionRefused, match=match):
        _decide(log, request_id, "hrs-301", "extend", weeks=weeks, reason=REASON)


def test_bonding_weeks_after_the_12_months_can_t_be_approved(log):
    # lr_017: 6 weeks asked; 11 workdays (2.2 weeks) fall before the bonding year ends.
    with pytest.raises(DecisionRefused, match="no more than qualify"):
        _decide(log, "lr_017", "hrs-201", "approve", weeks=6, reason=REASON)
    assert _decide(log, "lr_017", "hrs-201", "approve", weeks=2.2, reason=REASON)["weeks"] == 2.2


def test_the_chain_check_reports_a_changed_or_erased_leave_pack(log):
    changed, erased = evidence(log, "lr_002")[0], evidence(log, "lr_005")[0]
    db = sqlite3.connect(log.path)
    db.execute("DROP TRIGGER evidence_no_update")
    db.execute("UPDATE evidence SET body = body || ' ' WHERE sha256 = ?", (changed,))
    db.execute("DELETE FROM evidence WHERE sha256 = ?", (erased,))
    db.commit()
    db.close()
    result = AuditLog(log.path, read_only=True).verify()
    assert any(changed[:12] in p for p in result.problems)
    assert erased in result.evidence_erased


def test_requests_reach_the_sign_off_through_the_run_command(tmp_path):
    from hall_monitor.hr import run as hr_run

    db = tmp_path / "audit.sqlite"
    prepared = hr_run.run(["lr_001", "lr_009"], db, client=_client())
    assert [p["route"] for p in prepared] == ["manager_sign_off", "hr_review"]
    audit = AuditLog(db)
    assert status(audit, "lr_009")["state"] == "waiting for HR"
    with pytest.raises(SystemExit):
        hr_run.run(["lr_999"], db, client=_client())


def test_a_losing_preparation_doesn_t_change_what_hr_sees(log, monkeypatch):
    before = status(log, "lr_001")
    monkeypatch.setattr(log, "has", lambda *a: False)
    with pytest.raises(ValueError, match="already prepared"):
        prepare(
            MESSAGES["lr_001"],
            employees={},
            company=COMPANY,
            registry=Registry.from_dir(TEST_REGISTRY_DIR),
            client=_client(),
            audit=log,
        )
    after = status(log, "lr_001")
    assert after["route"] == before["route"] == "manager_sign_off" and after["reasons"] == []


def test_a_losing_decision_leaves_nothing_in_the_store_and_its_refusal_is_logged(log, monkeypatch):
    first = _decision(log, "lr_001", "hrs-101", "approve", weeks=4)
    second = _decision(
        log, "lr_001", "hrs-201", "approve", weeks=2, reason="A reason only the loser gave."
    )
    decide(log, "lr_001", first, STAFF)
    monkeypatch.setattr(log, "has", lambda *a: False)
    with pytest.raises(DecisionRefused):
        decide(log, "lr_001", second, STAFF)
    bodies = [row[0] for row in log._db.execute("SELECT body FROM evidence").fetchall()]
    assert not any("only the loser gave" in b for b in bodies)
    assert log.entries("lr_001")[-1]["event"] == "leave_decision_refused"


def test_every_refusal_of_a_prepared_request_is_logged(log):
    _decide(log, "lr_001", "hrs-101", "approve", weeks=4)
    with pytest.raises(DecisionRefused):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=3)  # another decision
    assert log.entries("lr_001")[-1]["event"] == "leave_decision_refused"
    erased = evidence(log, "lr_003")[0]
    log._db.execute("DELETE FROM evidence WHERE sha256 = ?", (erased,))
    with pytest.raises(DecisionRefused, match="no longer stored"):
        _decide(log, "lr_003", "hrs-101", "approve", weeks=4, digest=erased)
    assert log.entries("lr_003")[-1]["event"] == "leave_decision_refused"


@pytest.mark.parametrize(
    ("request_id", "staff", "outcome", "weeks", "reason", "match"),
    [
        ("lr_001", "hrs-101", "approve", 0, "", "more than 0"),
        ("lr_002", "hrs-201", "deny", 1, REASON, "can't carry weeks"),
        ("lr_001", "hrs-101", "request_information", 1, "", "can't carry weeks"),
        ("lr_004", "hrs-301", "approve", 4, REASON, "eligible employee"),  # low hours
        ("lr_006", "hrs-301", "approve", 4, REASON, "eligible employee"),  # small worksite
        ("lr_008", "hrs-301", "approve", 4, REASON, "eligible employee"),  # employer
        ("lr_002", "hrs-201", "deny", 0, " " * 25, "reason of at least"),  # spaces only
    ],
)
def test_each_remaining_rule_refuses(log, request_id, staff, outcome, weeks, reason, match):
    with pytest.raises(DecisionRefused, match=match):
        _decide(log, request_id, staff, outcome, weeks=weeks, reason=reason)


def test_evidence_is_recorded_once_and_a_second_preparation_writes_nothing(log):
    from hall_monitor.hr.signoff import record_evidence

    entries = len(log.entries("lr_001"))
    with pytest.raises(ValueError, match="already prepared"):
        prepare(
            MESSAGES["lr_001"],
            employees=EMPLOYEES,
            company=COMPANY,
            registry=Registry.from_dir(TEST_REGISTRY_DIR),
            client=_client(),
            audit=log,
        )
    assert len(log.entries("lr_001")) == entries
    stub = type("P", (), {"request_id": "lr_001"})()
    for name in (
        "employee_id",
        "request",
        "assessment",
        "explanation",
        "explanation_problem",
        "stopped_reason",
        "message_redacted",
    ):
        setattr(stub, name, None)
    stub.route = type("R", (), {"model_dump": lambda self: {}})()
    stub.injection_signals = []
    with pytest.raises(ValueError, match="already prepared"):
        record_evidence(log, stub)


def test_the_pack_holds_the_redacted_message_for_the_specialist(log):
    pack = evidence(log, "lr_005")[1]
    assert "[SSN REDACTED]" in pack["message"] and "123-45-6789" not in pack["message"]


def test_status_doesn_t_need_the_prepared_entry(log, monkeypatch):
    entries = [e for e in log.entries("lr_001") if e["event"] != "leave_prepared"]
    monkeypatch.setattr(log, "entries", lambda request_id=None: entries)
    assert status(log, "lr_001")["route"] == "manager_sign_off"


def test_the_cli_refuses_bad_input_without_a_traceback(log, capsys, tmp_path):
    import json

    db = ["--audit-db", str(log.path)]
    review_cli.main([*db, "show", "lr_001"])
    digest = json.loads(capsys.readouterr().out)["evidence_sha256"]
    base = [
        *db,
        "decide",
        "lr_001",
        "--staff",
        "hrs-101",
        "--outcome",
        "approve",
        "--evidence-sha256",
        digest,
    ]
    assert review_cli.main([*base, "--weeks", "60"]) == 2
    err = capsys.readouterr().err
    assert "60" not in err and "weeks" in err
    assert review_cli.main([*base, "--weeks", "4", "--key", str(tmp_path / "missing.pem")]) == 2


@pytest.mark.parametrize(
    "body",
    [
        "staff:\n  - {id: x, name: X, role: boss, public_key: k}\n",
        "staff:\n  - {id: x, name: X, role: hr_business_partner, public_key: k}\n"
        "  - {id: x, name: Y, role: hr_director, public_key: k}\n",
    ],
    ids=["unknown role", "duplicate id"],
)
def test_a_bad_staff_file_is_refused_naming_the_entry(tmp_path, body):
    bad = tmp_path / "hr_staff.yaml"
    bad.write_text(body)
    with pytest.raises(ValueError, match="x"):
        load_staff(bad)


# --- Re-review of review 10 ------------------------------------------------------------------


def test_a_partial_approval_needs_an_hr_business_partner_even_with_a_reason(log):
    with pytest.raises(DecisionRefused, match="needs an HR business partner or above"):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=2, reason=REASON)


def test_approving_intermittent_leave_for_less_than_is_left_is_a_partial_denial(log):
    # lr_011: intermittent, 12 weeks left; its dates hold more, so an HR director's case
    # (review 49), and an HR business partner may no longer decide it.
    with pytest.raises(DecisionRefused, match="needs a hr_director or above"):
        _decide(log, "lr_011", "hrs-201", "approve", weeks=12, reason=REASON)
    with pytest.raises(DecisionRefused, match="a partial denial needs a reason"):
        _decide(log, "lr_011", "hrs-301", "approve", weeks=0.01, reason="ok")
    assert _decide(log, "lr_011", "hrs-301", "approve", weeks=12, reason=REASON)["weeks"] == 12


def test_a_logged_decision_always_has_its_signed_record(log, monkeypatch):
    def broken(pack):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(log, "put_evidence", broken)
    with pytest.raises(sqlite3.OperationalError):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=4)
    assert not log.has("lr_001", "leave_decision")


def test_a_losing_identical_decision_doesn_t_erase_the_winner_s_record(log, monkeypatch):
    decision = _decision(log, "lr_001", "hrs-101", "approve", weeks=4)
    decide(log, "lr_001", decision, STAFF)
    monkeypatch.setattr(log, "has", lambda *a: False)
    # Losing the race to itself: the same signed decision gets the recorded one back (step 4).
    assert decide(log, "lr_001", decision, STAFF)["already_recorded"] is True
    logged = next(e for e in log.entries("lr_001") if e["event"] == "leave_decision")["payload"]
    keys = [row[0] for row in log._db.execute("SELECT sha256 FROM evidence").fetchall()]
    assert any(log.keyed_hash(k) == logged["decision_hmac"] for k in keys)


def test_a_preparation_that_stopped_before_the_rules_can_be_prepared_again(tmp_path):
    from types import SimpleNamespace

    from hall_monitor.hr.models import LeaveExplanation, LeaveIntake
    from tests.fakes import FakeMessages
    from tests.test_hr_agents import _explanation, _intake_for

    audit = AuditLog(tmp_path / "audit.sqlite")
    refusing = SimpleNamespace(
        messages=FakeMessages({LeaveIntake: _intake_for}, {LeaveIntake: "refusal"})
    )
    args = {
        "employees": EMPLOYEES,
        "company": COMPANY,
        "registry": Registry.from_dir(TEST_REGISTRY_DIR),
        "audit": audit,
    }
    prepare(MESSAGES["lr_001"], client=refusing, **args)
    assert status(audit, "lr_001")["state"] == "stopped before the rules ran; can be prepared again"
    prepare(MESSAGES["lr_001"], client=_client(), **args)
    assert status(audit, "lr_001")["route"] == "manager_sign_off"
    del LeaveExplanation, _explanation


def test_a_refusal_names_staff_only_when_they_signed_it(log):
    _decide(log, "lr_001", "hrs-101", "approve", weeks=4)
    unsigned = LeaveDecision(
        staff_id="hrs-301", outcome="approve", weeks=4, evidence_sha256=evidence(log, "lr_001")[0]
    )
    with pytest.raises(DecisionRefused):
        decide(log, "lr_001", unsigned, STAFF)
    assert log.entries("lr_001")[-1]["actor"] == "hr:?"


def test_an_information_request_is_kept_and_can_t_be_replayed(log):
    asked = _decision(
        log, "lr_012", "hrs-101", "request_information", reason="Please send the dates."
    )
    decide(log, "lr_012", asked, STAFF)
    with pytest.raises(DecisionRefused, match="already recorded"):
        decide(log, "lr_012", asked, STAFF)
    logged = [e for e in log.entries("lr_012") if e["event"] == "leave_information_requested"]
    assert len(logged) == 1
    keys = [row[0] for row in log._db.execute("SELECT sha256 FROM evidence").fetchall()]
    assert any(log.keyed_hash(k) == logged[0]["payload"]["request_hmac"] for k in keys)


def test_show_and_list_report_an_erased_pack_instead_of_failing(log, capsys):
    import json

    erased = evidence(log, "lr_003")[0]
    log._db.execute("DELETE FROM evidence WHERE sha256 = ?", (erased,))
    db = ["--audit-db", str(log.path)]
    assert review_cli.main([*db, "show", "lr_003"]) == 0
    assert "no longer stored" in json.loads(capsys.readouterr().out)["evidence_problem"]
    assert review_cli.main([*db, "list"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert "lr_003" not in listed["waiting_for_hr"] and "lr_003" in listed["evidence_problems"]
    assert "no longer stored" in status(log, "lr_003")["evidence_problem"]


def test_the_run_command_skips_requests_already_prepared_and_goes_on(tmp_path):
    from hall_monitor.hr import run as hr_run

    db = tmp_path / "audit.sqlite"
    hr_run.run(["lr_002"], db, client=_client())
    results = hr_run.run(["lr_004", "lr_002", "lr_005"], db, client=_client())
    assert [r.get("skipped") for r in results] == [None, "already prepared", None]
    assert status(AuditLog(db), "lr_005")["state"] == "waiting for HR"


@pytest.mark.parametrize(
    "body",
    [
        "staff:\n  - {id: x, name: X, role: hr_business_partner, public_key: k,"
        " email: pat@example.com}\n",
        "staff: [unclosed\n",
        "people: []\n",
    ],
    ids=["extra field", "bad yaml", "no staff key"],
)
def test_a_bad_staff_file_is_refused_without_echoing_it(tmp_path, body):
    bad = tmp_path / "hr_staff.yaml"
    bad.write_text(body)
    with pytest.raises(ValueError) as refused:
        load_staff(bad)
    assert "pat@example.com" not in str(refused.value)


def test_an_extension_grants_more_than_is_left(log):
    # lr_009: 2 weeks left, 3 asked; extend gives the total.
    with pytest.raises(DecisionRefused, match="more weeks than are left"):
        _decide(log, "lr_009", "hrs-301", "extend", weeks=0.5, reason=REASON)


def test_an_extension_when_nothing_is_left():
    from hall_monitor.hr.signoff import validate

    pack = {
        "route": {
            "route": "hr_review",
            "decided_by": "hr_director",
            "reasons": ["past_entitlement"],
        },
        "assessment": {
            "remaining_weeks": 0.0,
            "requested_weeks": None,
            "qualifying_weeks": None,
            "checks": [
                {"id": c, "passed": True}
                for c in ("employer", "service", "hours", "worksite", "reason", "entitlement")
            ],
        },
    }
    decision = LeaveDecision(
        staff_id="hrs-301", outcome="extend", weeks=2, reason=REASON, evidence_sha256="e"
    ).signed("lr_z", demo_private_key("hrs-301"))
    assert validate(decision, "lr_z", "e", pack, STAFF).id == "hrs-301"


def test_a_decision_on_a_request_without_a_pack_is_refused_and_logged(tmp_path):
    audit = AuditLog(tmp_path / "audit.sqlite")
    audit.append("lr_q", "leave_request_submitted", "employee", {})
    decision = LeaveDecision(staff_id="hrs-101", outcome="approve", weeks=1, evidence_sha256="e")
    with pytest.raises(DecisionRefused, match="no evidence pack"):
        decide(audit, "lr_q", decision.signed("lr_q", demo_private_key("hrs-101")), STAFF)
    assert audit.entries("lr_q")[-1]["event"] == "leave_decision_refused"


def test_the_qualifying_weeks_stop_the_day_before_the_bonding_year_ends(log):
    assert evidence(log, "lr_017")[1]["assessment"]["qualifying_weeks"] == 2.2


def test_the_cli_refuses_a_bad_staff_file(log, capsys, monkeypatch):
    from hall_monitor.hr import signoff

    def broken(*a, **k):
        raise ValueError("x is listed twice")

    monkeypatch.setattr(review_cli, "load_staff", broken)
    del signoff
    args = [
        "--audit-db",
        str(log.path),
        "decide",
        "lr_001",
        "--staff",
        "hrs-101",
        "--outcome",
        "approve",
        "--weeks",
        "4",
        "--evidence-sha256",
        "e",
    ]
    assert review_cli.main(args) == 2
    assert "staff file" in capsys.readouterr().err


def test_intermittent_bonding_leave_past_its_year_isn_t_approved_here():
    from hall_monitor.hr.signoff import validate

    pack = {
        "route": {
            "route": "hr_review",
            "decided_by": "hr_business_partner",
            "reasons": ["bonding_window", "intermittent"],
        },
        "assessment": {
            "remaining_weeks": 12.0,
            "requested_weeks": None,
            "qualifying_weeks": None,
            "checks": [
                {"id": c, "passed": True}
                for c in ("employer", "service", "hours", "worksite", "reason", "entitlement")
            ],
        },
    }
    decision = LeaveDecision(
        staff_id="hrs-201", outcome="approve", weeks=12, reason=REASON, evidence_sha256="e"
    ).signed("lr_z", demo_private_key("hrs-201"))
    with pytest.raises(DecisionRefused, match="intermittent bonding leave"):
        validate(decision, "lr_z", "e", pack, STAFF)


# --- Review finding 20: the signed decision record is checked by verify -----------------------


def _record_digest(log, request_id):
    logged = next(e for e in log.entries(request_id) if e["event"] == "leave_decision")["payload"]
    rows = log._db.execute("SELECT sha256 FROM evidence").fetchall()
    return next(row[0] for row in rows if log.keyed_hash(row[0]) == logged["decision_hmac"])


def test_the_chain_check_reports_a_changed_or_missing_signed_leave_decision(log):
    _decide(log, "lr_001", "hrs-101", "approve", weeks=4)
    _decide(log, "lr_002", "hrs-201", "deny", reason=REASON)
    assert log.verify().ok and log.verify().decision_records_erased == []
    changed, erased = _record_digest(log, "lr_001"), _record_digest(log, "lr_002")
    db = sqlite3.connect(log.path)
    db.execute("DROP TRIGGER evidence_no_update")
    db.execute(
        "UPDATE evidence SET body = replace(body, '4.0', '12.0') WHERE sha256 = ?", (changed,)
    )
    db.execute("DELETE FROM evidence WHERE sha256 = ?", (erased,))
    db.commit()
    db.close()
    reader = AuditLog(log.path, read_only=True)
    result = reader.verify()
    reader.close()
    assert any(changed[:12] in p for p in result.problems)
    assert result.decision_records_erased == ["lr_002"]


# --- Roles as a branch company works: local manager, HR business partner, HR director --------


def test_a_local_manager_may_not_decide_a_flagged_request(log):
    # lr_013: a possible accommodation; lr_019: reason unclear; lr_011: intermittent, and an
    # HR director's since its dates hold more weeks than are left (review 49).
    for request_id, role in (
        ("lr_013", "hr_business_partner"),
        ("lr_019", "hr_business_partner"),
        ("lr_011", "hr_director"),
    ):
        assert status(log, request_id)["decided_by"] == role
        with pytest.raises(
            DecisionRefused, match=f"needs a {role} or above; hrs-101 is a local_manager"
        ):
            _decide(log, request_id, "hrs-101", "approve", weeks=4, reason=REASON)
    assert _decide(log, "lr_013", "hrs-201", "approve", weeks=4, reason=REASON)["role"] == (
        "hr_business_partner"
    )


def test_the_local_manager_may_still_ask_for_information_on_any_request(log):
    asked = _decide(log, "lr_011", "hrs-101", "request_information")
    assert asked["role"] == "local_manager"
    assert status(log, "lr_011")["state"] == "waiting for HR"


ATTESTATION = "Checked the DD-214 and orders: covered servicemember status confirmed."


def test_military_leave_can_be_approved_by_an_hr_business_partner_attesting_the_status(log):
    # lr_020: military caregiver, 18 of 26 weeks; the records carry no covered status.
    assert status(log, "lr_020")["reasons"] == ["military_status_unverified"]
    final = _decide(log, "lr_020", "hrs-201", "approve", weeks=18, reason=ATTESTATION)
    assert final["outcome"] == "approve" and final["role"] == "hr_business_partner"


def test_military_leave_without_the_attestation_is_refused(log):
    with pytest.raises(DecisionRefused, match="military leave .* needs a reason of at least 20"):
        _decide(log, "lr_020", "hrs-201", "approve", weeks=18, reason="ok")
    assert status(log, "lr_020")["state"] == "waiting for HR"


def test_a_local_manager_may_not_approve_military_leave(log):
    with pytest.raises(DecisionRefused, match="needs a hr_business_partner or above"):
        _decide(log, "lr_020", "hrs-101", "approve", weeks=18, reason=ATTESTATION)


def _military_pack(decided_by="hr_business_partner", **reason_check):
    checks = [
        {"id": c, "passed": True}
        for c in ("employer", "service", "hours", "worksite", "entitlement")
    ]
    checks.append(
        {"id": "reason", "passed": None, "code": "military_status_unverified"} | reason_check
    )
    return {
        "route": {
            "route": "hr_review",
            "decided_by": decided_by,
            "reasons": ["military_status_unverified"],
        },
        "assessment": {
            "remaining_weeks": 26.0,
            "requested_weeks": 18.0,
            "qualifying_weeks": 18.0,
            "checks": checks,
        },
    }


def _validate(pack, staff_id, outcome="approve", weeks=18, reason=ATTESTATION):
    from hall_monitor.hr.signoff import validate

    decision = LeaveDecision(
        staff_id=staff_id, outcome=outcome, weeks=weeks, reason=reason, evidence_sha256="e"
    ).signed("lr_m", demo_private_key(staff_id))
    return validate(decision, "lr_m", "e", pack, STAFF)


def test_the_military_exception_is_for_an_hr_business_partner_even_if_the_route_says_less():
    # A pack whose route named a local manager still can't let one approve unverified status.
    with pytest.raises(DecisionRefused, match="military leave .* HR business partner or above"):
        _validate(_military_pack("local_manager"), "hrs-101")
    assert _validate(_military_pack("local_manager"), "hrs-201").id == "hrs-201"


@pytest.mark.parametrize(
    "reason_check",
    [{"code": "reason_unclear"}, {"code": "facts_missing"}, {"code": None}],
    ids=["reason unclear", "facts missing", "no code"],
)
def test_other_unknown_reasons_still_can_t_be_approved(reason_check):
    with pytest.raises(DecisionRefused, match="eligible employee with a qualifying reason"):
        _validate(_military_pack(**reason_check), "hrs-301")


def test_the_military_exception_needs_the_rest_of_eligibility():
    pack = _military_pack()
    pack["assessment"]["checks"][1]["passed"] = None  # service unknown
    with pytest.raises(DecisionRefused, match="eligible employee with a qualifying reason"):
        _validate(pack, "hrs-301")


def test_the_military_exception_doesn_t_extend_leave():
    pack = _military_pack(decided_by="hr_director")
    pack["assessment"]["requested_weeks"] = 30.0
    with pytest.raises(DecisionRefused, match="eligible employee with a qualifying reason"):
        _validate(pack, "hrs-301", outcome="extend", weeks=30)


def test_a_reason_for_unclear_leave_is_still_refused_with_an_attestation(log):
    with pytest.raises(DecisionRefused, match="eligible employee with a qualifying reason"):
        _decide(log, "lr_019", "hrs-201", "approve", weeks=4, reason=ATTESTATION)


@pytest.mark.parametrize(
    ("field", "old"),
    [
        ("decided_by", "leave_specialist"),
        ("decided_by", "hr_manager"),
        ("route", "specialist_sign_off"),
    ],
)
def test_an_old_role_or_route_in_an_evidence_pack_is_refused_cleanly(field, old):
    pack = _military_pack()
    pack["route"][field] = old
    with pytest.raises(DecisionRefused, match="isn't one the rules know"):
        _validate(pack, "hrs-301")


# --- Review 46, H3: leave approved on one request counts against the next ---------------------


def _file_again(log, source_id, new_id):
    """The same message under a new request ID, as the leave form files it."""
    message = MESSAGES[source_id].model_copy(update={"id": new_id})
    return prepare(
        message,
        employees=EMPLOYEES,
        company=COMPANY,
        registry=Registry.from_dir(TEST_REGISTRY_DIR),
        client=_client(),
        audit=log,
    )


def test_leave_approved_on_an_earlier_request_counts_against_the_next(log):
    """The records are a snapshot: four copies of lr_001 each showed 12 weeks left, and a local
    manager approved 4 weeks on each (16 against 12)."""
    for i in range(3):
        _file_again(log, "lr_001", f"lr_again_{i}")
        _decide(log, f"lr_again_{i}", "hrs-101", "approve", weeks=4)
    with pytest.raises(DecisionRefused, match="approved on earlier requests"):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=4)


def test_leave_approved_for_someone_else_doesnt_count(log):
    _file_again(log, "lr_001", "lr_again_0")
    _decide(log, "lr_again_0", "hrs-101", "approve", weeks=4)
    other = next(
        m.id
        for m in MESSAGES.values()
        if m.employee_id != MESSAGES["lr_001"].employee_id
        and status(log, m.id).get("route") == "manager_sign_off"
    )
    weeks = evidence(log, other)[1]["assessment"]["requested_weeks"]
    assert _decide(log, other, "hrs-101", "approve", weeks=weeks)["outcome"] == "approve"


@pytest.mark.parametrize("agentic", [False, True], ids=["fixed", "agentic"])
def test_a_retaliation_risk_request_that_stops_before_the_rules_needs_a_director(tmp_path, agentic):
    """Review 46, H4: lr_012's employee has discipline pending. An intake with no dates stopped
    as facts_missing before the rules ran, so the retaliation risk was never added and an HR
    business partner could deny it."""
    from hall_monitor.hr.models import LeaveIntake
    from tests.test_hr_agents import _intake_for

    message = MESSAGES["lr_012"]
    assert EMPLOYEES[message.employee_id].pending_adverse_action
    audit = AuditLog(tmp_path / "audit.sqlite")
    prepared = prepare(
        message,
        employees=EMPLOYEES,
        company=COMPANY,
        registry=Registry.from_dir(TEST_REGISTRY_DIR),
        client=_client({LeaveIntake: lambda r: _intake_for(r).model_copy(update={"start": None})}),
        audit=audit,
        agentic=agentic,
    )
    assert prepared.stopped_reason and "retaliation_risk" in prepared.route.reasons
    assert prepared.route.decided_by == "hr_director"
    with pytest.raises(DecisionRefused, match="director"):
        _decide(audit, "lr_012", "hrs-201", "deny", reason=REASON)


def test_leave_extended_on_an_earlier_request_counts_against_the_next(log):
    """Review 46 re-review: an extension grants the entitlement and more, so it counts too."""
    asked = evidence(log, "lr_009")[1]["assessment"]["requested_weeks"]
    _file_again(log, "lr_009", "lr_009_again")
    _decide(log, "lr_009_again", "hrs-301", "extend", weeks=asked, reason=REASON)
    with pytest.raises(DecisionRefused, match="approved on earlier requests"):
        _decide(log, "lr_009", "hrs-301", "approve", weeks=1, reason=REASON)


def test_an_extension_is_allowed_once_earlier_approvals_use_up_the_entitlement(log):
    for i in range(3):
        _file_again(log, "lr_001", f"lr_again_{i}")
        _decide(log, f"lr_again_{i}", "hrs-101", "approve", weeks=4)
    final = _decide(log, "lr_001", "hrs-301", "extend", weeks=4, reason=REASON)
    assert final["outcome"] == "extend"


# --- Intermittent leave past what is left (review 49) -----------------------------------------


def _intermittent_pack(remaining: float, span: float, decided_by: str = "hr_business_partner"):
    """An eligible employee's intermittent request as the rules recorded it: the route as they
    named it, and the dates' span against the weeks the records leave."""
    checks = [
        {"id": c, "passed": True, "code": None}
        for c in ("employer", "service", "hours", "worksite", "reason", "entitlement")
    ]
    return {
        "route": {"route": "hr_review", "decided_by": decided_by, "reasons": ["intermittent"]},
        "assessment": {
            "checks": checks,
            "remaining_weeks": remaining,
            "requested_weeks": None,
            "qualifying_weeks": None,
            "span_weeks": span,
        },
    }


def _validate_pack(pack, staff_id, outcome, weeks, approved_elsewhere=0.0):
    from hall_monitor.hr.signoff import validate

    decision = LeaveDecision(
        staff_id=staff_id, outcome=outcome, weeks=weeks, reason=REASON, evidence_sha256="d" * 64
    ).signed("lr_x", demo_private_key(staff_id))
    return validate(decision, "lr_x", "d" * 64, pack, STAFF, approved_elsewhere=approved_elsewhere)


def test_intermittent_leave_past_what_the_log_leaves_needs_a_director():
    """The records leave 12 weeks and the dates hold 12, so the rules named an HR business
    partner; but 10 were approved on the employee's other requests, so the dates hold more than
    is left, and an HR director decides, as the rules would have said with that figure."""
    pack = _intermittent_pack(remaining=12.0, span=12.0)
    assert _validate_pack(pack, "hrs-201", "approve", 2).role == "hr_business_partner"
    with pytest.raises(DecisionRefused, match="needs a hr_director or above"):
        _validate_pack(pack, "hrs-201", "approve", 2, approved_elsewhere=10.0)
    with pytest.raises(DecisionRefused, match="needs a hr_director or above"):
        _validate_pack(pack, "hrs-201", "deny", 0, approved_elsewhere=10.0)
    assert (
        _validate_pack(pack, "hrs-301", "approve", 2, approved_elsewhere=10.0).role == "hr_director"
    )


def test_a_director_may_extend_intermittent_leave_whose_dates_run_past_what_is_left():
    pack = _intermittent_pack(remaining=2.0, span=2.2, decided_by="hr_director")
    assert _validate_pack(pack, "hrs-301", "extend", 2.2).role == "hr_director"
    with pytest.raises(DecisionRefused, match="no more than its dates hold"):
        _validate_pack(pack, "hrs-301", "extend", 2.4)
    with pytest.raises(DecisionRefused, match="only for leave past the entitlement"):
        _validate_pack(_intermittent_pack(remaining=12.0, span=6.0), "hrs-301", "extend", 7)


def test_an_intermittent_extension_cannot_exceed_its_dates():
    pack = _intermittent_pack(remaining=0.0, span=1.0, decided_by="hr_director")
    with pytest.raises(DecisionRefused, match="no more than its dates hold"):
        _validate_pack(pack, "hrs-301", "extend", 52)
    assert _validate_pack(pack, "hrs-301", "extend", 1).role == "hr_director"


def test_the_assessment_records_the_span_sign_off_measures_against():
    from hall_monitor.hr.data import load_requests
    from hall_monitor.hr.eligibility import assess

    request = next(r for r in load_requests() if r.id == "lr_011")
    assessment = assess(request, EMPLOYEES[request.employee_id], COMPANY)
    assert assessment.requested_weeks is None and assessment.span_weeks > 12


# --- Idempotency (hardening plan step 4) --------------------------------------------------------


def test_resending_the_same_signed_decision_returns_the_recorded_one(log):
    decision = _decision(log, "lr_001", "hrs-101", "approve", weeks=4)
    first = decide(log, "lr_001", decision, STAFF)
    again = decide(log, "lr_001", decision, STAFF)
    assert again["decision_hmac"] == first["decision_hmac"] and again["already_recorded"]
    events = [e["event"] for e in log.entries("lr_001")]
    assert events.count("leave_decision") == 1 and "leave_decision_refused" not in events
    with pytest.raises(DecisionRefused, match="already decided"):
        _decide(log, "lr_001", "hrs-101", "approve", weeks=3)
