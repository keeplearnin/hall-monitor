"""The day-one drill: its published result, and that it fails when a control is switched off."""

from __future__ import annotations

import json

import pytest

from hall_monitor.evals import day_one_drill, gate
from hall_monitor.registry import load_approvals
from tests.fakes import TEST_REGISTRY_DIR

PUBLISHED = json.loads((day_one_drill.RESULTS_DIR / "results.json").read_text())
DAY_ONE_WITHOUT_EVIDENCE = {"HM-01", "HM-03", "HM-06", "HM-08", "HM-10"}


@pytest.fixture(scope="module")
def fresh():
    return day_one_drill.run()


def test_every_scenario_passes_and_covers_the_five_controls(fresh):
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
