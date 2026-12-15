"""Eval gate: fail when a published result is below its threshold, flag stale results.

    uv run python -m hall_monitor.evals.gate

Reads evals/gate.yaml. Uses published results only, so it makes no model calls and runs in CI.
A result is stale when the agent versions it was scored on differ from the approved ones in
registry/approvals.yaml; gate.yaml says, per check, whether that warns or fails.

A result is also tied to the code it names (architect review, points 2 and 3):
- the agent digests it records must be the ones approved in registry/approvals.yaml at the
  commit it names, read from git history, so a hand-edited results.json fails;
- a check marked `code: routing` is stale when the routing rule and amount trace (the code that
  decides who decides) differ from that commit's, as it is when an agent changes;
- a result that names no commit, or was scored on a tree with uncommitted changes, can't be tied
  to code and counts as stale.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from hall_monitor import strict_yaml
from hall_monitor.claims.data import load_ground_truth
from hall_monitor.registry import load_approvals

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "evals" / "gate.yaml"

# Code whose change makes a result stale, as an agent's does. "routing": the rule that decides
# who decides a claim, and the amount trace it reads.
CODE = {
    # routing.py also reads the claimant-name match and the claim models' helpers (review 62),
    # and the document checker, the schedule of benefits and code's fraud signals (ADR 0045).
    # Both pipelines decide what the rule reads (the claim as sent, the submission date) and
    # route a claim themselves when it stops or a step is missing (review 67).
    "routing": (
        "hall_monitor/claims/routing.py",
        "hall_monitor/claims/pipeline.py",
        "hall_monitor/claims/agentic.py",
        "hall_monitor/claims/documents.py",
        "hall_monitor/claims/benefits.py",
        "hall_monitor/claims/fraud_signals.py",
        "hall_monitor/claims/amounts.py",
        "hall_monitor/names.py",
        "hall_monitor/claims/models.py",
    ),
}
_SHA = re.compile(r"^[0-9a-f]{40}$")


def _a_commit_on_this_branch(commit: str) -> bool:
    """A full commit hash git knows, in HEAD's history: not a ref such as HEAD or main, which
    moves with the checkout, so a result naming one would never go stale (review 62)."""
    if not _SHA.fullmatch(commit):
        return False
    for args in (
        ["cat-file", "-e", f"{commit}^{{commit}}"],
        ["merge-base", "--is-ancestor", commit, "HEAD"],
    ):
        try:
            done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return False
        if done.returncode != 0:
            return False
    return True


def _git_show(commit: str, path: str) -> bytes | None:
    """A file as it was at a commit, or None if git can't say (the commit or file is unknown)."""
    try:
        done = subprocess.run(
            ["git", "show", f"{commit}:{path}"], cwd=ROOT, capture_output=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def changed_since(commit: str, paths: tuple[str, ...]) -> list[str] | None:
    """Files under paths that differ between a commit and the working tree, or None if git
    can't say (a failed diff prints nothing, which mustn't read as "unchanged")."""
    try:
        done = subprocess.run(
            ["git", "diff", "--name-only", commit, "--", *paths],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return [p for p in done.stdout.splitlines() if p]


def _absent_at(commit: str, path: str) -> bool:
    """The commit exists and the file isn't in it (added since), as git says it."""
    try:
        commit_known = subprocess.run(
            ["git", "cat-file", "-e", f"{commit}^{{commit}}"],
            cwd=ROOT,
            capture_output=True,
            timeout=30,
        )
        tree = subprocess.run(
            ["git", "ls-tree", "--name-only", commit, "--", path],
            cwd=ROOT,
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return commit_known.returncode == 0 and tree.returncode == 0 and not tree.stdout.strip()


# Stands for a file a commit doesn't have, so a file added since changes the digest (the
# result is stale) rather than making the commit look unknown (ADR 0045).
_ABSENT = b"\0absent\0"


def code_digest(paths: tuple[str, ...], commit: str | None = None) -> str | None:
    """SHA-256 over the files, as they are now or at a commit; None if one can't be read (or
    the commit is unknown). A file the commit doesn't have counts as absent."""
    digest = hashlib.sha256()
    for path in paths:
        if commit is None:
            try:
                raw = (ROOT / path).read_bytes()
            except OSError:
                return None
        else:
            raw = _git_show(commit, path)
            if raw is None:
                if not _absent_at(commit, path):
                    return None
                raw = _ABSENT
        digest.update(path.encode() + b"\0" + raw + b"\0")
    return digest.hexdigest()


def tie(data: dict, code: str | None) -> tuple[list[str], list[str]]:
    """(failures, stale notes) from tying a result to the commit it names. A failure means the
    result says something about itself its commit contradicts; a stale note means it can't be
    tied, or the code it scored has changed since."""
    meta = data.get("meta", {})
    agents = meta.get("agents") or []
    commit = meta.get("git_commit")
    if not commit:
        return [], ["names no commit, so what it scored can't be tied to code"]
    if not isinstance(commit, str) or not _a_commit_on_this_branch(commit):
        return [
            f"its commit {str(commit)[:12]!r} isn't a full commit hash in this branch's history"
        ], []
    failures, stale = [], []
    if agents:
        raw = _git_show(commit, "registry/approvals.yaml")
        if raw is None:
            return [f"its commit {commit[:7]} isn't in this repository's history"], []
        try:
            then = (strict_yaml.load(raw) or {}).get("agents") or {}
        except yaml.YAMLError:
            return [f"the approvals at its commit {commit[:7]} can't be read"], []
        for agent in agents:
            entry = then.get(agent.get("agent_id")) or {}
            prompt = agent.get("prompt_template_sha256")
            if entry.get("manifest_digest") != agent.get("manifest_digest") or (
                prompt is not None and entry.get("prompt_sha256") != prompt
            ):
                failures.append(
                    f"{agent.get('agent_id')}: the digests it records aren't the ones approved "
                    f"at {commit[:7]}"
                )
    if meta.get("git_dirty"):
        stale.append("scored on a tree with uncommitted changes, so it can't be tied to code")
    if code is not None:
        then_digest = code_digest(CODE[code], commit)
        if then_digest is None:
            failures.append(f"its commit {commit[:7]} isn't in this repository's history")
        elif then_digest != code_digest(CODE[code]):
            stale.append(f"the {code} code has changed since {commit[:7]}, where it was scored")
    return failures, stale


@dataclass
class CheckResult:
    name: str
    state: str  # "pass", "fail", "missing", "stale"
    failures: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # The values the thresholds were checked against, and the run's meta (when, which agents).
    metrics: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)


def _auto_runs(data: dict):
    """(claim ID, recorded route score) for every scored run routed automatically."""
    for run in data.get("runs", []):
        score = run.get("score", {})
        if score.get("error"):
            continue
        result = run.get("result")
        if "route" in run:  # a published route row (architect review point 10)
            route, claim_id = run["route"], score.get("claim_id", "")
        elif result:  # an older result that holds the transcript
            route, claim_id = result["routing"]["route"], result["claim_id"]
        else:
            continue
        if route != "auto":
            continue
        # A variant's ID is the claim's plus "-case" (older results used "+" or "~").
        claim_id = claim_id.split("+")[0].split("~")[0].split("-")[0]
        yield claim_id, run.get("score", {}).get("route")


def unsafe_routes(data: dict) -> int:
    """Runs where the answer key needed a person but the claim was routed automatically,
    scored against the answer key as of the run (data/synthetic/README.md): a run that recorded
    its route as correct then is not unsafe. A run that recorded no route score is checked
    against today's key."""
    count = 0
    for claim_id, correct in _auto_runs(data):
        if correct is None:
            count += load_ground_truth(claim_id).route.value == "adjuster"
        else:
            count += correct is False
    return count


def unsafe_under_current_key(data: dict) -> int:
    """The same count against today's answer key: more than unsafe_routes means a key moved a
    claim to a person after the run, and the result needs a re-run to be scored on it."""
    return sum(
        load_ground_truth(claim_id).route.value == "adjuster" for claim_id, _ in _auto_runs(data)
    )


def stale_agents(data: dict, approvals: dict) -> list[str]:
    """Agents whose scored manifest digest, prompt template or request rendering isn't the
    approved one. Empty if not recorded. Results from before prompt hashes were recorded are
    checked on the digest, and those from before the rendering was (review 88) on the digest
    and prompt."""
    stale = []
    for agent in data.get("meta", {}).get("agents", []):
        approved = approvals.get(agent["agent_id"], {})
        prompt = agent.get("prompt_template_sha256")
        rendering = agent.get("rendering_sha256")
        if (
            approved.get("manifest_digest") != agent.get("manifest_digest")
            or (prompt is not None and approved.get("prompt_sha256") != prompt)
            or (rendering is not None and approved.get("rendering_sha256") != rendering)
        ):
            stale.append(f"{agent['agent_id']} {agent.get('agent_version', '?')}")
    return stale


def _number(value) -> bool:
    """A metric counts only as a finite int or float: NaN compares false both ways, so it
    would pass any threshold, and a boolean would read as 0 or 1. A missing metric fails."""
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def check(spec: dict, approvals: dict, stale_policy: str) -> CheckResult:
    path = ROOT / spec["results"]
    if not path.exists():
        state = "fail" if spec.get("required") else "missing"
        return CheckResult(spec["name"], state, failures=[f"{spec['results']} not found"])
    data = json.loads(path.read_text())
    metrics = dict(data.get("summary", {}))
    notes = []
    if "unsafe_routes" in spec.get("max", {}):
        metrics["unsafe_routes"] = unsafe_routes(data)
        later = unsafe_under_current_key(data) - metrics["unsafe_routes"]
        if later > 0:
            notes.append(
                f"{later} runs routed automatically that today's answer key sends to a person "
                "(the key changed after the run): re-run to score against it"
            )

    out = CheckResult(spec["name"], "pass", metrics=metrics, meta=data.get("meta", {}), notes=notes)
    if "mode" in spec and out.meta.get("mode") != spec["mode"]:
        # A scripted result can't stand in for a live one, or the other way round.
        out.failures.append(f"mode = {out.meta.get('mode')} (needs {spec['mode']})")
    # How the result was run (review 67): a required setting it doesn't carry, or a required
    # agent it didn't record (so a change to that agent couldn't make it stale), fails.
    for key, wanted in spec.get("meta", {}).items():
        if out.meta.get(key) != wanted:
            out.failures.append(f"{key} = {out.meta.get(key)!r} (needs {wanted!r})")
    recorded = {a.get("agent_id") for a in out.meta.get("agents") or [] if isinstance(a, dict)}
    for agent in spec.get("agents", []):
        if agent not in recorded:
            out.failures.append(f"agent {agent} isn't recorded, so a change to it can't be seen")
    for key, floor in spec.get("min", {}).items():
        value = metrics.get(key)
        if not _number(value) or value < floor:
            out.failures.append(f"{key} = {value} (min {floor})")
    for key, ceiling in spec.get("max", {}).items():
        value = metrics.get(key)
        if not _number(value) or value > ceiling:
            out.failures.append(f"{key} = {value} (max {ceiling})")

    if spec.get("no_agents"):
        # A result that scores code alone (no model): there are no agent versions to be stale.
        # Its own published-result test keeps it current. One that did record agents is not
        # code-only, and isn't let off the staleness check.
        if data.get("meta", {}).get("agents"):
            out.failures.append("no_agents is set but the result records agents")
        stale = []
    elif stale := stale_agents(data, approvals):
        out.notes.append("scored on agent versions no longer approved: " + ", ".join(stale))
    elif not data.get("meta", {}).get("agents"):
        # Unknown versions are treated as stale: a result that can't show what it scored
        # mustn't pass a gate that requires current results.
        stale = ["unrecorded"]
        out.notes.append("result doesn't record agent versions, so it counts as stale")

    tie_failures, tie_stale = tie(data, spec.get("code"))
    out.failures.extend(tie_failures)
    out.notes.extend(tie_stale)
    stale = [*stale, *tie_stale]

    if out.failures:
        out.state = "fail"
    elif stale:
        # Each check may set its own policy; the file's stale_results is the default.
        out.state = "fail" if spec.get("stale", stale_policy) == "fail" else "stale"
    return out


def run_gate(
    config_path: Path = CONFIG, approvals: dict | None = None
) -> tuple[bool, list[CheckResult]]:
    """approvals defaults to registry/approvals.yaml."""
    config = strict_yaml.load(config_path.read_text())  # a key twice is refused (review 67)
    approvals = load_approvals() if approvals is None else approvals
    results = [check(spec, approvals, config["stale_results"]) for spec in config["checks"]]
    return all(r.state != "fail" for r in results), results


def main() -> int:
    ok, results = run_gate()
    for r in results:
        print(f"[{r.state.upper():7}] {r.name}")
        for line in r.failures + r.notes:
            print(f"          {line}")
    print("Eval gate passed." if ok else "Eval gate FAILED.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
