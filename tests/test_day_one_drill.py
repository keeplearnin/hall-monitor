"""The day-one drill: its published result, and that it fails when a control is switched off."""

from __future__ import annotations

import json

import pytest

from hall_monitor.evals import day_one_drill, gate
from hall_monitor.registry import load_approvals
from tests.fakes import TEST_REGISTRY_DIR

PUBLISHED = json.loads((day_one_drill.RESULTS_DIR / "results.json").read_text())
# HM-04 for the duplicate-documents check, which no other scored run reached (review 67).
DAY_ONE_WITHOUT_EVIDENCE = {"HM-01", "HM-03", "HM-04", "HM-06", "HM-08", "HM-10"}


@pytest.fixture(scope="module")
def fresh():
    return day_one_drill.run()


def test_every_scenario_passes_and_covers_the_day_one_controls(fresh):
    assert fresh["summary"]["failed"] == 0
    assert set(fresh["summary"]["by_control"]) == DAY_ONE_WITHOUT_EVIDENCE


def test_the_published_result_is_what_a_fresh_run_gives(fresh):
    assert fresh["scenarios"] == PUBLISHED["scenarios"]
    assert fresh["summary"] == PUBLISHED["summary"]
    assert PUBLISHED["meta"]["mode"] == day_one_drill.MODE and not PUBLISHED["meta"]["git_dirty"]


def test_the_published_report_is_the_published_result():
    text = (day_one_drill.RESULTS_DIR / "report.md").read_text()
    assert day_one_drill.report(PUBLISHED) == text


def test_the_published_result_meets_the_gate():
    _, results = gate.run_gate(approvals=load_approvals(TEST_REGISTRY_DIR / "approvals.yaml"))
    [check] = [r for r in results if r.name.startswith("Day-one drill")]
    assert check.state == "pass", check.failures + check.notes


def _failed(result: dict) -> set[str]:
    return {r["control"] for r in result["scenarios"] if not r["passed"]}


# --- A drill that can't fail proves nothing: switch each control off and it must fail ---------


def test_the_drill_fails_when_verification_sees_nothing(monkeypatch):
    from hall_monitor.governance import audit

    real = audit.AuditLog.verify

    def blind_verify(self, *a, **k):
        result = real(self, *a, **k)
        return type(result)(**{**vars(result), "ok": True, "problems": []})

    monkeypatch.setattr(audit.AuditLog, "verify", blind_verify)
    assert "HM-06" in _failed(day_one_drill.run())


def test_the_drill_fails_when_redaction_is_off(monkeypatch):
    from hall_monitor.claims import screening

    monkeypatch.setattr(screening, "redact_text", lambda text, counts=None: text)
    assert "HM-10" in _failed(day_one_drill.run())


def test_the_drill_fails_when_the_gateway_ignores_scope(monkeypatch):
    from hall_monitor.tools.gateway import ToolGateway

    real = ToolGateway.call

    def no_scope(self, actor, tool, arguments, log, scope_policy=None, **k):
        return real(self, actor, tool, arguments, log, arguments.get("policy_number"), **k)

    monkeypatch.setattr(ToolGateway, "call", no_scope)
    assert "HM-03" in _failed(day_one_drill.run())


# --- Review 54 --------------------------------------------------------------------------------


def test_the_drill_fails_when_the_registry_crashes_at_load(monkeypatch):
    """A crash isn't a refusal: the HM-01 scenarios must see the claim stopped by the hall pass."""
    from hall_monitor import registry as registry_module

    real = registry_module.Registry.from_dir.__func__

    def crash(cls, path=registry_module.DEFAULT_REGISTRY_DIR):
        if path.name in ("manifest_edited", "prompt_changed", "owner_alone", "no_hall_pass"):
            raise KeyError("broken")
        return real(cls, path)

    monkeypatch.setattr(registry_module.Registry, "from_dir", classmethod(crash))
    assert "HM-01" in _failed(day_one_drill.run())


def test_the_drill_fails_when_approvals_are_not_checked(monkeypatch):
    from hall_monitor.registry import Registry

    def unchecked(self, agent_id, *, prompt_sha256=None):
        return self.get(agent_id)

    monkeypatch.setattr(Registry, "require", unchecked)
    assert "HM-01" in _failed(day_one_drill.run())


def test_the_drill_fails_when_refused_tool_calls_are_not_logged(monkeypatch):
    """The gateway scenarios read the refusal back from the audit log the pipeline wrote."""
    from hall_monitor.claims import recorder

    real = recorder.TriageRecorder.__call__

    def drop_refused(self, event, item):
        if event == "tool_call" and not item.allowed:
            return None
        return real(self, event, item)

    monkeypatch.setattr(recorder.TriageRecorder, "__call__", drop_refused)
    assert "HM-03" in _failed(day_one_drill.run())


def test_the_drill_fails_when_a_failed_step_routes_automatically(monkeypatch):
    from hall_monitor.claims import pipeline
    from hall_monitor.claims.models import Route, RoutingDecision

    monkeypatch.setattr(
        pipeline, "route_stopped", lambda *a, **k: RoutingDecision(route=Route.AUTO, reasons=[])
    )
    assert "HM-08" in _failed(day_one_drill.run())


def test_the_api_failure_scenario_is_a_real_api_error():
    row = next(r for r in PUBLISHED["scenarios"] if "API error at intake" in r["scenario"])
    assert row["observed"]["stop_kind"] == "APIConnectionError from the model call"


def test_the_drill_runs_with_the_audit_key_in_the_environment(monkeypatch):
    monkeypatch.setenv("HALL_MONITOR_AUDIT_KEY", "drill-test-key")
    assert day_one_drill.run()["summary"]["failed"] == 0


def test_the_drill_fails_when_approval_signatures_are_not_checked(monkeypatch):
    """Signed approvals: an approval its owner signed alone must not count."""
    import yaml

    from hall_monitor.governance import approval_signing

    def unchecked(registry_dir):
        raw = yaml.safe_load((registry_dir / "approvals.yaml").read_text())
        return {
            "agents": {a: approval_signing.content(e) for a, e in raw["agents"].items()},
            **{k: approval_signing.content(raw[k]) for k in approval_signing.KINDS if k in raw},
        }

    monkeypatch.setattr(approval_signing, "verified_approvals", unchecked)
    assert "HM-01" in _failed(day_one_drill.run())


def test_the_drill_fails_when_entry_macs_are_not_checked(monkeypatch):
    """Review 57: the forged-append scenario rests on the MAC check."""
    from hall_monitor.governance import audit

    monkeypatch.setattr(audit.AuditLog, "_check_macs", lambda self, problems: None)
    assert "HM-06" in _failed(day_one_drill.run())


def test_the_drill_fails_when_duplicate_documents_are_not_flagged(monkeypatch):
    """The duplicate check, scored on the workflow and its default agentic path (backlog #13):
    switched off, the drill must fail."""
    from hall_monitor.claims import pipeline

    monkeypatch.setattr(pipeline, "route_duplicate_documents", lambda routing: routing)
    assert "HM-04" in _failed(day_one_drill.run())
