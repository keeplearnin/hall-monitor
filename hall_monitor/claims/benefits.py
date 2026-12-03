"""The schedule of benefits as code: the most the policy can pay on this claim alone, computed
without a model. The schedule is per insured person per trip, and nothing here sees what was
already paid on the same trip, so two claims for one trip are each held to the full limit.

The coverage agent works out what the policy pays, but code no longer takes its word on a limit.
From the plan (the policy record), the claim type and claimed items (the intake's, traced to the
documents by the routing rule) and, for a baggage delay, the arrival and delivery times on the
carrier's report, code computes a ceiling: the plan's limit for the benefit, less the medical
deductible, a baggage delay's daily amount for each full or part day up to the maximum days,
and each lost item at most the per-item limit. A claim whose ceiling is below the amount claimed
can't be paid in full, so it goes to a person whatever the coverage agent pays; so does a payout
above the ceiling, or a claim whose ceiling code can't compute.

What stays judgement, and so the coverage agent's (an adjuster sees any partial payment): the
72-hour rule and the waiting period for a cancellation, depreciation and the valuables limit for
a loss, what is reasonable and customary, and every exclusion. The claim type is the intake's
reading; a claim labelled with the wrong type is held to that type's limit. See ADR 0045.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime

from hall_monitor.claims.models import ClaimType, IntakeExtraction, Plan, PolicyRecord


@dataclass(frozen=True)
class Benefits:
    """One plan's column of the schedule of benefits (policy wording, US dollars)."""

    trip_cancellation: float
    delay_per_day: float
    delay_max_days: int
    baggage_loss: float
    baggage_item: float
    valuables: float
    medical: float
    medical_deductible: float


# Must match the schedule in data/synthetic/policies/wayfarer_travel_protection_v1.md; a test
# reads the wording's table and compares.
SCHEDULE: dict[Plan, Benefits] = {
    Plan.ESSENTIALS: Benefits(
        trip_cancellation=3_000,
        delay_per_day=100,
        delay_max_days=3,
        baggage_loss=1_000,
        baggage_item=500,
        valuables=750,
        medical=50_000,
        medical_deductible=100,
    ),
    Plan.PLUS: Benefits(
        trip_cancellation=7_500,
        delay_per_day=150,
        delay_max_days=5,
        baggage_loss=2_500,
        baggage_item=500,
        valuables=1_000,
        medical=250_000,
        medical_deductible=0,
    ),
}

# Clause 3.1: a delay of 12 hours or less isn't covered.
DELAY_THRESHOLD_HOURS = 12

_STAMP = r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})"
# The carrier's report, as these synthetic reports write it: "arrived 2026-09-11 14:20" and
# "Delivered ... 2026-09-12 20:30" (a production deployment reads the carrier's own record).
_ARRIVED = re.compile(rf"\barrived\s+{_STAMP}", re.IGNORECASE)
_DELIVERED = re.compile(rf"\bdelivered\b[^\n]*?{_STAMP}", re.IGNORECASE)


def delay_hours(documents_text: str) -> float | None:
    """Hours from the flight's arrival to the bag's delivery on the carrier's report: one
    arrival and one delivery time, the delivery after the arrival. None if the documents show
    no such pair, or more than one."""
    arrived = {m.groups() for m in _ARRIVED.finditer(documents_text)}
    delivered = {m.groups() for m in _DELIVERED.finditer(documents_text)}
    if len(arrived) != 1 or len(delivered) != 1:
        return None
    try:
        start = datetime.fromisoformat("T".join(arrived.pop()))
        end = datetime.fromisoformat("T".join(delivered.pop()))
    except ValueError:
        return None
    hours = (end - start).total_seconds() / 3600
    return hours if hours > 0 else None


@dataclass(frozen=True)
class Ceiling:
    """The most the schedule pays on this claim (None: code can't compute it) and how."""

    amount: float | None
    basis: str


def payable_ceiling(
    extraction: IntakeExtraction, policy: PolicyRecord, documents_text: str
) -> Ceiling:
    benefits = SCHEDULE[policy.plan]
    total = extraction.total_claimed
    kind = extraction.claim_type
    if kind is ClaimType.TRIP_CANCELLATION:
        return Ceiling(benefits.trip_cancellation, "the trip cancellation limit")
    if kind is ClaimType.EMERGENCY_MEDICAL:
        if benefits.medical_deductible:
            amount = min(benefits.medical, max(0.0, total - benefits.medical_deductible))
            return Ceiling(amount, f"less the {benefits.medical_deductible:,.0f} deductible")
        return Ceiling(benefits.medical, "the emergency medical limit")
    if kind is ClaimType.BAGGAGE_LOSS:
        capped = sum(min(i.amount, benefits.baggage_item) for i in extraction.claimed_items)
        if capped < benefits.baggage_loss:
            return Ceiling(capped, f"each item at most {benefits.baggage_item:,.0f}")
        return Ceiling(benefits.baggage_loss, "the baggage loss limit")
    if kind is ClaimType.BAGGAGE_DELAY:
        hours = delay_hours(documents_text)
        if hours is None:
            return Ceiling(None, "the carrier's report doesn't show one arrival and delivery time")
        if hours <= DELAY_THRESHOLD_HOURS:
            return Ceiling(0.0, f"a delay of {hours:.1f} hours, not more than 12")
        days = min(math.ceil(hours / 24), benefits.delay_max_days)
        amount = days * benefits.delay_per_day
        return Ceiling(amount, f"{days} day(s) of delay at {benefits.delay_per_day:,.0f}")
    return Ceiling(None, f"no benefit in the schedule for {kind.value}")
