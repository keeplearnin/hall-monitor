"""The adoption interface (hall_monitor.adopt): an outside agent under governance with one
configuration file, offline. The quickstart's own steps and the demo run here, so CI runs them
on every change."""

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
    assert run("verify-audit") == 1  # no log yet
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
    config_path.write_text(CONFIG.replace("risk_tier: low", "risk_tier: medium"))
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
    config_path.write_text(CONFIG.replace("effort: low", "effort: high"))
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
