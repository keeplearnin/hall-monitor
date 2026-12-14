"""The eval gate: thresholds, unsafe routes, missing results and stale results."""

import json

import pytest
import yaml

from hall_monitor.evals.gate import run_gate, unsafe_routes
from hall_monitor.registry import load_approvals


def _setup(
    tmp_path, summary, agents=None, runs=(), stale="warn", required=True, extra=None, tied=True
):
    results = tmp_path / "results.json"
    meta = {"agents": agents if agents is not None else _current_agents()}
    if tied:  # scored at this commit on a clean tree, as a published result is
        meta |= {"git_commit": _head(), "git_dirty": False}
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
    # Untied to a commit: one that named this commit would fail outright (its digests aren't
    # the ones approved here), as test_digests_the_scored_commit_never_approved_fail shows.
    ok, [result] = run_gate(_setup(tmp_path, {"score": 1.0}, agents=old, stale="warn", tied=False))
    assert ok and result.state == "stale" and "coverage_check 0.1.0" in result.notes[0]
    ok, [result] = run_gate(_setup(tmp_path, {"score": 1.0}, agents=old, stale="fail", tied=False))
    assert not ok and result.state == "fail"


def test_a_stale_result_below_its_threshold_still_fails(tmp_path):
    """Review 71: stale warns, but a stale result's thresholds still apply."""
    old = [{"agent_id": "coverage_check", "agent_version": "0.1.0", "manifest_digest": "old"}]
    ok, [result] = run_gate(_setup(tmp_path, {"score": 0.5}, agents=old, stale="warn", tied=False))
    assert not ok and result.state == "fail" and result.failures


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


# --- Architect review points 2 and 3: results tied to the commit and the routing code -------


def _head():
    import subprocess

    return subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


def _tied(tmp_path, agents=None, commit=None, dirty=False, extra=None, stale="warn"):
    config = _setup(tmp_path, {"score": 1.0}, agents=agents, stale=stale, extra=extra)
    results = tmp_path / "results.json"
    data = json.loads(results.read_text())
    data["meta"] |= {"git_commit": commit or _head(), "git_dirty": dirty}
    results.write_text(json.dumps(data))
    return config


def test_digests_that_match_the_scored_commit_pass(tmp_path):
    ok, [result] = run_gate(_tied(tmp_path))
    assert ok and result.state == "pass", result.notes + result.failures


def test_digests_the_scored_commit_never_approved_fail(tmp_path):
    """A hand-edited results.json: today's digests written onto a run at an older commit."""
    ok, [result] = run_gate(_tied(tmp_path, commit="d711df81139f4bd6b54c7062cbfc8a330e96013f"))
    assert not ok and result.state == "fail"
    assert any("approved at d711df8" in f for f in result.failures)


def test_a_commit_not_in_the_history_fails(tmp_path):
    ok, [result] = run_gate(_tied(tmp_path, commit="0" * 40))
    assert not ok and any("history" in f for f in result.failures)


def test_a_result_naming_no_commit_counts_as_stale(tmp_path):
    ok, [result] = run_gate(_setup(tmp_path, {"score": 1.0}, tied=False))
    assert result.state == "stale" and any("commit" in n for n in result.notes)


def test_a_result_scored_on_a_dirty_tree_counts_as_stale(tmp_path):
    ok, [result] = run_gate(_tied(tmp_path, dirty=True))
    assert result.state == "stale" and any("uncommitted" in n for n in result.notes)


def test_a_routing_change_makes_a_routing_check_stale(tmp_path, monkeypatch):
    from hall_monitor.evals import gate

    real = gate.code_digest
    monkeypatch.setattr(
        gate, "code_digest", lambda paths, commit=None: real(paths, commit) if commit else "x"
    )
    ok, [result] = run_gate(_tied(tmp_path, extra={"code": "routing"}))
    assert result.state == "stale" and any("routing" in n for n in result.notes)
    ok, [result] = run_gate(_tied(tmp_path))  # a check that doesn't score routing isn't touched
    assert result.state == "pass"


def test_a_check_can_fail_on_staleness_when_the_rest_warn(tmp_path):
    ok, [result] = run_gate(_tied(tmp_path, dirty=True, extra={"stale": "fail"}))
    assert not ok and result.state == "fail"


def test_stale_published_results_warn_and_never_fail_ci():
    """Decided 2026-12-14 (review 71): the worked examples' evals are paid live runs made only
    on request, so a stale result warns rather than failing CI. It still fails on its
    thresholds, and the claims baseline is still tied to the routing code."""
    config = yaml.safe_load((__import__("hall_monitor.evals.gate").evals.gate.CONFIG).read_text())
    assert config["stale_results"] == "warn"
    assert [s["name"] for s in config["checks"] if s.get("stale", "warn") != "warn"] == []
    [spec] = [s for s in config["checks"] if s["name"].startswith("Pipeline baseline")]
    assert spec.get("code") == "routing"


@pytest.mark.parametrize("ref", ["HEAD", "main", "HEAD~0", "-p"])
def test_a_result_naming_a_ref_instead_of_a_commit_sha_fails(tmp_path, ref):
    """Review 62: a ref moves with the checkout, so a result naming one would never go stale."""
    ok, [result] = run_gate(_tied(tmp_path, commit=ref, extra={"code": "routing"}))
    assert not ok and any("commit" in f for f in result.failures)


def test_a_change_to_the_claimant_name_match_stales_the_baseline():
    """Review 62: who counts as the insured decides automatic payment too."""
    from hall_monitor.evals.gate import CODE

    assert "hall_monitor/names.py" in CODE["routing"]
    assert "hall_monitor/claims/models.py" in CODE["routing"]


def test_a_change_to_either_pipeline_stales_the_baseline():
    """Both pipelines decide what the routing rule reads (the claim text, the submission date)
    and route a claim themselves when a step is missing (review 67, E9)."""
    from hall_monitor.evals.gate import CODE

    assert "hall_monitor/claims/pipeline.py" in CODE["routing"]
    assert "hall_monitor/claims/agentic.py" in CODE["routing"]


def test_a_routing_file_added_since_the_scored_commit_makes_the_check_stale(tmp_path):
    """ADR 0045 split the routing rule into new files; a result scored before they existed is
    stale, not "a commit that isn't in the history" (its commit is)."""
    from hall_monitor.evals import gate

    scored = "0120df87b6deed45fb0cb8d1ab0e207f23d54075"  # the live baseline before the split
    assert gate._git_show(scored, "hall_monitor/claims/benefits.py") is None
    ok, [result] = run_gate(_tied(tmp_path, agents=[], commit=scored, extra={"code": "routing"}))
    assert result.state == "stale", result.failures
    assert any("routing" in n for n in result.notes)


# --- Review 67: the gate checks how a result was run --------------------------------------------


def test_a_result_run_with_other_settings_fails(tmp_path):
    """A required `meta:` value the result doesn't carry (another path, the critic off)."""
    config = _tied(tmp_path, extra={"meta": {"path": "agentic", "critic": True}})
    results = tmp_path / "results.json"
    data = json.loads(results.read_text())
    data["meta"] |= {"path": "fixed", "critic": False}
    results.write_text(json.dumps(data))
    ok, [result] = run_gate(config)
    assert not ok and any("path" in f for f in result.failures)
    assert any("critic" in f for f in result.failures)


def test_a_result_missing_a_required_agent_fails(tmp_path):
    """A baseline that recorded only some agents can't go stale when the others change."""
    agents = [a for a in _current_agents() if a["agent_id"] == "intake"]
    config = _tied(tmp_path, agents=agents, extra={"agents": ["intake", "critic"]})
    ok, [result] = run_gate(config)
    assert not ok and any("critic" in f for f in result.failures)


def test_the_published_claims_baseline_and_drill_carry_their_run_requirements():
    from hall_monitor.evals.gate import ROOT

    spec = yaml.safe_load((ROOT / "evals/gate.yaml").read_text())
    by_name = {c["name"]: c for c in spec["checks"]}
    baseline = by_name["Pipeline baseline (36 claims, agentic path)"]
    assert baseline["meta"] == {"path": "agentic", "critic": True, "claims": 36, "trials": 3}
    assert {"claims_supervisor", "critic"} <= set(baseline["agents"])
    assert baseline["min"]["runs"] == 108
    assert by_name["Day-one drill, scripted"]["min"]["scenarios"] >= 18


def test_a_gate_config_with_a_key_twice_is_refused(tmp_path):
    """A second `min:` lower in a check would replace the first (review 67)."""
    config = _setup(tmp_path, {"score": 1.0})
    text = config.read_text()
    assert "  required: true\n" in text
    config.write_text(
        text.replace("  required: true\n", "  required: true\n  required: false\n", 1)
    )
    with pytest.raises(yaml.YAMLError):
        run_gate(config)
