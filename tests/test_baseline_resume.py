"""A baseline cut short (the spend cap refusing its last runs) resumes: only the runs that
errored or never ran are re-run, and only when nothing that decides a result has changed since
(the routing code, the approved agents, the run's settings). Offline: no model is called."""

import json

import pytest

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
        "claims": 36,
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


REAL_GIT = {
    "test_a_run_before_the_routing_code_changed_cant_resume",
    "test_a_git_diff_that_fails_cant_resume",
}


@pytest.fixture(autouse=True)
def _unchanged_tree(request, monkeypatch):
    """Whether the code changed since a commit depends on the working tree; tests not about
    that see an unchanged one."""
    if request.node.originalname not in REAL_GIT:
        monkeypatch.setattr(baseline, "_changed_since", lambda commit: [])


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
    assert "changed since" in baseline.why_not_resumable(old, SETTINGS)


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


# --- Review 66 ---------------------------------------------------------------------------------


def test_a_run_scored_on_other_scoring_code_or_answer_keys_cant_resume(monkeypatch):
    """Not only the routing files: any change under hall_monitor/, data/ or registry/ since
    the earlier sitting (the harness itself aside) refuses, so scores aren't mixed."""
    monkeypatch.setattr(baseline, "_changed_since", lambda commit: ["data/synthetic/x.json"])
    assert "changed since" in baseline.why_not_resumable(_previous(), SETTINGS)


def test_a_run_from_a_commit_off_this_branch_cant_resume():
    assert baseline.why_not_resumable(_previous(git_commit="0" * 40), SETTINGS)


def test_a_run_on_another_claim_set_cant_resume():
    assert "settings" in baseline.why_not_resumable(_previous(claims=12), SETTINGS | {"claims": 36})


def test_resume_refuses_duplicates_unknown_claims_and_resultless_runs():
    import pytest

    jobs = [("claim_001", 1), ("claim_002", 1)]
    for runs in (
        [_previous()["runs"][0]] * 2,  # the same (claim, trial) twice
        [{"score": {"claim_id": "claim_999", "trial": 1, "error": None}, "result": {}}],
        [{"score": {"claim_id": "claim_001", "trial": 1, "error": None}, "result": None}],
    ):
        with pytest.raises(ValueError):
            baseline.resume_plan({"runs": runs}, jobs)


def test_resume_refuses_transcripts_that_dont_match_the_published_hash(tmp_path, capsys):
    out = tmp_path / "out"
    out.mkdir()
    (out / baseline.TRANSCRIPTS).write_text(json.dumps(_previous()))
    (out / "results.json").write_text(json.dumps({"meta": {"transcripts": {"sha256": "0" * 64}}}))
    assert baseline.main(["--resume", "--out", str(out)]) == 2
    assert "don't match" in capsys.readouterr().err


def test_resume_merges_kept_and_rerun_runs_into_one_summary(tmp_path, monkeypatch):
    """End to end with no model: the kept runs and the re-run ones make one result, in job
    order, with both sittings named and the earlier transcripts backed up."""
    from hall_monitor.claims.data import iter_claims, load_ground_truth
    from hall_monitor.claims.evals import scoring
    from tests.test_scoring import result_from_truth

    claims = [c.claim_id for c in iter_claims()]

    def fake_run(claim, trial, context):
        result = result_from_truth(claim.claim_id)
        truth = load_ground_truth(claim.claim_id)
        score = scoring.score_run(
            result, truth, claim, context["wording"], trial=trial, cost_usd=0.0
        )
        return score, result

    monkeypatch.setattr(baseline, "run_one", fake_run)
    monkeypatch.setattr(baseline, "default_client", lambda: None)
    monkeypatch.setattr(baseline, "SpendLedger", lambda: None)
    out = tmp_path / "out"
    assert baseline.main(["--trials", "1", "--out", str(out)]) == 0
    first = json.loads((out / baseline.TRANSCRIPTS).read_text())
    first["runs"][1]["score"]["error"] = "spend cap reached"
    first["runs"][1]["result"] = None
    first["meta"] |= {"git_dirty": False}
    text = json.dumps(first)
    (out / baseline.TRANSCRIPTS).write_text(text)
    import hashlib

    published = json.loads((out / "results.json").read_text())
    published["meta"]["transcripts"]["sha256"] = hashlib.sha256(text.encode()).hexdigest()
    (out / "results.json").write_text(json.dumps(published))
    monkeypatch.setattr(baseline, "_changed_since", lambda commit: [])
    assert baseline.main(["--resume", "--trials", "1", "--out", str(out)]) == 0
    merged = json.loads((out / "results.json").read_text())
    assert [r["score"]["claim_id"] for r in merged["runs"]] == claims
    assert merged["summary"]["errors"] == 0 and merged["summary"]["runs"] == len(claims)
    assert merged["meta"]["resumed"]["runs_rerun"] == 1
    assert list(out.glob("transcripts.*.json"))  # the earlier sitting's file, kept


def test_a_git_diff_that_fails_cant_resume(monkeypatch):
    """A failed `git diff` prints nothing; that must read as "can't say", not "unchanged"."""
    import subprocess

    real = subprocess.run

    def failing(args, *a, **k):
        if args[:2] == ["git", "diff"]:
            return subprocess.CompletedProcess(args, 128, "", "fatal")
        return real(args, *a, **k)

    monkeypatch.setattr(subprocess, "run", failing)
    assert "changed since" in baseline.why_not_resumable(_previous(), SETTINGS)
