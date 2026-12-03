"""How often adjusters agree with the AI, read from the audit log (shadow and assist modes).

    uv run python -m hall_monitor.claims.shadow_report                       # var/audit.sqlite
    uv run python -m hall_monitor.claims.shadow_report --audit-db PATH

For the claims triaged in shadow or assist mode (claims/rollout.py), it compares each
adjuster's decision with the AI's: the same next step, and the same decision with the payout
to the cent. The number that matters most for moving on to auto is would_auto_changed: the
claims the routing rule would have paid automatically where the adjuster decided differently.
Each of those is a claim auto mode would have got wrong, as far as the adjuster is right.

would_auto counts decided claims only; claims still waiting are counted apart.
decided_outside_mode counts claims triaged in shadow or assist that something other than an
adjuster decided: it should be 0, and anything else is a failure to look into.

In shadow the adjuster didn't see the AI's answer, so agreement there is a fair check on it; in
assist they did, so agreement can be anchoring as much as accuracy. Read the two apart.

Everything comes from the log's decision fields (the next step, the payout, the AI's next step
and payout, where the rule would have sent the claim): no claim ID, text or reason is reported.
No model is called.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

import yaml

from hall_monitor.claims.rollout import RolloutMode, measured_agents, routing_digest
from hall_monitor.governance.audit import DEFAULT_AUDIT_DB, AuditLog
from hall_monitor.registry import DEFAULT_REGISTRY_DIR

MODES = (RolloutMode.SHADOW.value, RolloutMode.ASSIST.value)
PAYOUT_TOLERANCE_USD = 0.005  # as the override rule counts a different payout (approval.py)


def _same(final: dict) -> tuple[bool, bool]:
    """The same next step; and the same decision, payout included."""
    step = final.get("next_step") == final.get("ai_next_step")
    if not step:
        return False, False
    if final.get("next_step") != "pay":
        return True, True
    ai = final.get("ai_payout_usd")
    return True, ai is not None and abs(final["payout_usd"] - ai) <= PAYOUT_TOLERANCE_USD


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def agreement(audit: AuditLog) -> dict:
    triaged: dict[str, dict] = {}
    finals: dict[str, dict] = {}
    for entry in audit.entries():
        payload = entry["payload"]
        # Only entries written with the audit key count towards the evidence a move to auto
        # rests on (review 67): a row written into the file without it is no shadow decision.
        if not isinstance(payload, dict) or entry.get("keyed") is not True:
            continue
        if entry["event"] == "evidence_pack" and payload.get("rollout_mode") in MODES:
            triaged[entry["claim_id"]] = payload
        elif entry["event"] == "final_decision" and entry["claim_id"] not in finals:
            finals[entry["claim_id"]] = payload  # the first one stands
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for claim_id, pack in triaged.items():
        c = counts[pack["rollout_mode"]]
        c["triaged"] += 1
        final = finals.get(claim_id)
        if final is None:
            c["waiting"] += 1
            continue
        if not str(final.get("decided_by", "")).startswith("adjuster:"):
            # In shadow or assist only an adjuster decides; anything else is a failure to look
            # into (review 53), not agreement.
            c["decided_outside_mode"] += 1
            continue
        c["decided"] += 1
        step, whole = _same(final)
        c["same_next_step"] += step
        c["same_payout"] += whole
        if pack.get("would_route") == "auto":
            c["would_auto"] += 1
            c["would_auto_changed"] += not whole
    report = {}
    for mode in MODES:
        c = counts[mode]
        decided = c["decided"]
        report[mode] = {
            "triaged": c["triaged"],
            "decided": decided,
            "waiting": c["waiting"],
            "same_next_step": c["same_next_step"],
            "same_payout": c["same_payout"],
            "agreement_rate": _rate(c["same_payout"], decided),
            "would_auto": c["would_auto"],
            "would_auto_changed": c["would_auto_changed"],
            "would_auto_changed_rate": _rate(c["would_auto_changed"], c["would_auto"]),
            "decided_outside_mode": c["decided_outside_mode"],
        }
    return report


def write_agreement(report: dict, path: Path, registry_dir: Path = DEFAULT_REGISTRY_DIR) -> None:
    """Write the shadow run's figures as the agreement file a deployment's auto setting needs
    (claims/rollout.py), with the agent versions and routing code it measured: those approved
    and checked out when it is written, so write it before changing either. Approving it is a
    separate, signed step."""
    shadow = report["shadow"]
    canonical = json.dumps(report, sort_keys=True, separators=(",", ":"))
    agreement = {
        "report_sha256": hashlib.sha256(canonical.encode()).hexdigest(),
        "decided": shadow["decided"],
        "same_payout": shadow["same_payout"],
        "would_auto": shadow["would_auto"],
        "would_auto_changed": shadow["would_auto_changed"],
        "agents": measured_agents(registry_dir),
        "routing_sha256": routing_digest(),
    }
    header = (
        "# A shadow run's agreement (claims/shadow_report.py). Approve it with\n"
        "# `uv run python -m hall_monitor.approvals`: the claims owner and a risk approver sign.\n"
    )
    path.write_text(header + yaml.safe_dump(agreement, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m hall_monitor.claims.shadow_report")
    parser.add_argument("--audit-db", type=Path, default=DEFAULT_AUDIT_DB)
    parser.add_argument(
        "--agreement-out", type=Path, help="also write the shadow agreement file to approve"
    )
    args = parser.parse_args(argv)
    if not args.audit_db.exists():
        print(f"no audit log at {args.audit_db}", file=sys.stderr)
        return 1
    audit = AuditLog(args.audit_db, read_only=True)
    try:
        report = agreement(audit)
        print(json.dumps(report, indent=2))
        if args.agreement_out is not None:
            write_agreement(report, args.agreement_out)
    finally:
        audit.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
