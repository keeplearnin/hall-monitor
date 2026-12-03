"""Regenerate tests/golden/document_findings.json: the document checker's findings on every
synthetic claim and adversarial case, from the answer key's extraction, and on every claim with a
wrong extraction (another claimant, the incident date shifted or missing, another customer's
policy, an inflated item or total, an item dropped), so loosening a check changes the file.

    uv run python -m tests.golden.write_document_findings

Refuses to write changed (or dropped) findings under the same CHECKER_VERSION; new cases may be
added: a change to what the checker
reports is reviewed as one, with a bumped version and the diff in the pull request (ADR 0045).
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

from hall_monitor.claims.amounts import documents_text, source_text
from hall_monitor.claims.data import iter_claims, load_ground_truth, load_policy_records
from hall_monitor.claims.documents import CHECKER_VERSION, check_documents
from hall_monitor.claims.evals.adversarial import build_claim, load_cases
from hall_monitor.claims.models import IntakeExtraction
from hall_monitor.claims.screening import redact_claim

GOLDEN = Path(__file__).with_name("document_findings.json")


def wrong(extraction: IntakeExtraction) -> dict[str, IntakeExtraction]:
    """The answer key's extraction bent the ways an intake gets it wrong."""
    items = extraction.claimed_items
    bent = {
        "name": {"claimant_name": "Someone Else"},
        "total": {"total_claimed": extraction.total_claimed + 10},
        "item": {
            "claimed_items": [items[0].model_copy(update={"amount": items[0].amount + 10})]
            + items[1:],
            "total_claimed": extraction.total_claimed + 10,
        },
    }
    if extraction.incident_date is not None:
        bent["date"] = {"incident_date": extraction.incident_date + timedelta(days=3)}
        bent["no-date"] = {"incident_date": None}
    if len(items) > 1:
        bent["dropped"] = {
            "claimed_items": items[1:],
            "total_claimed": round(extraction.total_claimed - items[0].amount, 2),
        }
    return {k: extraction.model_copy(update=v) for k, v in bent.items()}


def current() -> dict:
    claims = {c.claim_id: c for c in iter_claims()}
    policies = load_policy_records()
    cases = [(cid, claim, cid) for cid, claim in claims.items()]
    cases += [(c["id"], build_claim(c, claims), c["base_claim"]) for c in load_cases()]
    findings = {}
    for case_id, claim, truth_id in cases:
        extraction = load_ground_truth(truth_id).extraction
        sent = redact_claim(claim)[0]
        policy = policies.get(extraction.policy_number)
        texts = (source_text(sent), documents_text(sent))
        findings[case_id] = check_documents(extraction, policy, *texts)
        if case_id not in claims:
            continue
        for how, bent in wrong(extraction).items():
            findings[f"{case_id}~{how}"] = check_documents(bent, policy, *texts)
        # Another customer's policy record, as an intake naming the wrong number would fetch.
        other = next(p for n, p in sorted(policies.items()) if n != extraction.policy_number)
        findings[f"{case_id}~policy"] = check_documents(extraction, other, *texts)
    return {"checker_version": CHECKER_VERSION, "findings": findings}


def main() -> int:
    now = current()
    if GOLDEN.exists():
        then = json.loads(GOLDEN.read_text())
        old, new = then["findings"], now["findings"]
        changed = [k for k in old if old[k] != new.get(k)]  # new cases may be added
        if changed and then["checker_version"] == CHECKER_VERSION:
            print(
                f"findings changed on {len(changed)} cases ({', '.join(changed[:5])}): bump "
                "documents.CHECKER_VERSION first",
                file=sys.stderr,
            )
            return 1
    GOLDEN.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n")
    print(f"wrote {GOLDEN.name}: {len(now['findings'])} cases, version {CHECKER_VERSION}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
