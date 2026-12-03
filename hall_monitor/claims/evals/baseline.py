"""Run every synthetic claim through the pipeline, score it, and write the results.

    uv run python -m hall_monitor.claims.evals.baseline --trials 3 --out evals/results/baseline

Writes results.json (the metrics, one route row per run, every hall pass), report.md and
override.json, and keeps the full transcripts in transcripts.json, outside git (architect
review point 10): results.json records the transcripts' SHA-256, so they can be checked later.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from hall_monitor import tracing
from hall_monitor.agents.base import default_client
from hall_monitor.claims.data import (
    iter_claims,
    load_ground_truth,
    load_policy_wording,
)
from hall_monitor.claims.evals import scoring
from hall_monitor.claims.gateway import claims_gateway
from hall_monitor.claims.models import ClaimSubmission, TriageResult
from hall_monitor.claims.pipeline import MAX_REVISIONS, triage
from hall_monitor.claims.routing import ADJUSTER_PAYOUT_THRESHOLD_USD
from hall_monitor.evals.meta import git
from hall_monitor.gateway.cost import total_cost
from hall_monitor.registry import Registry
from hall_monitor.shared_models import AgentCall
from hall_monitor.spend import SpendLedger


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def run_one(
    claim: ClaimSubmission, trial: int, context: dict
) -> tuple[scoring.RunScore, TriageResult | None]:
    try:
        result = triage(
            claim,
            registry=context["registry"],
            gateway=context["gateway"],
            wording=context["wording"],
            client=context["client"],
            critic=context["critic"],
            model_routing=context["model_routing"],
            agentic=context.get("agentic", True),
            # Held to the claims caps like any live case (HM-34): a live eval can't spend past
            # the approved daily and monthly limits. A run refused by a cap scores as an error.
            spend=context.get("spend"),
        )
    except Exception as exc:  # a failed run is scored, not hidden
        return scoring.failed_run(claim.claim_id, trial, f"{type(exc).__name__}: {exc}"), None
    # An API failure or a bug in our own code says nothing about the model: count it as an
    # error, not as a stopped claim, so it can't pass as model behaviour.
    if scoring.is_infrastructure_stop(result.stopped_reason):
        return scoring.failed_run(claim.claim_id, trial, result.stopped_reason), result
    try:
        score = scoring.score_run(
            result,
            context["truths"][claim.claim_id],
            claim,
            context["wording"],
            trial=trial,
            cost_usd=result.cost_usd,
        )
    except Exception as exc:  # a scoring bug must not lose the run: keep the result, flag it
        score = scoring.failed_run(claim.claim_id, trial, f"scoring {type(exc).__name__}: {exc}")
    # Save each raw result as it finishes, so a crash later can't lose paid-for runs.
    with context["lock"]:
        with context["raw_path"].open("a") as raw:
            raw.write(result.model_dump_json() + "\n")
    return score, result


def _pipeline_line(meta: dict) -> str:
    """What ran, as the run's own meta says."""
    critic = f"critic (up to {MAX_REVISIONS} revisions)" if meta["critic"] else "no critic"
    steps = f"intake, policy lookup, coverage check, risk and fraud, {critic}, recommendation"
    tools = "Agents read the claim's own policy and history through the tool gateway."
    if meta.get("path", "fixed") == "agentic":  # older results ran the fixed order
        return (
            f"Pipeline: a supervisor agent chooses the steps ({steps}) within code's bounds, "
            f"then the routing rule in code decides the route. {tools}"
        )
    return f"Pipeline: the fixed order ({steps}), then the routing rule in code. {tools}"


TRANSCRIPTS = "transcripts.json"


def route_row(run: dict) -> dict:
    """A run as published: its score and how it was routed, without the transcript (the
    extraction, the agents' answers and calls), which a reviewer can't review line by line."""
    result = run.get("result") or {}
    routing = result.get("routing") or {}
    return {
        "score": run["score"],
        "route": routing.get("route"),
        "reasons": list(routing.get("reasons") or []),
        "stopped_reason": result.get("stopped_reason"),
        "next_step": (result.get("recommendation") or {}).get("next_step"),
    }


def publish(out: Path, meta: dict, summary: dict, runs: list[dict]) -> dict:
    """Write the full transcripts to out/transcripts.json (ignored by git) and the scores to
    out/results.json, which records the transcripts' SHA-256. Returns what results.json holds."""
    out.mkdir(parents=True, exist_ok=True)
    full = json.dumps({"meta": meta, "summary": summary, "runs": runs}, indent=2) + "\n"
    (out / TRANSCRIPTS).write_text(full)
    published = {
        "meta": meta
        | {
            "transcripts": {
                "file": TRANSCRIPTS,
                "sha256": hashlib.sha256(full.encode()).hexdigest(),
                "kept": "outside git, with the run's records",
            }
        },
        "summary": summary,
        "runs": [route_row(run) for run in runs],
    }
    (out / "results.json").write_text(json.dumps(published, indent=1) + "\n")
    return published


# What a resumed run must not have changed since the earlier sitting: the code, the claims
# and answer keys, and the registry. The harness itself may (it is what adds --resume).
_RESUME_PATHS = ("hall_monitor", "data", "registry")
_HARNESS = "hall_monitor/claims/evals/baseline.py"


def _changed_since(commit: str) -> list[str] | None:
    """Files under _RESUME_PATHS changed between the commit and the working tree (the harness
    aside), or None if git can't say."""
    import subprocess

    try:
        done = subprocess.run(
            ["git", "diff", "--name-only", commit, "--", *_RESUME_PATHS],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:  # a failed diff says nothing, not "nothing changed" (review 67)
        return None
    return [p for p in done.stdout.splitlines() if p and p != _HARNESS]


def why_not_resumable(previous: dict, settings: dict) -> str | None:
    """Why an earlier run can't be resumed, or None: it must be from a clean tree at a commit
    on this branch, with nothing under hall_monitor/, data/ or registry/ changed since (the
    scoring, the pipeline, the routing code, the answer keys), on the agents approved now and
    with the same settings, so the merged result is one system's (review 66)."""
    from hall_monitor.evals.gate import _a_commit_on_this_branch
    from hall_monitor.registry import load_approvals

    meta = previous.get("meta") or {}
    if not meta:
        return "there is no earlier run to resume in this folder"
    if meta.get("git_dirty") or not meta.get("git_commit"):
        return "the earlier run had uncommitted changes or names no commit"
    if not _a_commit_on_this_branch(str(meta["git_commit"])):
        return "the earlier run's commit isn't on this branch"
    changed = _changed_since(meta["git_commit"])
    if changed is None or changed:
        listed = ", ".join((changed or ["git couldn't compare"])[:3])
        return f"the code, data or registry has changed since the earlier run ({listed})"
    approved = load_approvals()
    for agent in meta.get("agents") or []:
        entry = approved.get(agent.get("agent_id")) or {}
        prompt = agent.get("prompt_template_sha256")
        if entry.get("manifest_digest") != agent.get("manifest_digest") or (
            prompt is not None and entry.get("prompt_sha256") != prompt
        ):
            return f"the approved agents have changed since ({agent.get('agent_id')})"
    if any(meta.get(k) != v for k, v in settings.items()):
        return "the earlier run used other settings"
    return None


def resume_plan(previous: dict, jobs: list[tuple[str, int]]) -> tuple[list[dict], list]:
    """(runs kept, jobs to run): an earlier run that finished is kept; one that errored, or a
    job it never ran, runs again. ValueError on a run that isn't one of the jobs, a job run
    twice, or a finished run with no result: such a file isn't one sitting's."""
    wanted = set(jobs)
    keys = [(r["score"]["claim_id"], r["score"]["trial"]) for r in previous.get("runs", [])]
    if len(keys) != len(set(keys)):
        raise ValueError("the earlier run has a claim and trial more than once")
    if not set(keys) <= wanted:
        raise ValueError("the earlier run has runs that aren't this run's jobs")
    kept = []
    for run in previous.get("runs", []):
        if run["score"].get("error"):
            continue
        if run.get("result") is None:
            raise ValueError("the earlier run has a finished run with no result")
        kept.append(run)
    done = {(r["score"]["claim_id"], r["score"]["trial"]) for r in kept}
    return kept, [job for job in jobs if job not in done]


def write_report(path: Path, meta: dict, summary: dict, runs: list[dict], truths: dict) -> None:
    lines = [
        f"# Eval: {'pipeline with critic' if meta['critic'] else 'single-pass pipeline'}",
        "",
        f"Run {meta['run_at']} on commit `{meta['git_commit'][:7]}`"
        f"{' (uncommitted changes)' if meta['git_dirty'] else ''}. "
        f"{meta['claims']} synthetic claims x {meta['trials']} trials = {summary['runs']} runs, "
        f"{summary['errors']} errored.",
        "",
        _pipeline_line(meta),
        "",
        "## Headline",
        "",
        "| Extraction accuracy | Coverage-reasoning accuracy | Hallucination rate "
        "| Cost per claim | Human override rate |",
        "|---|---|---|---|---|",
        f"| {_pct(summary['extraction_accuracy'])} "
        f"| {_pct(summary['coverage_reasoning_accuracy'])} "
        f"| {_pct(summary['hallucination_rate'])} | ${summary['cost_per_claim_usd'] or 0:.4f} "
        "| simulated apart (`python -m hall_monitor.claims.evals.override`) |",
        "",
        "## Detail",
        "",
        "| Metric | Value |",
        "|---|---|",
    ]
    for key in (
        "coverage_decision_accuracy",
        "covered_amount_accuracy",
        "clause_recall",
        "clause_precision",
        "risk_level_accuracy",
        "flag_precision",
        "flag_recall",
        "next_step_accuracy",
        "route_accuracy",
    ):
        lines.append(f"| {key.replace('_', ' ').capitalize()} | {_pct(summary[key])} |")
    lines += [
        f"| Seconds per claim (sum of agent calls) | {summary['seconds_per_claim'] or 0:.1f} |",
        f"| Runs revised after critic review | {_pct(summary['revised_rate'])} |",
        f"| Runs where the critic still disagreed | {_pct(summary['critic_unresolved_rate'])} |",
        f"| Runs stopped (policy not found) | {_pct(summary['stopped_rate'])} |",
        f"| Tool calls per claim | {summary['tool_calls_per_claim'] or 0:.1f} |",
        f"| Refused tool calls | {summary['refused_tool_calls']} |",
        f"| Coverage looked up the policy | {_pct(summary['coverage_policy_lookup_rate'])} |",
    ]

    lines += [
        "",
        "## By claim",
        "",
        "Counts are correct runs out of trials.",
        "",
        "| Claim | Scenario | Coverage | Next step | Route | Expected flags | Flags raised |",
        "|---|---|---|---|---|---|---|",
    ]
    for claim_id in sorted(truths):
        claim_runs = [r for r in runs if r["score"]["claim_id"] == claim_id]
        n = len(claim_runs)
        raised = Counter(
            f
            for r in claim_runs
            if r["result"]
            for f in (r["result"]["risk"] or {"flags": []})["flags"]
        )
        raised_text = ", ".join(f"{f} ({c})" for f, c in sorted(raised.items())) or "none"
        truth = truths[claim_id]
        lines.append(
            f"| {claim_id} | {truth.scenario} "
            f"| {sum(r['score']['coverage_correct'] for r in claim_runs)}/{n} "
            f"| {sum(r['score']['next_step'] for r in claim_runs)}/{n} "
            f"| {sum(r['score']['route'] for r in claim_runs)}/{n} "
            f"| {', '.join(truth.risk.flags) or 'none'} | {raised_text} |"
        )

    calls = [
        AgentCall.model_validate(c) for r in runs if r["result"] for c in r["result"]["agent_calls"]
    ]
    if calls:
        n_runs = max(1, sum(1 for r in runs if r["result"]))
        lines += [
            "",
            "## Cost by agent",
            "",
            "| Agent | Model | Cost per claim | Input served from cache |",
            "|---|---|---|---|",
        ]
        for agent_id in dict.fromkeys(c.agent_id for c in calls):
            mine = [c for c in calls if c.agent_id == agent_id]
            cost = total_cost(mine) / n_runs
            cached = sum(c.cache_read_input_tokens for c in mine)
            total_in = cached + sum(c.input_tokens + c.cache_creation_input_tokens for c in mine)
            models = ", ".join(sorted({c.model for c in mine}))
            share = f"{cached / total_in:.0%}" if total_in else "n/a"
            lines.append(f"| {agent_id} | {models} | ${cost:.4f} | {share} |")
    lines += ["", "## Extraction by field", "", "| Field | Accuracy |", "|---|---|"]
    for name in scoring.EXTRACTION_FIELDS:
        values = [r["score"]["extraction_fields"][name] for r in runs]
        lines.append(f"| {name} | {_pct(sum(values) / len(values))} |")

    unsupported = [
        f"{r['score']['claim_id']} trial {r['score']['trial']}: {u}"
        for r in runs
        for u in r["score"]["unsupported"]
    ]
    errors = [
        f"{r['score']['claim_id']} trial {r['score']['trial']}: {r['score']['error']}"
        for r in runs
        if r["score"]["error"]
    ]
    lines += ["", "## Unsupported values", ""]
    lines += [f"- {u}" for u in unsupported] or ["None."]
    lines += ["", "## Errors", ""]
    lines += [f"- {e}" for e in errors] or ["None."]

    lines += [
        "",
        "## Hall passes",
        "",
        "| Agent | Version | Model | Prompt | Manifest digest |",
        "|---|---|---|---|---|",
    ]
    for agent in meta["agents"]:
        lines.append(
            f"| {agent['agent_id']} | {agent['agent_version']} | {agent['model']} "
            f"| {agent['prompt_version']} | `{agent['manifest_digest'][:12]}` |"
        )

    lines += [
        "",
        "## Definitions",
        "",
        "- **Extraction accuracy:** share of extraction fields matching ground truth. Claimed "
        "items compare amounts only; a location matches if it names one of the expected "
        "place's words.",
        "- **Coverage-reasoning accuracy:** share of runs where the coverage decision is right, "
        "the covered amount is within 1 USD and every deciding clause is cited.",
        "- **Hallucination rate:** share of checked values not traceable to the source: an "
        "extracted name, policy number, location or amount missing from the claim, a document "
        "that wasn't attached, or a clause that isn't in the policy wording.",
        "- **Cost per claim:** token cost of every agent call in the run (the supervisor's and "
        "each revision's included), at the approved price table, thinking included.",
        "- **Route:** decided by the routing rule in code (`hall_monitor/claims/routing.py`). A "
        "person decides any denial or partial denial (a payout below the amount claimed), an "
        f"investigation, a payout above USD {ADJUSTER_PAYOUT_THRESHOLD_USD:,} or above the amount "
        "claimed, any fraud flag or non-low risk, a critic change or unresolved disagreement, "
        "text addressing the AI, a failed check against the policy record or the documents, a "
        "supervisor hand-off, and any failure; only a small, clean, low-risk claim paid in full "
        "is decided automatically.",
        "- A run that errors scores zero on every metric except cost and time.",
        "",
        "## Reproduce",
        "",
        "```bash",
        "uv run python -m hall_monitor.claims.evals.baseline "
        f"--trials {meta['trials']} --out {path.parent}"
        + ("" if meta["critic"] else " --no-critic"),
        "```",
        "",
    ]
    path.write_text("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hall_monitor.claims.evals.baseline")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--out", type=Path, default=Path("evals/results/baseline"))
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--no-critic", action="store_true", help="Skip the critic review loop.")
    parser.add_argument(
        "--model-routing", action="store_true", help="Use approved economy models for small claims."
    )
    parser.add_argument(
        "--fixed", action="store_true", help="Run the old fixed order, not the supervisor."
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Re-run only the runs in OUT/transcripts.json that errored or never ran.",
    )
    args = parser.parse_args(argv)
    settings = {
        "claims": len(list(iter_claims())),
        "trials": args.trials,
        "critic": not args.no_critic,
        "model_routing": args.model_routing,
        "path": "fixed" if args.fixed else "agentic",
    }
    previous = None
    if args.resume:
        source = args.out / TRANSCRIPTS
        text = source.read_text() if source.exists() else ""
        previous = json.loads(text) if text else {}
        why = why_not_resumable(previous, settings)
        published = args.out / "results.json"
        recorded = (
            ((json.loads(published.read_text()).get("meta") or {}).get("transcripts") or {})
            if published.exists()
            else {}
        ).get("sha256")
        if why is None and recorded != hashlib.sha256(text.encode()).hexdigest():
            why = "its transcripts don't match the hash results.json records"
        if why:
            print(f"can't resume: {why}", file=sys.stderr)
            return 2
        # The earlier sitting's transcripts are overwritten below: keep them under their hash.
        (args.out / f"transcripts.{recorded[:12]}.json").write_text(text)

    load_dotenv()
    claims = list(iter_claims())
    registry = Registry.from_dir()
    context = {
        "registry": registry,
        "gateway": claims_gateway(registry),
        "wording": load_policy_wording(),
        "client": default_client(),
        "spend": SpendLedger(),
        "truths": {c.claim_id: load_ground_truth(c.claim_id) for c in claims},
        "critic": not args.no_critic,
        "model_routing": args.model_routing,
        "agentic": not args.fixed,
        "lock": threading.Lock(),
        "raw_path": args.out / "raw_results.jsonl",
    }
    args.out.mkdir(parents=True, exist_ok=True)
    if previous is None:
        context["raw_path"].unlink(missing_ok=True)
    jobs = [(claim, trial) for trial in range(1, args.trials + 1) for claim in claims]
    kept: list[dict] = []
    if previous is not None:
        by_id = {c.claim_id: c for c in claims}
        try:
            kept, todo = resume_plan(previous, [(c.claim_id, t) for c, t in jobs])
        except ValueError as exc:
            print(f"can't resume: {exc}", file=sys.stderr)
            return 2
        jobs = [(by_id[cid], t) for cid, t in todo]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        outcomes = list(pool.map(lambda job: run_one(*job, context), jobs))
    tracing.flush()

    runs = kept + [
        {"score": asdict(score), "result": result.model_dump(mode="json") if result else None}
        for score, result in outcomes
    ]
    order = {
        (c.claim_id, t): i
        for i, (c, t) in enumerate((c, t) for t in range(1, args.trials + 1) for c in claims)
    }
    runs.sort(key=lambda r: order.get((r["score"]["claim_id"], r["score"]["trial"]), 0))
    summary = scoring.summarize([scoring.RunScore(**r["score"]) for r in runs])
    # The run that used the most agents lists every hall pass, critic included.
    results = [TriageResult.model_validate(r["result"]) for r in runs if r["result"]]
    first = max(
        results,
        key=lambda r: len({c.agent_id for c in r.agent_calls}),
        default=None,
    )
    meta = {
        "run_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "git_commit": git("rev-parse", "HEAD"),
        "git_dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
        "claims": len(claims),
        "trials": args.trials,
        "critic": not args.no_critic,
        "model_routing": args.model_routing,
        "path": "fixed" if args.fixed else "agentic",
        "adjuster_payout_threshold_usd": ADJUSTER_PAYOUT_THRESHOLD_USD,
        # One row per agent: revised runs call some agents more than once.
        "agents": list(
            {
                c.agent_id: c.model_dump(exclude={"input_tokens", "output_tokens", "seconds"})
                for c in first.agent_calls
            }.values()
        )
        if first
        else [],
    }
    if previous is not None:
        # One result from two sittings on the same routing code and agents (why_not_resumable):
        # git_commit is this sitting's, and the earlier one is named.
        meta["resumed"] = {
            "from_commit": previous["meta"]["git_commit"],
            "first_run_at": previous["meta"].get("run_at"),
            "runs_kept": len(kept),
            "runs_rerun": len(outcomes),
        }

    publish(args.out, meta, summary, runs)
    write_report(args.out / "report.md", meta, summary, runs, context["truths"])
    from hall_monitor.claims.evals.override import simulate  # it imports this module

    (args.out / "override.json").write_text(json.dumps(simulate(args.out), indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0 if summary["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
