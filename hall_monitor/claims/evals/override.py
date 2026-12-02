"""Simulated human override rate, from a saved eval run. No model calls.

    uv run python -m hall_monitor.claims.evals.override evals/results/hardened-critic

The simulated adjuster decides every claim the routing rule sends to a person exactly as the
answer key does. An override is a routed claim where that decision differs from the AI's
recommendation (next step, or payout on a payment). A routed run with no AI recommendation (code
filled in "request information" because none was current) is counted apart, not as an override.
Also counted: AI errors on claims routed automatically, which no person saw. Real adjusters
disagree with the answer key and with each other, so this is a lower bound on the work the gate
creates, not a forecast.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from hall_monitor.claims.agentic import NO_RECOMMENDATION
from hall_monitor.claims.data import load_ground_truth
from hall_monitor.claims.models import NextStep, Route


def ai_matches_key(result: dict, truth) -> bool:
    if result["recommendation"]["next_step"] != truth.next_step.value:
        return False
    if truth.next_step is NextStep.PAY:
        coverage = result["coverage"]
        return (
            coverage is not None
            and abs(coverage["covered_amount"] - truth.coverage.covered_amount) <= 1.0
        )
    return True


def _placeholder(result: dict) -> bool:
    """Code's stand-in when no current recommendation exists, not the AI's answer: a run that
    stopped (code writes "request information" with the stop reason) or one the supervisor
    handed off before a recommendation was current."""
    return bool(result.get("stopped_reason")) or result["recommendation"].get("reasons") == [
        NO_RECOMMENDATION
    ]


def simulate(run_dir: Path) -> dict:
    """From the run's full transcripts (transcripts.json, kept outside git), or from an older
    results.json that holds them."""
    transcripts = run_dir / "transcripts.json"
    data = json.loads(
        (transcripts if transcripts.exists() else run_dir / "results.json").read_text()
    )
    if any("result" not in run for run in data["runs"]):
        # Published route rows only (a fresh clone): the transcripts stay outside git.
        raise ValueError(
            f"{run_dir}: the simulation needs the run's transcripts ({transcripts.name}), "
            "which are kept outside git"
        )
    routed = overrides = auto = auto_errors = no_ai = 0
    examples: list[str] = []
    for run in data["runs"]:
        result = run["result"]
        if result is None or run["score"]["error"]:
            continue
        truth = load_ground_truth(result["claim_id"])
        correct = ai_matches_key(result, truth)
        if result["routing"]["route"] == Route.ADJUSTER.value:
            routed += 1
            if _placeholder(result):
                no_ai += 1  # the adjuster decides from scratch: nothing of the AI's to override
            elif not correct:
                overrides += 1
                examples.append(
                    f"{result['claim_id']} trial {run['score']['trial']}: AI "
                    f"{result['recommendation']['next_step']}, adjuster {truth.next_step.value}"
                )
        else:
            auto += 1
            auto_errors += not correct
    return {
        "run": run_dir.name,
        "git_commit": data["meta"]["git_commit"],
        "routed_to_adjuster": routed,
        "overrides": overrides,
        # Routed runs where code, not the AI, filled in the recommendation (no current one).
        "no_ai_recommendation": no_ai,
        # Of the routed runs that carried an AI recommendation.
        "human_override_rate": overrides / (routed - no_ai) if routed > no_ai else None,
        "routed_automatically": auto,
        "unreviewed_ai_errors": auto_errors,
        "override_examples": examples,
    }


def main(argv: list[str] | None = None) -> int:
    run_dir = Path((argv or sys.argv[1:])[0])
    summary = simulate(run_dir)
    (run_dir / "override.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
