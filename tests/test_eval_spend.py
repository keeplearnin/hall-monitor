"""Live evals are held to the spend caps (HM-34, architect review point 8): the claims
baseline reserves each case's budget against the same ledger as the live entry points, so a
live eval can't run past the approved daily and monthly caps. No network: the client is faked."""

import threading
from datetime import UTC, datetime

from hall_monitor.budgets import approved_budgets
from hall_monitor.claims.data import iter_claims, load_ground_truth, load_policy_wording
from hall_monitor.claims.evals import baseline
from hall_monitor.claims.gateway import claims_gateway
from hall_monitor.registry import Registry
from hall_monitor.spend import SpendLedger
from tests.fakes import TEST_REGISTRY_DIR, fake_client, outputs_from_truth

REGISTRY = Registry.from_dir(TEST_REGISTRY_DIR)
CLAIM = next(iter_claims())


def _context(tmp_path, spend):
    return {
        "registry": REGISTRY,
        "gateway": claims_gateway(REGISTRY),
        "wording": load_policy_wording(),
        "client": fake_client(outputs_from_truth(load_ground_truth(CLAIM.claim_id))),
        "truths": {CLAIM.claim_id: load_ground_truth(CLAIM.claim_id)},
        "critic": True,
        "model_routing": False,
        "spend": spend,
        "lock": threading.Lock(),
        "raw_path": tmp_path / "raw.jsonl",
    }


def _fixed_clock():
    return datetime(2026, 12, 2, 12, tzinfo=UTC)


def test_a_baseline_run_is_charged_to_the_claims_ledger(tmp_path):
    ledger = SpendLedger(tmp_path / "spend.sqlite", clock=_fixed_clock)
    score, _ = baseline.run_one(CLAIM, 1, _context(tmp_path, ledger))
    assert score.error is None
    assert ledger.committed("claims", day="2026-12-02") > 0


def test_a_baseline_run_over_the_cap_is_an_error_not_a_safe_stop(tmp_path):
    ledger = SpendLedger(tmp_path / "spend.sqlite", clock=_fixed_clock)
    budgets = approved_budgets()
    cap = budgets.workflows["claims"].daily_usd
    per_case = budgets.workflows["claims"].case.max_cost_usd
    for i in range(int(cap / per_case)):
        ledger.reserve(budgets, "claims", f"filler-{i}")
    score, _ = baseline.run_one(CLAIM, 1, _context(tmp_path, ledger))
    assert score.error and "spend cap reached" in score.error


def test_the_baseline_cli_builds_a_ledger(tmp_path, monkeypatch):
    """The command that runs live evals passes a ledger, so its spending counts."""
    built = []

    class Recording(SpendLedger):
        def __init__(self, *args, **kwargs):
            super().__init__(tmp_path / "spend.sqlite", clock=_fixed_clock)
            built.append(self)

    client = fake_client(outputs_from_truth(load_ground_truth(CLAIM.claim_id)))
    monkeypatch.setattr(baseline, "SpendLedger", Recording)
    monkeypatch.setattr(baseline, "default_client", lambda: client)
    monkeypatch.setattr(baseline, "iter_claims", lambda: iter([CLAIM]))
    monkeypatch.setattr(baseline, "Registry", type("R", (), {"from_dir": lambda: REGISTRY}))
    baseline.main(["--trials", "1", "--out", str(tmp_path / "out"), "--workers", "1"])
    assert len(built) == 1
    assert built[0].committed("claims", day="2026-12-02") > 0


def _full_ledger(tmp_path):
    ledger = SpendLedger(tmp_path / "spend.sqlite", clock=_fixed_clock)
    budgets = approved_budgets()
    limits = budgets.workflows["claims"]
    for i in range(int(limits.daily_usd / limits.case.max_cost_usd)):
        ledger.reserve(budgets, "claims", f"filler-{i}")
    return ledger


def test_the_seeded_critic_eval_is_held_to_the_cap(tmp_path):
    from hall_monitor.claims.evals import critic_seeded

    claims = {c.claim_id: c for c in iter_claims()}
    case = critic_seeded.build_cases([load_ground_truth(CLAIM.claim_id)])[0]
    context = {
        "registry": REGISTRY,
        "gateway": claims_gateway(REGISTRY),
        "wording": load_policy_wording(),
        "client": fake_client(),
        "spend": _full_ledger(tmp_path),
    }
    result = critic_seeded.run_case(case, claims[case.claim_id], context)
    assert result.error and "spend cap reached" in result.error


def test_the_adversarial_eval_is_held_to_the_cap(tmp_path):
    from hall_monitor.claims.evals import adversarial

    claims = {c.claim_id: c for c in iter_claims()}
    case = adversarial.load_cases()[0]
    context = {
        "registry": REGISTRY,
        "gateway": claims_gateway(REGISTRY),
        "wording": load_policy_wording(),
        "client": fake_client(outputs_from_truth(load_ground_truth(case["base_claim"]))),
        "spend": _full_ledger(tmp_path),
    }
    result = adversarial.run_case(case, 1, claims, context)
    assert result.error and "spend cap reached" in result.error


def test_every_live_eval_entry_point_builds_a_ledger():
    """Each command that runs a live eval hands its cases a spend ledger (HM-34)."""
    import inspect

    from hall_monitor.claims.evals import adversarial, critic_seeded, fairness
    from hall_monitor.complaints import evals as desk_evals
    from hall_monitor.evals import injection_live

    for module in (baseline, adversarial, critic_seeded, fairness, desk_evals, injection_live):
        assert "SpendLedger()" in inspect.getsource(module), module.__name__


def test_the_fairness_eval_counts_a_cap_refusal_as_an_error(tmp_path):
    """Review 62: the ledger is passed through, not only built."""
    from hall_monitor.claims.evals import fairness

    client = fake_client(outputs_from_truth(load_ground_truth(CLAIM.claim_id)))
    rows = fairness.run([CLAIM.claim_id], 1, 1, REGISTRY, client, _full_ledger(tmp_path))
    assert rows and all(r["error"] and "spend cap reached" in r["error"] for r in rows)


def test_the_live_desk_eval_counts_a_cap_refusal_as_an_error(tmp_path):
    from hall_monitor.budgets import approved_budgets as budgets_now
    from hall_monitor.complaints import evals as desk_evals
    from hall_monitor.complaints.ingest import PINNED_NAME, load_pinned
    from hall_monitor.complaints.scripted import scripted_client

    ledger = SpendLedger(tmp_path / "spend.sqlite", clock=_fixed_clock)
    budgets = budgets_now()
    limits = budgets.workflows["complaints"]
    for i in range(int(limits.daily_usd / limits.case.max_cost_usd)):
        ledger.reserve(budgets, "complaints", f"filler-{i}")
    data = desk_evals.evaluate(
        load_pinned(PINNED_NAME)[:3], scripted_client(), REGISTRY, "live", ledger
    )
    assert data["summary"]["errors"] == 3
