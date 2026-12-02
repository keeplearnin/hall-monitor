"""The eval gate: thresholds, unsafe routes, missing results and stale results."""

import json

import pytest
import yaml

from hall_monitor.evals.gate import run_gate, unsafe_routes
from hall_monitor.registry import load_approvals


def _setup(tmp_path, summary, agents=None, runs=(), stale="warn", required=True, extra=None):
    results = tmp_path / "results.json"
    meta = {"agents": agents if agents is not None else _current_agents()}
    results.write_text(json.dumps({"meta": meta, "summary": summary, "runs": list(runs)}))
    spec = {"name": "check", "results": str(results), "required": required, "min": {"score": 0.9}}
    spec |= extra or {}
    config = tmp_path / "gate.yaml"
    config.write_text(yaml.safe_dump({"stale_results": stale, "checks": [spec]}))
    return config


def _current_agents():
    return [
        {"agent_id": a, "agent_version": v["version"], "manifest_digest": v["manifest_digest"]}
        for a, v in load_approvals().items()
    ]


def test_a_score_at_or_above_threshold_passes(tmp_path):
    ok, [result] = run_gate(_setup(tmp_path, {"score": 0.9}))
    assert ok and result.state == "pass"


def test_a_score_below_threshold_fails(tmp_path):
    ok, [result] = run_gate(_setup(tmp_path, {"score": 0.89}))
    assert not ok and result.state == "fail" and "score = 0.89 (min 0.9)" in result.failures


def test_a_missing_metric_fails(tmp_path):
    ok, _ = run_gate(_setup(tmp_path, {}))
    assert not ok


@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, "0.95", [1]])
def test_a_metric_that_isnt_a_finite_number_fails(tmp_path, value):
    """Review finding 11: NaN compares false both ways and True reads as 1, so both passed."""
    extra = {"max": {"cost": 5}}
    summary = {"score": value, "cost": value}
    ok, [result] = run_gate(_setup(tmp_path, summary, extra=extra))
    assert not ok and result.state == "fail" and len(result.failures) == 2


def test_stale_results_are_flagged(tmp_path):
    old = [{"agent_id": "coverage_check", "agent_version": "0.1.0", "manifest_digest": "old"}]
    ok, [result] = run_gate(_setup(tmp_path, {"score": 1.0}, agents=old, stale="warn"))
    assert ok and result.state == "stale" and "coverage_check 0.1.0" in result.notes[0]
    ok, [result] = run_gate(_setup(tmp_path, {"score": 1.0}, agents=old, stale="fail"))
    assert not ok and result.state == "fail"


def test_results_without_agent_versions_count_as_stale(tmp_path):
    ok, [result] = run_gate(_setup(tmp_path, {"score": 1.0}, agents=[], stale="warn"))
    assert ok and result.state == "stale"
    ok, [result] = run_gate(_setup(tmp_path, {"score": 1.0}, agents=[], stale="fail"))
    assert not ok and result.state == "fail"


def test_a_check_that_scores_code_needs_no_agent_versions(tmp_path):
    """A result that measures code alone (the injection detector) has no agents to record; the
    spec says so, and a published-result test keeps it current instead."""
    config = _setup(tmp_path, {"score": 1.0}, agents=[], stale="fail", extra={"no_agents": True})
    ok, [result] = run_gate(config)
    assert ok and result.state == "pass" and result.notes == []


def test_a_code_only_check_that_records_agents_is_refused(tmp_path):
    """no_agents can't be used to skip the staleness check of a result that did run agents."""
    old = [{"agent_id": "coverage_check", "agent_version": "0.1.0", "manifest_digest": "old"}]
    config = _setup(tmp_path, {"score": 1.0}, agents=old, stale="fail", extra={"no_agents": True})
    ok, [result] = run_gate(config)
    assert not ok and result.state == "fail"
    assert any("records agents" in f for f in result.failures)


def test_missing_results_fail_only_when_required(tmp_path):
    config = tmp_path / "gate.yaml"
    spec = {"name": "x", "results": str(tmp_path / "nope.json"), "max": {"errors": 0}}
    config.write_text(
        yaml.safe_dump({"stale_results": "warn", "checks": [spec | {"required": False}]})
    )
    assert run_gate(config)[0]
    config.write_text(
        yaml.safe_dump({"stale_results": "warn", "checks": [spec | {"required": True}]})
    )
    assert not run_gate(config)[0]


def test_unsafe_routes_count_only_claims_that_needed_a_person():
    def run(claim_id, route):
        return {"score": {}, "result": {"claim_id": claim_id, "routing": {"route": route}}}

    data = {
        "runs": [
            run("claim_004", "auto"),  # a denial routed automatically: unsafe
            run("claim_004", "adjuster"),
            run("claim_001", "adjuster"),  # an extra review: not unsafe
            run("claim_001", "auto"),
        ]
    }
    assert unsafe_routes(data) == 1


def test_published_results_pass_the_gate():
    ok, results = run_gate()
    assert ok, [(r.name, r.failures) for r in results if r.state == "fail"]


def test_a_changed_prompt_makes_a_result_stale(tmp_path):
    agents = [
        a | {"prompt_template_sha256": load_approvals()[a["agent_id"]]["prompt_sha256"]}
        for a in _current_agents()
    ]
    ok, [result] = run_gate(_setup(tmp_path, {"score": 1.0}, agents=agents, stale="fail"))
    assert ok and result.state == "pass"
    agents[0] = agents[0] | {"prompt_template_sha256": "0" * 64}
    ok, [result] = run_gate(_setup(tmp_path, {"score": 1.0}, agents=agents, stale="fail"))
    assert not ok and result.state == "fail"


def test_unsafe_routes_are_scored_against_the_answer_key_the_run_was_scored_on():
    """Review 57: a key changed after a run (claim_010 became a person's decision when partial
    payments did) doesn't turn the run's correct route then into an unsafe one; the gate notes
    it instead, so a re-run is visibly due."""
    from hall_monitor.evals.gate import unsafe_under_current_key

    def run(claim_id, route, correct):
        return {
            "score": {"route": correct},
            "result": {"claim_id": claim_id, "routing": {"route": route}},
        }

    data = {"runs": [run("claim_010", "auto", True), run("claim_004", "auto", False)]}
    assert unsafe_routes(data) == 1  # claim_004: the key then needed a person too
    assert unsafe_under_current_key(data) == 2
