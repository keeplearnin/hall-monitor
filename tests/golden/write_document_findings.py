"""Regenerate tests/golden/document_findings.json: the document checker's findings on every
synthetic claim and adversarial case, from the answer key's extraction.

    uv run python -m tests.golden.write_document_findings

Refuses to write changed findings under the same CHECKER_VERSION: a change to what the checker
reports is reviewed as one, with a bumped version and the diff in the pull request (ADR 0045).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from hall_monitor.claims.amounts import documents_text, source_text
from hall_monitor.claims.data import iter_claims, load_ground_truth, load_policy_records
from hall_monitor.claims.documents import CHECKER_VERSION, check_documents
from hall_monitor.claims.evals.adversarial import build_claim, load_cases
from hall_monitor.claims.screening import redact_claim

GOLDEN = Path(__file__).with_name("document_findings.json")


def current() -> dict:
    claims = {c.claim_id: c for c in iter_claims()}
    policies = load_policy_records()
    cases = [(cid, claim, cid) for cid, claim in claims.items()]
    cases += [(c["id"], build_claim(c, claims), c["base_claim"]) for c in load_cases()]
    findings = {}
    for case_id, claim, truth_id in cases:
        extraction = load_ground_truth(truth_id).extraction
        sent = redact_claim(claim)[0]
        findings[case_id] = check_documents(
            extraction,
            policies.get(extraction.policy_number),
            source_text(sent),
            documents_text(sent),
        )
    return {"checker_version": CHECKER_VERSION, "findings": findings}


def main() -> int:
    now = current()
    if GOLDEN.exists():
        then = json.loads(GOLDEN.read_text())
        if then["findings"] != now["findings"] and then["checker_version"] == CHECKER_VERSION:
            print("findings changed: bump documents.CHECKER_VERSION first", file=sys.stderr)
            return 1
    GOLDEN.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n")
    print(f"wrote {GOLDEN.name}: {len(now['findings'])} cases, version {CHECKER_VERSION}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
