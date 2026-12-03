"""Fraud signals code finds itself, so automatic payment doesn't rest on the risk agent alone.

The risk agent reads the whole claim for fraud; code can't, but three of its flags are facts code
can check from the policy record, the dates and the documents, and those no longer depend on the
agent noticing them. Any one sends the claim to a person whatever the agent found:
- policy_purchased_shortly_before_incident: the policy was bought 14 days or fewer before the
  incident date (the intake's date, which the routing rule checks the documents show);
- late_submission: the claim was submitted 90 days or more after the incident by the UTC date
  (clause 6.1 allows 90; counting day 90 keeps a time zone from hiding a late claim);
- duplicate_receipt: the same receipt or invoice number appears more than once in the documents,
  or the same document lines with money on them appear twice (an unnumbered receipt attached
  twice). The risk agent's definition is narrower (same number, date and amount); code's errs
  towards review.

The two date signals read the intake's incident date, which the routing rule only checks the
documents show somewhere: an intake that picks a later date the documents also show (a departure
date) can defeat both, as it can the coverage-period check (HM-04 gaps).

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

# "Receipt no. 4471-2290", "Invoice: INV-2291", "Receipt ref 88123", "Rcpt # 5521": the number
# must hold a digit (so "Invoice number: see attached" isn't one), compared without hyphens.
_RECEIPT_NUMBER = re.compile(
    r"\b(?:receipt|invoice|rcpt|inv)\b\.?\s*(?:no\.?|number|ref(?:erence)?|#)?\s*[:#]?\s*"
    r"([A-Z0-9][A-Z0-9-]*\d[A-Z0-9-]*)",
    re.IGNORECASE,
)
# A line with money on it: a figure with cents, or a dollar mark before a figure.
_MONEY = re.compile(r"\d\.\d{2}\b|\$\s?\d")
REPEATED_DOCUMENT = "the same document lines twice"


def repeated_receipts(documents_text: str) -> list[str]:
    """Receipt or invoice numbers written more than once in the documents, sorted, then
    REPEATED_DOCUMENT if two consecutive lines, one of them with money on it, appear twice (a
    receipt with no number attached twice). A number repeated inside one document counts too,
    which errs towards review."""
    seen: dict[str, int] = {}
    for match in _RECEIPT_NUMBER.finditer(documents_text):
        key = match.group(1).upper().replace("-", "")
        seen[key] = seen.get(key, 0) + 1
    found = sorted(k for k, n in seen.items() if n > 1)
    lines = [" ".join(line.lower().split()) for line in documents_text.splitlines()]
    lines = [line for line in lines if line]
    pairs: dict[tuple[str, str], int] = {}
    for first, second in zip(lines, lines[1:], strict=False):
        if _MONEY.search(first) or _MONEY.search(second):
            pairs[(first, second)] = pairs.get((first, second), 0) + 1
    if any(n > 1 for n in pairs.values()):
        found.append(REPEATED_DOCUMENT)
    return found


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
        # Day 90 counts: the submission date is UTC and the incident date local, so a claimant
        # east of UTC can be on day 91 while UTC says 90 (review 65). Errs towards review.
        if submitted_on is not None and (submitted_on - incident).days >= LATE_AFTER_DAYS:
            flags.append(RiskFlag.LATE_SUBMISSION)
    if repeated_receipts(documents_text):
        flags.append(RiskFlag.DUPLICATE_RECEIPT)
    return flags
