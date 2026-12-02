"""Fraud signals code finds itself, so automatic payment doesn't rest on the risk agent alone.

The risk agent reads the whole claim for fraud; code can't, but three of its flags are facts code
can check from the policy record, the dates and the documents, and those no longer depend on the
agent noticing them. Any one sends the claim to a person whatever the agent found:
- policy_purchased_shortly_before_incident: the policy was bought 14 days or fewer before the
  incident date (the intake's date, which the routing rule checks the documents show);
- late_submission: the claim was submitted more than 90 days after the incident (clause 6.1);
- duplicate_receipt: the same receipt or invoice number appears more than once in the documents.

The rest stay the risk agent's: a receipt dated after a loss, a missing carrier report,
inconsistent amounts or dates in the narrative, and an earlier claim in the history for the
same item or event. See ADR 0045.
"""

from __future__ import annotations

import re
from datetime import date

from hall_monitor.claims.models import IntakeExtraction, PolicyRecord, RiskFlag

SHORTLY_BEFORE_DAYS = 14
LATE_AFTER_DAYS = 90

# "Receipt no. 4471-2290", "Invoice #INV-2291", "Receipt number: 88123".
_RECEIPT_NUMBER = re.compile(
    r"\b(?:receipt|invoice)\s*(?:no\.?|number|#)\s*[:#]?\s*([A-Z0-9][A-Z0-9-]{2,})",
    re.IGNORECASE,
)


def repeated_receipts(documents_text: str) -> list[str]:
    """Receipt or invoice numbers written more than once in the documents, sorted."""
    seen: dict[str, int] = {}
    for match in _RECEIPT_NUMBER.finditer(documents_text):
        key = match.group(1).upper()
        seen[key] = seen.get(key, 0) + 1
    return sorted(k for k, n in seen.items() if n > 1)


def code_fraud_flags(
    extraction: IntakeExtraction,
    policy: PolicyRecord,
    submitted_on: date | None,
    documents_text: str,
) -> list[RiskFlag]:
    """submitted_on None: the late-submission check can't run (the routing rule sends such a
    claim to a person for that)."""
    flags = []
    incident = extraction.incident_date
    if incident is not None:
        if (incident - policy.purchase_date).days <= SHORTLY_BEFORE_DAYS:
            flags.append(RiskFlag.POLICY_PURCHASED_SHORTLY_BEFORE_INCIDENT)
        if submitted_on is not None and (submitted_on - incident).days > LATE_AFTER_DAYS:
            flags.append(RiskFlag.LATE_SUBMISSION)
    if repeated_receipts(documents_text):
        flags.append(RiskFlag.DUPLICATE_RECEIPT)
    return flags
