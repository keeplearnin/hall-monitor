"""The document checker: what the claim documents show, read by code, never by a model.

The routing rule (routing.py) decides who decides; this module only reports what the documents
the claimant sent do and don't support, as reasons the rule acts on. It is kept apart so the rule
stays short enough to audit, and so a change to how documents are read is reviewed as one: its
findings on every synthetic claim are pinned in tests/golden/document_findings.json, and any
change to them fails a test until the file is regenerated and the diff reviewed (ADR 0045).

It checks that the documents name the policy number (and no other) and the claimant, that a
document (not the narrative) names the claimant as its patient, passenger or guest, that the
incident date appears, and that every claimed amount traces to the documents as US dollars, the
total too, with no dollar figure left unclaimed. It doesn't verify the claimant's own figures.
"""

from __future__ import annotations

import re
from datetime import date

from hall_monitor.claims.amounts import amount_in, other_currencies, untraced, usd_figures
from hall_monitor.claims.models import IntakeExtraction, PolicyRecord, policy_numbers_in_text
from hall_monitor.names import name_key

# Bumped with any change to what the checker reports; the golden file records it.
CHECKER_VERSION = "1"

# How the reasons that the claimed figures aren't supported by the documents begin: the adjuster
# limits read them (routing.claimed_total_traced) and mustn't trust such a total.
UNTRACED_AMOUNTS = "claimed amounts not in the claim documents"
UNCLAIMED_AMOUNTS = "amounts in the claim documents that aren't claimed"


# A document line naming who the expense was for. Owner and payer labels (policyholder, bill
# to, cardholder) are left out: a companion's documents name the insured that way (review 55).
# A bare "Name:" is left out too: it ends "Cardholder name:" and "Policyholder name:", and sits
# under a "BILL TO" heading or on a card line as often as it names a patient (review 57).
_SUBJECT = re.compile(
    r"\b(patient(?: name)?|guest(?: name)?|passenger(?: name)?|traveller|traveler|claimant)"
    r"\s*[:#]\s*(.+)",
    re.IGNORECASE,
)
# Where a label's value ends: two spaces, a tab, or the next "Label:" on the same line.
_VALUE_END = re.compile(r"\s{2,}|\t|\s+(?=[A-Za-z]+:)")
_TITLES = frozenset({"mr", "mrs", "ms", "miss", "mx", "dr", "prof"})


def names_subject(name: str, documents: str) -> bool:
    """A document names the person as its subject: the value after a "Patient:", "Passenger:",
    "Guest:", "Traveller:" or "Claimant:" label (or "Patient name:" and the like) is exactly the
    name ("Daniel Okafor",
    "Mr Daniel Okafor", "OKAFOR/DANIEL", "ZHOU/MEILIN"), given names or surname first, spaces
    ignored. A longer name, a passing mention or an owner or payer label doesn't count."""
    parts = name_key(name).split()
    if not parts:
        return False
    forms = {" ".join(parts), " ".join([parts[-1], *parts[:-1]])}
    compact = {f.replace(" ", "") for f in forms}
    for line in documents.splitlines():
        for match in _SUBJECT.finditer(line):
            value = _VALUE_END.split(match.group(2).strip())[0]
            words = [w for w in name_key(value).split() if w not in _TITLES]
            key = " ".join(words)
            if key in forms or key.replace(" ", "") in compact:
                return True
    return False


_MONTH = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DAY_MONTH = re.compile(
    rf"(?<![\d.,])(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MONTH}\b\.?,?(?:\s+(\d{{4}})\b)?"
)
_MONTH_DAY = re.compile(
    rf"\b{_MONTH}\b\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?![\d])(?![.,]\d)(?:,?\s+(\d{{4}})\b)?"
)
_NUMERIC = re.compile(r"(?<![\d.])(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
_MONTHS = {
    m: i
    for i, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}


def date_in_text(day: date, text: str) -> bool:
    """The date written in the text in a form documents use: 2026-08-14, 14 August (2026),
    August 14(, 2026), 14 Aug, or 14/08/2026 read either way round. A whole month word is
    needed ("Marriott" isn't March), the day can't run into another number ("August 2026"
    isn't the 20th, "May 31.50" isn't the 31st), and a year, where written, must match."""
    lowered = text.lower()
    if day.isoformat() in lowered:
        return True

    def matches(d: str, mon: str, year: str) -> bool:
        return (
            _MONTHS.get(mon[:3]) == day.month and int(d) == day.day and year in ("", str(day.year))
        )

    if any(matches(d, mon, year) for d, mon, year in _DAY_MONTH.findall(lowered)):
        return True
    if any(matches(d, mon, year) for mon, d, year in _MONTH_DAY.findall(lowered)):
        return True
    for a, b, year in _NUMERIC.findall(lowered):
        if int(year) == day.year and {(int(a), int(b)), (int(b), int(a))} & {(day.day, day.month)}:
            return True
    return False


def policy_findings(
    extraction: IntakeExtraction,
    policy: PolicyRecord,
    claim_text: str | None,
    documents_text: str | None,
) -> list[str]:
    """What the documents show of the policy, the claimant and the incident date."""
    reasons = []
    # Review 46: the policy number and the claimant are the intake's word until the claim
    # itself names them; otherwise an agent could name another customer's policy and its
    # insured and the claim would pay automatically.
    if claim_text is not None:
        named = policy_numbers_in_text(claim_text)
        if policy.policy_number not in named:
            reasons.append("the policy number isn't in the claim documents")
        elif len(named) > 1:
            # A companion's policy named beside the claimant's: which is the claimant's is
            # the intake's reading, so a person checks it.
            reasons.append("the claim documents name more than one policy number")
        if f" {name_key(extraction.claimant_name)} " not in f" {name_key(claim_text)} ":
            reasons.append("the claimant's name isn't in the claim documents")
    # Named somewhere isn't enough: a claim filed by someone else can mention the insured.
    # A document (not the claimant's own narrative) must name them as its subject.
    if documents_text is None or not names_subject(extraction.claimant_name, documents_text):
        reasons.append("no claim document names the claimant as its patient, passenger or guest")
    return reasons


def date_findings(extraction: IntakeExtraction, claim_text: str | None) -> list[str]:
    """The date was the intake's word: the documents must show it too."""
    if (
        extraction.incident_date is not None
        and claim_text is not None
        and not date_in_text(extraction.incident_date, claim_text)
    ):
        return ["the incident date isn't in the claim documents"]
    return []


def amount_findings(
    extraction: IntakeExtraction, claim_text: str | None, documents_text: str | None
) -> list[str]:
    """The claimed figures traced to what the claimant sent, and every dollar figure in the
    documents claimed."""
    reasons = []
    if claim_text is None:
        reasons.append("no claim text to check the claimed amounts against")
    else:
        # Where the documents name another currency anywhere, a bare "$" may be it: only figures
        # marked USD or US$ count then.
        named = other_currencies(claim_text)
        strict = bool(named)
        items = [i.amount for i in extraction.claimed_items]
        missing = untraced(items, claim_text, usd=True, strict=strict)
        # Strict, a total written with a bare "$" is still supported when every item is marked
        # USD and the items add up to it (the rule checks they do).
        sums_to_total = items and abs(sum(items) - extraction.total_claimed) <= 0.005
        total_ok = amount_in(extraction.total_claimed, claim_text, usd=True, strict=strict) or (
            strict and not missing and sums_to_total
        )
        if not total_ok:
            missing.append(extraction.total_claimed)
        if missing and strict:
            listed = ", ".join(f"{a:,.2f}" for a in missing)
            reasons.append(
                f"{UNTRACED_AMOUNTS} marked USD (they name {', '.join(named)}): {listed}"
            )
        elif missing:
            listed = ", ".join(f"{a:,.2f}" for a in missing)
            reasons.append(f"{UNTRACED_AMOUNTS} in USD: {listed}")
    if documents_text is not None:
        # The payout is compared with the intake's total, so an intake that left an item out
        # would make a partial payment look whole. Every dollar figure in the documents must be
        # a claimed item or the total (review 57).
        claimed = [i.amount for i in extraction.claimed_items] + [extraction.total_claimed]
        unclaimed = sorted(
            {
                figure
                for figure in usd_figures(documents_text)
                if figure > 0.005 and all(abs(figure - c) > 0.005 for c in claimed)
            }
        )
        if unclaimed:
            listed = ", ".join(f"{a:,.2f}" for a in unclaimed)
            reasons.append(f"{UNCLAIMED_AMOUNTS}: {listed}")
    return reasons


def check_documents(
    extraction: IntakeExtraction,
    policy: PolicyRecord | None,
    claim_text: str | None,
    documents_text: str | None,
) -> list[str]:
    """Everything the checker reports, in order: what the documents show of the policy, the
    claimant and the incident date (when there is a policy record), then the amounts."""
    reasons = []
    if policy is not None:
        reasons += policy_findings(extraction, policy, claim_text, documents_text)
        reasons += date_findings(extraction, claim_text)
    return reasons + amount_findings(extraction, claim_text, documents_text)
