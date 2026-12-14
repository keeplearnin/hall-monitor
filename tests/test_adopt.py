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


def test_the_quickstart_shows_the_example_configuration_as_shipped():
    page = (ROOT / "docs" / "adoption" / "quickstart.md").read_text()
    blocks = re.findall(r"```yaml\n(.*?)```", page, re.S)
    assert CONFIG in blocks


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
