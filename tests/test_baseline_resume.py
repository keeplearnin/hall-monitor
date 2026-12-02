"""A baseline cut short (the spend cap refusing its last runs) resumes: only the runs that
errored or never ran are re-run, and only when nothing that decides a result has changed since
(the routing code, the approved agents, the run's settings). Offline: no model is called."""

import json

from hall_monitor.claims.evals import baseline
from hall_monitor.evals.meta import git
from hall_monitor.registry import load_approvals


def _agents():
    return [
        {
            "agent_id": a,
            "manifest_digest": v["manifest_digest"],
            "prompt_template_sha256": v.get("prompt_sha256"),
        }
        for a, v in load_approvals().items()
    ]


def _previous(**meta):
    base = {
        "git_commit": git("rev-parse", "HEAD"),
        "git_dirty": False,
        "trials": 3,
        "critic": True,
        "model_routing": False,
        "path": "agentic",
        "agents": _agents(),
        "run_at": "2026-12-02 23:30 UTC",
    }
    runs = [
        {"score": {"claim_id": "claim_001", "trial": 1, "error": None}, "result": {}},
        {
            "score": {"claim_id": "claim_002", "trial": 1, "error": "spend cap reached"},
            "result": None,
        },
    ]
    return {"meta": base | meta, "summary": {}, "runs": runs}


SETTINGS = {"trials": 3, "critic": True, "model_routing": False, "path": "agentic"}


def test_only_errored_or_missing_runs_are_rerun():
    kept, todo = baseline.resume_plan(
        _previous(), [("claim_001", 1), ("claim_002", 1), ("claim_003", 1)]
    )
    assert [r["score"]["claim_id"] for r in kept] == ["claim_001"]
    assert todo == [("claim_002", 1), ("claim_003", 1)]


def test_a_run_from_this_code_and_these_agents_can_resume():
    assert baseline.why_not_resumable(_previous(), SETTINGS) is None


def test_a_run_on_a_dirty_tree_cant_resume():
    assert "uncommitted" in baseline.why_not_resumable(_previous(git_dirty=True), SETTINGS)


def test_a_run_before_the_routing_code_changed_cant_resume():
    # The live baseline before ADR 0045 split the routing rule.
    old = _previous(git_commit="0120df87b6deed45fb0cb8d1ab0e207f23d54075")
    assert "routing" in baseline.why_not_resumable(old, SETTINGS)


def test_a_run_on_other_agents_cant_resume():
    agents = _agents()
    agents[0] = agents[0] | {"manifest_digest": "0" * 64}
    assert "agents" in baseline.why_not_resumable(_previous(agents=agents), SETTINGS)


def test_a_run_with_other_settings_cant_resume():
    assert "settings" in baseline.why_not_resumable(_previous(), SETTINGS | {"critic": False})


def test_resume_refuses_before_any_model_call(tmp_path, monkeypatch, capsys):
    out = tmp_path / "out"
    out.mkdir()
    (out / baseline.TRANSCRIPTS).write_text(json.dumps(_previous(git_dirty=True)))
    monkeypatch.setattr(baseline, "default_client", lambda: (_ for _ in ()).throw(AssertionError))
    assert baseline.main(["--resume", "--out", str(out)]) == 2
    assert "can't resume" in capsys.readouterr().err
