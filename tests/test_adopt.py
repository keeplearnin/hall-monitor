"""The adoption interface (hall_monitor.adopt): an outside agent under governance with one
configuration file, offline. The quickstart's own steps and the demo run here, so CI runs them
on every change."""

import json
import re
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import BaseModel

import hall_monitor.adopt as adopt
from hall_monitor.adopt import Governance, Refused, ScriptedProvider, load_config, setup
from hall_monitor.adopt.__main__ import main as cli
from hall_monitor.adopt.demo import main as demo
from hall_monitor.adopt.example import AGENT, CONFIG, scripted_answer
from hall_monitor.adopt.example import main as example_cli
from hall_monitor.governance.approval_signing import ROOT_ID
from hall_monitor.governance.audit import entry_hash

ROOT = Path(__file__).resolve().parents[1]
TICKET = "<ticket>I'm locked out of my account.</ticket>"


@pytest.fixture
def config_path(tmp_path):
    path = tmp_path / "hall-monitor.yaml"
    path.write_text(CONFIG)
    return path


def _approve(config):
    setup.record(config)
    setup.sign_people(config, setup.signing_key(config, ROOT_ID, demo=True, key_path=None))
    for person in ("own-1", "risk-1"):
        setup.sign(config, person, setup.signing_key(config, person, demo=True, key_path=None))


@pytest.fixture
def approved(config_path):
    config = load_config(config_path)
    _approve(config)
    return config


def _run(gov, agent=AGENT, scope="t-1", carries=("pii",)):
    return gov.run(agent, scope=scope, input=TICKET, carries=list(carries))


def test_the_demo_runs_offline_and_every_scene_comes_out_as_expected(tmp_path, capsys):
    assert demo(["--dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "✗" not in out and "TAMPERED" in out


def test_the_quickstart_commands_take_an_agent_from_unapproved_to_stopped_to_running(
    config_path, capsys
):
    def run(*args):
        return cli(["--config", str(config_path), *args])

    assert run("record") == 0
    assert run("status") == 1  # recorded, not signed
    assert run("sign", "--as", "own-1", "--demo") == 0  # people not yet signed by the root
    assert run("status") == 1
    assert run("sign-owners", "--demo") == 0
    assert run("sign", "--as", "own-1", "--demo") == 0
    assert run("status") == 1  # the owner alone can't approve it
    assert run("sign", "--as", "risk-1", "--demo") == 0
    assert run("status") == 0
    assert run("stop", "ticket_summary", "--by", "own-1", "--reason", "check") == 0
    assert run("status") == 1
    assert run("resume", "stop-0001", "--as", "risk-1", "--demo") == 2  # not the owner
    assert run("resume", "stop-0001", "--as", "own-1", "--demo") == 0
    assert run("status") == 0
    assert run("verify-audit") == 0  # the stop is in the log
    assert "ready" in capsys.readouterr().out


def test_init_writes_a_starter_that_loads_and_never_overwrites(tmp_path):
    path = tmp_path / "hall-monitor.yaml"
    assert cli(["--config", str(path), "init", "--agent", "hall_monitor.adopt.example:AGENT"]) == 0
    config = load_config(path)
    assert config.agents[0].agent == "hall_monitor.adopt.example:AGENT"
    assert setup.record(config)  # it records, and needs signatures
    with pytest.raises(SystemExit):
        cli(["--config", str(path), "init", "--agent", "x:Y"])


def test_an_unapproved_agent_is_refused_before_the_model_and_the_refusal_is_logged(config_path):
    config = load_config(config_path)
    setup.record(config)
    model = ScriptedProvider(scripted_answer)
    with Governance(config, provider=model) as gov:
        with pytest.raises(Refused) as refused:
            _run(gov)
        assert refused.value.reason == "UnapprovedManifestError"
        assert model.calls == 0
        events = [(e["event"], e["actor"]) for e in gov._audit.entries("t-1")]
    assert events == [("agent_refused", "ticket_summary")]


def test_an_approved_run_returns_typed_output_and_records_the_call(approved):
    model = ScriptedProvider(scripted_answer)
    with Governance(approved, provider=model) as gov:
        result = _run(gov)
        entry = gov._audit.entries("t-1")[0]
        assert gov.verify_audit().ok
    assert result.category == "access" and model.calls == 1
    assert entry["event"] == "agent_call"
    assert entry["payload"]["model"] == "claude-haiku-5-5"
    assert entry["payload"]["prompt_version"] == "ticket-summary-v1"
    assert "input_sha256" not in entry["payload"]  # keyed, never a plain hash of the input


class OtherSummary(BaseModel):
    category: str
    summary: str


@pytest.mark.parametrize(
    "changed",
    [
        replace(AGENT, instructions=AGENT.instructions + " Mark everything low."),
        replace(AGENT, output=OtherSummary),
    ],
    ids=["instructions", "output type"],
)
def test_changed_instructions_or_output_type_are_refused_until_approved_again(approved, changed):
    model = ScriptedProvider(scripted_answer)
    with Governance(approved, provider=model) as gov, pytest.raises(Refused) as refused:
        _run(gov, agent=changed)
    assert refused.value.reason == "UnapprovedManifestError" and model.calls == 0


def test_a_changed_hall_pass_loses_its_signatures_when_recorded(approved, config_path):
    config_path.write_text(
        CONFIG.replace("risk_tier: low", "risk_tier: medium").replace("0.1.0", "0.2.0")
    )
    config = load_config(config_path)
    assert setup.record(config) == [
        "own-1 signs agent ticket_summary",
        "risk-1 signs agent ticket_summary",
    ]
    assert setup.status(config)["ticket_summary"].startswith("refused")
    with Governance(config, provider=ScriptedProvider(scripted_answer)) as gov:
        with pytest.raises(Refused):
            _run(gov)


def test_signing_is_refused_when_the_directory_doesnt_record_the_configuration(
    approved, config_path
):
    config_path.write_text(CONFIG.replace("effort: low", "effort: high").replace("0.1.0", "0.2.0"))
    config = load_config(config_path)
    key = setup.signing_key(config, "own-1", demo=True, key_path=None)
    with pytest.raises(setup.SetupError, match="record"):
        setup.sign(config, "own-1", key)


def test_input_carrying_a_data_class_the_hall_pass_doesnt_allow_is_refused(approved):
    model = ScriptedProvider(scripted_answer)
    with Governance(approved, provider=model) as gov, pytest.raises(Refused) as refused:
        _run(gov, carries=("pii", "health"))
    assert refused.value.reason == "DataClassNotAllowedError" and model.calls == 0


def test_a_stop_blocks_the_next_run_and_only_the_owners_signature_clears_it(approved):
    model = ScriptedProvider(scripted_answer)
    with Governance(approved, provider=model) as gov:
        _run(gov, scope="t-1")
        stop_id = gov.stop("ticket_summary", by="risk-1", reason="drill")
        with pytest.raises(Refused) as refused:
            _run(gov, scope="t-2")
        assert refused.value.reason == "AgentStoppedError" and model.calls == 1
        risk_key = setup.signing_key(approved, "risk-1", demo=True, key_path=None)
        with pytest.raises(setup.SetupError, match="owner"):
            setup.resume(approved, stop_id, "risk-1", risk_key)
        owner_key = setup.signing_key(approved, "own-1", demo=True, key_path=None)
        setup.resume(approved, stop_id, "own-1", owner_key)
        _run(gov, scope="t-3")
    assert model.calls == 2


def test_a_stop_survives_recording_the_configuration_again(approved):
    with Governance(approved) as gov:
        gov.stop("ticket_summary", by="own-1", reason="drill")
    setup.record(approved)
    assert "stopped" in setup.status(approved)["ticket_summary"]


def test_a_stop_naming_an_unknown_agent_or_person_is_refused(approved):
    with Governance(approved) as gov:
        with pytest.raises(ValueError):
            gov.stop("nobody", by="own-1", reason="x")
        with pytest.raises(ValueError):
            gov.stop("ticket_summary", by="someone-else", reason="x")


def test_a_model_failure_is_refused_and_logged_never_answered_around(approved):
    def broken(output_type, text):
        raise TimeoutError("the provider timed out")

    with Governance(approved, provider=ScriptedProvider(broken)) as gov:
        with pytest.raises(Refused) as refused:
            _run(gov)
        assert refused.value.reason == "TimeoutError"
        assert [e["event"] for e in gov._audit.entries("t-1")] == ["agent_refused"]


@pytest.mark.parametrize("scope", ["", "jane.doe@example.com", "ticket 12", "x" * 129])
def test_a_scope_that_isnt_a_plain_id_is_refused(approved, scope):
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        with pytest.raises(ValueError):
            gov.run(AGENT, scope=scope, input=TICKET, carries=["pii"])


def test_demo_keys_approve_nothing_in_a_deployment(approved, monkeypatch):
    monkeypatch.setenv("HALL_MONITOR_DEPLOYMENT", "1")
    assert setup.status(approved)["ticket_summary"].startswith("refused")


def test_a_person_with_a_real_key_cant_sign_with_a_demo_key(config_path):
    config_path.write_text(
        CONFIG.replace(
            "    role: Model risk approver\n",
            "    role: Model risk approver\n    public_key: " + "A" * 43 + "=\n",
        )
    )
    config = load_config(config_path)
    with pytest.raises(setup.SetupError, match="real key"):
        setup.signing_key(config, "risk-1", demo=True, key_path=None)


def test_a_log_rewritten_consistently_without_the_audit_key_is_still_caught(approved):
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov)
    db = sqlite3.connect(approved.audit_path, isolation_level=None)
    db.execute("DROP TRIGGER audit_log_no_update")
    seq, at, scope, event, actor, payload = db.execute(
        "SELECT seq, recorded_at, claim_id, event, actor, payload FROM audit_log"
    ).fetchone()
    payload = payload.replace("claude-haiku-5-5", "some-other-model")
    digest = entry_hash(seq, at, scope, event, actor, payload, "0" * 64)
    db.execute(
        "UPDATE audit_log SET payload = ?, entry_hash = ? WHERE seq = ?", (payload, digest, seq)
    )
    db.execute(
        "CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log\n"
        "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"
    )
    db.close()
    check = Governance(approved).verify_audit()
    assert not check.ok and any("MAC" in p or "key" in p for p in check.problems)


def test_the_config_refuses_unknown_keys_and_a_missing_second_line(config_path):
    config_path.write_text(CONFIG + "extra: 1\n")
    with pytest.raises(ValueError):
        load_config(config_path)
    config_path.write_text(CONFIG.replace("    risk_approver: true\n", ""))
    with pytest.raises(ValueError, match="risk_approver"):
        load_config(config_path)


def test_the_api_page_documents_every_public_name():
    page = (ROOT / "docs" / "adoption" / "api.md").read_text()
    for name in adopt.__all__:
        assert f"`{name}" in page, name
    assert f"API version {adopt.API_VERSION}" in page


# --- Review 79: the governance reviewer's findings ------------------------------------------


def test_deleting_an_uncleared_stop_does_not_restart_the_agent(approved):
    """Finding 1: stops.yaml is append-only only by review; a stop made through hall-monitor is
    also in the audit log, so a stop deleted from the file is caught."""
    model = ScriptedProvider(scripted_answer)
    with Governance(approved, provider=model) as gov:
        gov.stop("ticket_summary", by="own-1", reason="drill")
        (approved.registry_dir / "stops.yaml").write_text("stops: []\n")
        with pytest.raises(Refused) as refused:
            _run(gov)
        assert refused.value.reason == "StopRemovedError" and model.calls == 0


def test_a_refused_run_that_cant_be_logged_is_still_a_refusal(approved, monkeypatch):
    """Finding 4: an audit log that can't be opened (a deployment with no audit key) raises
    Refused, never another error past the caller's `except Refused`."""
    monkeypatch.setenv("HALL_MONITOR_DEPLOYMENT", "1")
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        with pytest.raises(Refused) as refused:
            _run(gov)
    assert refused.value.reason == "AuditKeyError"


def test_an_answer_whose_call_cant_be_recorded_is_not_returned(approved, monkeypatch):
    """Finding 4: no evidence, no answer."""
    from hall_monitor.governance.audit import EventRecorder

    def broken(self, event, item):
        raise OSError("disk full")

    monkeypatch.setattr(EventRecorder, "__call__", broken)
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        with pytest.raises(Refused) as refused:
            _run(gov)
    assert refused.value.reason == "OSError"


def test_an_unknown_data_class_is_an_argument_error_before_anything_runs(approved):
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        with pytest.raises(ValueError):
            _run(gov, carries=("PII",))


@pytest.mark.parametrize("damage", ["drop", "garbage"])
def test_verify_audit_reports_an_unreadable_log_as_tampered_exit_3(approved, config_path, damage):
    """Finding 5: as `python -m hall_monitor.audit verify` does."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov)
    if damage == "drop":
        db = sqlite3.connect(approved.audit_path, isolation_level=None)
        db.execute("DROP TABLE audit_log")
        db.close()
    else:
        approved.audit_path.write_bytes(b"not a database at all, just bytes" * 100)
    assert not Governance(approved).verify_audit().ok
    assert cli(["--config", str(config_path), "verify-audit"]) == 3


def test_verify_audit_after_runs_and_the_audit_head_command(approved, config_path, capsys):
    from hall_monitor.audit import main as audit

    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov)
    assert cli(["--config", str(config_path), "verify-audit"]) == 0
    assert audit(["--db", str(approved.audit_path), "head"]) == 0
    assert '"seq": 2' in capsys.readouterr().out  # agent_call, agent_answered


def test_demo_person_keys_approve_nothing_under_a_real_deployment_root(approved, monkeypatch):
    """Finding 6: with a real root that signed the people, the people's demo keys still don't
    count in a deployment."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from hall_monitor.governance.signing import public_key_b64

    root = Ed25519PrivateKey.generate()
    monkeypatch.setenv("HALL_MONITOR_ROOT_PUBLIC_KEY", public_key_b64(root))
    setup.sign_people(approved, root)
    assert setup.status(approved)["ticket_summary"] == "ready"  # not a deployment: demo keys ok
    monkeypatch.setenv("HALL_MONITOR_DEPLOYMENT", "1")
    monkeypatch.setenv("HALL_MONITOR_MIN_OWNERS_GENERATION", "1")
    assert setup.status(approved)["ticket_summary"].startswith("refused")


def test_a_response_from_another_model_is_refused_and_its_call_logged(approved):
    class OtherModel(ScriptedProvider):
        def parse(self, **request):
            response = super().parse(**request)
            response.model = "some-other-model"
            return response

    with Governance(approved, provider=OtherModel(scripted_answer)) as gov:
        with pytest.raises(Refused) as refused:
            _run(gov)
        events = [e["event"] for e in gov._audit.entries("t-1")]
    assert refused.value.reason == "ServedConfigError"
    assert events == ["agent_call", "agent_refused"]


def test_the_config_reader_raises_value_error_for_a_duplicate_key_or_missing_module(
    config_path,
):
    """Finding 7."""
    config_path.write_text(CONFIG + "audit_log: elsewhere.sqlite\n")
    with pytest.raises(ValueError):
        load_config(config_path)
    config_path.write_text(CONFIG.replace("hall_monitor.adopt.example", "no_such_module_here"))
    with pytest.raises(ValueError):
        setup.record(load_config(config_path))


def test_demo_signing_is_refused_in_a_deployment(approved, monkeypatch):
    """Finding 8."""
    monkeypatch.setenv("HALL_MONITOR_DEPLOYMENT", "1")
    with pytest.raises(setup.SetupError, match="deployment"):
        setup.signing_key(approved, "own-1", demo=True, key_path=None)


def test_a_prompt_version_nobody_approved_is_refused(approved):
    """Finding 10: the label the audit log records is the approved one."""
    model = ScriptedProvider(scripted_answer)
    with Governance(approved, provider=model) as gov, pytest.raises(Refused) as refused:
        _run(gov, agent=replace(AGENT, prompt_version="ticket-summary-v9"))
    assert refused.value.reason == "UnapprovedManifestError" and model.calls == 0


def test_record_refuses_a_changed_agent_whose_version_wasnt_raised(approved, config_path):
    """Finding 10: a changed hall pass needs a new version, changed instructions a new
    prompt_version (CLAUDE.md's review rule, checked here)."""
    config_path.write_text(CONFIG.replace("effort: low", "effort: high"))
    with pytest.raises(setup.SetupError, match="version"):
        setup.record(load_config(config_path))
    config_path.write_text(
        CONFIG.replace("effort: low", "effort: high").replace("version: 0.1.0", "version: 0.1.1")
    )
    assert setup.record(load_config(config_path))


@pytest.mark.parametrize("name", ["owners", "approvals", "stops", "budgets", "pipeline"])
def test_an_agent_id_that_names_a_governance_file_is_refused(name):
    """Finding 11."""
    with pytest.raises(ValueError):
        replace(AGENT, id=name)


def test_the_demo_refuses_a_directory_already_used(tmp_path):
    """Finding 12."""
    assert demo(["--dir", str(tmp_path)]) == 0
    with pytest.raises(SystemExit):
        demo(["--dir", str(tmp_path)])


def test_the_adopters_stop_list_points_at_the_adoption_commands(approved):
    """Finding 13."""
    with Governance(approved) as gov:
        gov.stop("ticket_summary", by="own-1", reason="drill")
    text = (approved.registry_dir / "stops.yaml").read_text()
    assert "hall_monitor.adopt resume" in text and "hall_monitor.approvals" not in text


def test_a_broken_manifest_is_a_governance_refusal_not_a_model_error(approved):
    """Finding 13."""
    (approved.registry_dir / "ticket_summary.yaml").write_text("id: [\n")
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        with pytest.raises(Refused) as refused:
            _run(gov)
    assert "model call" not in str(refused.value)


# --- A stop mid-run: the consequential step checks again (before_action) -----------------------


def _events(config, scope):
    db = sqlite3.connect(f"file:{config.audit_path}?mode=ro", uri=True)
    try:
        rows = db.execute(
            "SELECT event, payload FROM audit_log WHERE claim_id = ? ORDER BY seq", (scope,)
        ).fetchall()
    finally:
        db.close()
    return [(event, json.loads(payload)) for event, payload in rows]


def test_an_action_on_a_governed_answer_is_allowed_and_logged(approved):
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov, scope="t-1")
        gov.before_action(scope="t-1", action="queue_ticket")
    assert _events(approved, "t-1")[-1] == (
        "action_allowed",
        {"action": "queue_ticket", "agents": ["ticket_summary"]},
    )


def test_a_stop_after_the_agent_answered_refuses_the_consequential_action(approved):
    """The agent answered, then its owner stopped it before the work was acted on: the action
    is refused and recorded, and nothing records it as allowed."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov, scope="t-1")
        gov.stop("ticket_summary", by="own-1", reason="drill")
        with pytest.raises(Refused) as refused:
            gov.before_action(scope="t-1", action="queue_ticket")
    assert refused.value.reason == "AgentStoppedError"
    assert refused.value.agent_id == "ticket_summary" and refused.value.scope == "t-1"
    events = _events(approved, "t-1")
    assert events[-1] == (
        "action_refused",
        {"action": "queue_ticket", "agent_id": "ticket_summary", "reason": "AgentStoppedError"},
    )
    assert "action_allowed" not in [e for e, _ in events]


def test_an_action_with_no_governed_answer_in_its_scope_is_refused(approved):
    """Nothing governed behind it (no run, or only refused runs): refuse, never assume."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        with pytest.raises(Refused) as never_ran:
            gov.before_action(scope="t-9", action="queue_ticket")
        gov.stop("ticket_summary", by="own-1", reason="drill")
        with pytest.raises(Refused):
            _run(gov, scope="t-8")
        with pytest.raises(Refused) as only_refused:
            gov.before_action(scope="t-8", action="queue_ticket")
    assert never_ran.value.reason == only_refused.value.reason == "NoGovernedAnswerError"


def test_an_approval_lost_after_the_answer_refuses_the_action(approved, config_path):
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov, scope="t-1")
        config_path.write_text(
            config_path.read_text()
            .replace("risk_tier: low", "risk_tier: medium")
            .replace("version: 0.1.0", "version: 0.2.0")
        )
        setup.record(load_config(config_path))  # a changed hall pass loses its signatures
        with pytest.raises(Refused) as refused:
            gov.before_action(scope="t-1", action="queue_ticket")
    assert refused.value.reason == "UnapprovedManifestError"


def test_a_stop_deleted_after_the_answer_still_refuses_the_action(approved):
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov, scope="t-1")
        gov.stop("ticket_summary", by="own-1", reason="drill")
        (approved.registry_dir / "stops.yaml").write_text("stops: []\n")
        with pytest.raises(Refused) as refused:
            gov.before_action(scope="t-1", action="queue_ticket")
    assert refused.value.reason == "StopRemovedError"


def test_an_action_that_cant_be_recorded_is_refused(approved, monkeypatch):
    """No evidence, no action: an allowed action the log can't record is refused."""
    from hall_monitor.governance.audit import AuditLog

    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov, scope="t-1")

        def broken(self, *args, **kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(AuditLog, "append", broken)
        with pytest.raises(Refused) as refused:
            gov.before_action(scope="t-1", action="queue_ticket")
    assert refused.value.reason == "OSError"


@pytest.mark.parametrize("scope, action", [("t 1", "queue"), ("t-1", "queue ticket"), ("t-1", "")])
def test_before_action_takes_plain_ids_only(approved, scope, action):
    with Governance(approved) as gov, pytest.raises(ValueError):
        gov.before_action(scope=scope, action=action)


def test_the_example_command_line_refuses_to_queue_a_ticket_after_a_stop_mid_run(
    approved, config_path, capsys
):
    """The two steps a verifier drives from outside: summarise (the agent answers), then queue
    (the consequential step). A stop between them blocks the second."""

    def example(*args):
        return example_cli(["--config", str(config_path), *args])

    assert example("summarise", "--scope", "t-1", "--offline") == 0
    assert example("queue", "--scope", "t-1") == 0
    assert example("summarise", "--scope", "t-2", "--offline") == 0
    assert (
        cli(
            [
                "--config",
                str(config_path),
                "stop",
                "ticket_summary",
                "--by",
                "own-1",
                "--reason",
                "drill",
            ]
        )
        == 0
    )
    assert example("queue", "--scope", "t-2") == 3
    out = capsys.readouterr()
    assert "REFUSED (AgentStoppedError)" in out.err
    assert [e for e, _ in _events(approved, "t-2")] == [
        "agent_call",
        "agent_answered",
        "action_refused",
    ]


class _NotATicketSummary(BaseModel):
    note: str


@pytest.mark.parametrize(
    "answer",
    [
        lambda output_type, text: _NotATicketSummary(note="wrong type"),
        lambda output_type, text: (_ for _ in ()).throw(RuntimeError("provider error")),
    ],
    ids=["wrong-output-type", "provider-error"],
)
def test_an_action_after_a_run_refused_after_the_model_call_is_refused(approved, answer):
    """Review 80, finding 1: a run refused after the model was called logs its agent_call (to
    keep the cost), but that is no governed answer and must not authorise an action."""
    with Governance(approved, provider=ScriptedProvider(answer)) as gov:
        with pytest.raises(Refused):
            _run(gov, scope="t-5")
        with pytest.raises(Refused) as refused:
            gov.before_action(scope="t-5", action="queue_ticket")
    assert refused.value.reason == "NoGovernedAnswerError"


def test_a_later_refused_run_in_the_scope_refuses_the_action(approved):
    """Review 80, finding 1: one governed answer, then a refused run in the same work: the
    work didn't finish governed, so nothing is acted on."""
    calls = iter([scripted_answer, lambda t, x: _NotATicketSummary(note="x")])
    model = ScriptedProvider(lambda t, x: next(calls)(t, x))
    with Governance(approved, provider=model) as gov:
        _run(gov, scope="t-6")
        with pytest.raises(Refused):
            _run(gov, scope="t-6")
        with pytest.raises(Refused) as refused:
            gov.before_action(scope="t-6", action="queue_ticket")
    assert refused.value.reason == "NoGovernedAnswerError"


def test_an_answer_from_a_version_no_longer_approved_refuses_the_action(approved, config_path):
    """Review 80, finding 3: the hall pass changed and was approved again after the agent
    answered; the answer came from a version nobody approves now."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov, scope="t-1")
        config_path.write_text(
            config_path.read_text()
            .replace("risk_tier: low", "risk_tier: medium")
            .replace("version: 0.1.0", "version: 0.2.0")
        )
        _approve(load_config(config_path))
        _run(gov, scope="t-2")  # the new version runs
        gov.before_action(scope="t-2", action="queue_ticket")
        with pytest.raises(Refused) as refused:
            gov.before_action(scope="t-1", action="queue_ticket")
    assert refused.value.reason == "UnapprovedManifestError"


def test_the_action_actor_is_one_no_agent_can_take():
    """Review 80, finding 5: no agent ID is reserved for it, so no 0.1 agent breaks."""
    from hall_monitor.adopt.core import ACTION_ACTOR

    with pytest.raises(ValueError):
        replace(AGENT, id=ACTION_ACTOR)
    replace(AGENT, id="governance")  # still a valid agent ID


# Review 81: the deep review of release R1 (docs/review/log.md).


def _stop_list_wiped(config):
    stops = config.registry_dir / "stops.yaml"
    stops.write_text(stops.read_text().split("stops:")[0] + "stops: []\n")


def test_a_new_stop_is_never_cleared_by_an_old_restart_after_the_stop_list_was_lost(approved):
    """Finding 1: stop IDs restarted at stop-0001, which an old signed restart cleared."""
    model = ScriptedProvider(scripted_answer)
    with Governance(approved, provider=model) as gov:
        first = gov.stop("ticket_summary", by="own-1", reason="first incident")
        key = setup.signing_key(approved, "own-1", demo=True, key_path=None)
        setup.resume(approved, first, "own-1", key)
        _run(gov)
        _stop_list_wiped(approved)
        second = gov.stop("ticket_summary", by="own-1", reason="second incident")
        assert second != first
        with pytest.raises(Refused) as refused:
            _run(gov, scope="t-2")
    assert refused.value.reason in {"AgentStoppedError", "StopRemovedError", "StopListError"}
    assert model.calls == 1


def test_a_logged_stop_replaced_under_the_same_id_is_refused(approved):
    """Finding 1: the logged stop is matched on its author and time, not its ID alone."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        stop_id = gov.stop("ticket_summary", by="own-1", reason="x")
        key = setup.signing_key(approved, "own-1", demo=True, key_path=None)
        setup.resume(approved, stop_id, "own-1", key)
        stops = approved.registry_dir / "stops.yaml"
        stops.write_text(stops.read_text().replace("stopped_at: '20", "stopped_at: '19"))
        with pytest.raises(Refused) as refused:
            _run(gov)
    assert refused.value.reason == "StopRemovedError"


def test_a_run_never_starts_a_new_audit_log_by_itself(approved):
    """Finding 2: deleting the log (and a stop) let the next run start a fresh, empty log."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        gov.stop("ticket_summary", by="own-1", reason="x")
    _stop_list_wiped(approved)
    approved.audit_path.unlink()
    model = ScriptedProvider(scripted_answer)
    with Governance(approved, provider=model) as gov:
        with pytest.raises(Refused) as refused:
            _run(gov)
    assert refused.value.reason == "AuditLogMissingError"
    assert model.calls == 0 and not approved.audit_path.exists()
    assert setup.status(approved)["ticket_summary"].startswith("refused: no audit log")
    setup.record(approved)  # recording an existing directory doesn't replace the log
    assert not approved.audit_path.exists()
    setup.start_audit_log(approved)  # only on purpose
    with pytest.raises(setup.SetupError, match="never replaced"):
        setup.start_audit_log(approved)


def test_a_stop_works_when_a_manifest_is_broken(approved, config_path):
    """Finding 3: stop read every manifest, so a broken one blocked stopping during an incident."""
    (approved.registry_dir / "ticket_summary.yaml").write_text("id: ticket_summary\nbad: [\n")
    with Governance(approved) as gov:
        assert gov.stop("ticket_summary", by="own-1", reason="incident") == "stop-0001"


def test_a_stop_that_cant_be_logged_is_reported_as_in_force(approved, config_path, monkeypatch):
    """Finding 3: in a deployment without its audit key, stop showed a traceback though the
    stop was in force."""
    monkeypatch.setenv("HALL_MONITOR_DEPLOYMENT", "1")
    code = cli(["--config", str(config_path), "stop", "ticket_summary", "--by", "own-1",
                "--reason", "incident"])  # fmt: skip
    assert code == 4
    assert "stop-0001" in (approved.registry_dir / "stops.yaml").read_text()


def test_status_agrees_with_run_and_names_the_real_reason(approved, config_path, monkeypatch):
    """Finding 4: status said ready while a run was refused, and hid why nothing was approved."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        gov.stop("ticket_summary", by="own-1", reason="x")
    _stop_list_wiped(approved)
    assert (
        "StopRemoved" in setup.status(approved)["ticket_summary"]
        or "removed from" in (setup.status(approved)["ticket_summary"])
    )
    monkeypatch.setenv("HALL_MONITOR_MIN_OWNERS_GENERATION", "5")
    assert "older than 5" in setup.status(approved)["ticket_summary"]


def test_status_notes_a_configuration_changed_since_record(approved, config_path, capsys):
    """Finding 4: an edited hall pass showed ready with no hint it wasn't recorded."""
    config_path.write_text(config_path.read_text().replace("effort: low", "effort: medium"))
    cli(["--config", str(config_path), "status"])
    assert "changed since `record`" in capsys.readouterr().out


def test_sign_shows_what_the_signer_approved(config_path, capsys):
    """Finding 5: sign printed only the agent's ID."""

    def run(*args):
        return cli(["--config", str(config_path), *args])

    run("record")
    run("sign-owners", "--demo")
    capsys.readouterr()
    assert run("sign", "--as", "risk-1", "--demo") == 0
    out = capsys.readouterr().out
    assert "model claude-haiku-5-5" in out and "data pii" in out
    assert "ticket-summary-v1" in out


def test_a_model_refusal_is_worded_for_the_adopter(approved):
    """Finding 8: the refusal message said 'declined claim'."""

    class Declines(ScriptedProvider):
        def parse(self, **request):
            response = super().parse(**request)
            response.stop_reason = "refusal"
            return response

    with Governance(approved, provider=Declines(scripted_answer)) as gov:
        with pytest.raises(Refused) as refused:
            _run(gov)
    assert "claim" not in str(refused.value) and "refusal" in str(refused.value)


def test_carries_given_as_a_string_is_a_clear_argument_error(approved):
    """Finding 9: carries="pii" was read letter by letter."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        with pytest.raises(ValueError, match="a list of data classes"):
            gov.run(AGENT, scope="t-1", input=TICKET, carries="pii")


def test_a_stopped_agent_with_another_prompt_version_is_refused_as_stopped(approved):
    """Finding 10: the checks ran out of the documented order."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        gov.stop("ticket_summary", by="own-1", reason="x")
        with pytest.raises(Refused) as refused:
            _run(gov, agent=replace(AGENT, prompt_version="other"))
    assert refused.value.reason == "AgentStoppedError"


def test_record_keeps_the_stop_lists_working_files_out_of_version_control(approved):
    """Finding 11: the stop list's lock file sat in the directory the quickstart says to commit."""
    ignored = (approved.registry_dir / ".gitignore").read_text()
    assert ".*.lock" in ignored and ".*.partial" in ignored


def test_the_append_only_check_names_no_path_from_the_shipped_repository():
    """Finding 12: an adopter's CI was told to fix registry/stops.yaml, a file they don't have."""
    from hall_monitor.kill_switch import AppendOnlyError, check_append_only

    stop = {"id": "stop-0001", "agent": "a", "stopped_by": "p", "stopped_at": "x", "reason": "r"}
    for head in ({"stops": []}, {"stops": "text"}):
        with pytest.raises(AppendOnlyError) as error:
            check_append_only({"stops": [stop]}, head)
        assert "registry/" not in str(error.value)


# Review 81, the governance reviewer's findings on the fixes.


def test_two_stops_made_at_once_both_take_effect(approved):
    """Reviewer finding 1: the stop ID was chosen outside the stop list's lock."""
    import threading

    barrier = threading.Barrier(6)
    made, failed = [], []

    def stop(n):
        with Governance(approved) as gov:
            barrier.wait()
            try:
                made.append(gov.stop("ticket_summary", by="own-1", reason=f"incident {n}"))
            except Exception as exc:  # noqa: BLE001 - counted, then asserted on
                failed.append(exc)

    threads = [threading.Thread(target=stop, args=(n,)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not failed and len(set(made)) == 6


def test_status_is_refused_in_a_deployment_without_an_audit_key(approved, monkeypatch):
    """Reviewer finding 2: status said ready where a run is refused with AuditKeyError."""
    # Only the audit key is missing: the rest of the deployment is taken as set up.
    monkeypatch.setattr(setup, "in_deployment", lambda: True)
    monkeypatch.delenv("HALL_MONITOR_AUDIT_KEY", raising=False)
    assert "HALL_MONITOR_AUDIT_KEY" in setup.status(approved)["ticket_summary"]


@pytest.mark.parametrize("damage", ["log", "stops"])
def test_status_reports_a_corrupt_audit_log_or_stop_list_as_refused(approved, damage):
    """Reviewer finding 3: status showed a traceback where a run refuses."""
    if damage == "log":
        approved.audit_path.write_bytes(b"not a database")
    else:
        (approved.registry_dir / "stops.yaml").write_text("stops: [{id: 1}]\n")
    assert setup.status(approved)["ticket_summary"].startswith("refused:")


def test_record_does_not_start_a_log_for_a_directory_that_has_files(approved):
    """Reviewer finding 5: deleting approvals.yaml and the log let record start a new log."""
    (approved.registry_dir / "approvals.yaml").unlink()
    approved.audit_path.unlink()
    setup.record(approved)
    assert not approved.audit_path.exists()


def test_a_restart_dated_before_the_stop_doesnt_clear_it(approved):
    """Reviewer finding 6: a restart signed for an earlier stop with the same ID, pasted back."""
    key = setup.signing_key(approved, "own-1", demo=True, key_path=None)
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        stop_id = gov.stop("ticket_summary", by="own-1", reason="x")
        setup.resume(approved, stop_id, "own-1", key)
        stops = approved.registry_dir / "stops.yaml"
        text = stops.read_text()
        stamp = re.search(r"stopped_at: '(\d{4}-\d\d-\d\d)", text).group(1)
        later = f"{int(stamp[:4]) + 1}{stamp[4:]}"  # the stop as if made a year after the restart
        stops.write_text(text.replace(f"stopped_at: '{stamp}", f"stopped_at: '{later}"))
        gov._log.close()
        gov._log = None
        approved.audit_path.unlink()
        setup.start_audit_log(approved)
        with pytest.raises(Refused) as refused:
            _run(gov)
    assert refused.value.reason == "AgentStoppedError"


# --- Week 1: a newcomer's walk through the quickstart ----------------------------------------


def test_a_live_run_with_no_model_credentials_is_refused_and_says_how_to_fix_it(
    approved, monkeypatch
):
    """Walk-through finding: with no API key, step 5's live run was refused as 'TypeError from
    the model call', which tells a newcomer nothing."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with Governance(approved) as gov:
        with pytest.raises(Refused) as refused:
            _run(gov)
        events = [e["event"] for e in gov._audit.entries("t-1")]
    assert refused.value.reason == "ModelCredentialsMissingError"
    assert "ANTHROPIC_API_KEY" in str(refused.value)
    assert "ScriptedProvider" in str(refused.value)
    assert events == ["agent_refused"]


@pytest.mark.parametrize("case", ["instructions", "data class"])
def test_with_no_model_credentials_a_governance_refusal_keeps_its_own_reason(
    approved, monkeypatch, case
):
    """Review 86, finding 1: the credentials check ran before the instructions and data-class
    checks, so with no key a changed prompt was logged as ModelCredentialsMissingError."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with Governance(approved) as gov:
        with pytest.raises(Refused) as refused:
            if case == "instructions":
                _run(gov, agent=replace(AGENT, instructions=AGENT.instructions + " Changed."))
            else:
                _run(gov, carries=("health",))
        logged = [e["payload"]["reason"] for e in gov._audit.entries("t-1")]
    assert refused.value.reason != "ModelCredentialsMissingError"
    assert logged == [refused.value.reason]


@pytest.mark.parametrize("variable", ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"])
def test_either_credential_lets_a_live_run_reach_the_model_client(approved, monkeypatch, variable):
    """Review 86, finding 5a: the check refuses only when neither credential is set."""
    import hall_monitor.agents.base as base

    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(variable, "test-not-a-real-credential")
    monkeypatch.setattr(base, "default_client", lambda: ScriptedProvider(scripted_answer))
    with Governance(approved) as gov:
        assert _run(gov).category == "access"


def test_before_action_from_the_command_line_allows_then_refuses_after_a_stop(
    approved, config_path, capsys
):
    """Walk-through finding: step 6 showed the mid-run stop with the example agent's command
    line, which fails in a newcomer's project (their agent shares its ID, not its
    instructions). `before-action` checks the newcomer's own scope."""
    with Governance(approved, provider=ScriptedProvider(scripted_answer)) as gov:
        _run(gov, scope="ticket-7")

    def check():
        return cli(
            ["--config", str(config_path), "before-action", "--scope", "ticket-7",
             "--action", "queue_ticket"]
        )  # fmt: skip

    assert check() == 0
    assert "ticket-7: queue_ticket allowed" in capsys.readouterr().out
    assert cli(["--config", str(config_path), "stop", "ticket_summary", "--by", "own-1",
                "--reason", "check"]) == 0  # fmt: skip
    assert check() == 3
    assert "REFUSED (AgentStoppedError)" in capsys.readouterr().err
