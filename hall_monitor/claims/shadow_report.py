"""How often adjusters agree with the AI, read from the audit log (shadow and assist modes).

    uv run python -m hall_monitor.claims.shadow_report                       # var/audit.sqlite
    uv run python -m hall_monitor.claims.shadow_report --audit-db PATH

For the claims triaged in shadow or assist mode (claims/rollout.py), it compares each
adjuster's decision with the AI's: the same next step, and the same decision with the payout
within a dollar. The number that matters most for moving on to auto is would_auto_changed: the
claims the routing rule would have paid automatically where the adjuster decided differently.
Each of those is a claim auto mode would have got wrong, as far as the adjuster is right.

In shadow the adjuster didn't see the AI's answer, so agreement there is a fair check on it; in
assist they did, so agreement can be anchoring as much as accuracy. Read the two apart.

Everything comes from the log's decision fields (the next step, the payout, the AI's next step
and payout, where the rule would have sent the claim): no claim ID, text or reason is reported.
No model is called.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from hall_monitor.claims.rollout import RolloutMode
from hall_monitor.governance.audit import DEFAULT_AUDIT_DB, AuditLog

MODES = (RolloutMode.SHADOW.value, RolloutMode.ASSIST.value)
PAYOUT_TOLERANCE_USD = 1.0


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
        if not isinstance(payload, dict):
            continue
        if entry["event"] == "evidence_pack" and payload.get("rollout_mode") in MODES:
            triaged[entry["claim_id"]] = payload
        elif entry["event"] == "final_decision" and str(payload.get("decided_by", "")).startswith(
            "adjuster:"
        ):
            finals[entry["claim_id"]] = payload
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for claim_id, pack in triaged.items():
        c = counts[pack["rollout_mode"]]
        c["triaged"] += 1
        final = finals.get(claim_id)
        if final is None:
            c["waiting"] += 1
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
        }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m hall_monitor.claims.shadow_report")
    parser.add_argument("--audit-db", type=Path, default=DEFAULT_AUDIT_DB)
    args = parser.parse_args(argv)
    if not args.audit_db.exists():
        print(f"no audit log at {args.audit_db}", file=sys.stderr)
        return 1
    audit = AuditLog(args.audit_db, read_only=True)
    try:
        print(json.dumps(agreement(audit), indent=2))
    finally:
        audit.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
