"""Demo mode or a deployment: whether the public demo keys may be trusted (review 57).

Every fictional person's key, the governance root and the HTTP boundary's token issuer are
derived from public seeds, so the demo runs end to end and anyone can sign as them. That is fine
here and fatal in a deployment, and a deployment that replaced most keys but left one (the root,
say) would be as open as the demo.

Set HALL_MONITOR_DEPLOYMENT=1 in a deployment. Then:
- the governance root comes from HALL_MONITOR_ROOT_PUBLIC_KEY, and if it is unset or is the demo
  root, nothing is approved;
- any person or adjuster whose public key is the one derived from the public seed for their ID
  is not trusted, whatever their `demo_key` label says;
- the HTTP boundary refuses to serve with the demo issuer;
- HALL_MONITOR_MIN_OWNERS_GENERATION must name the lowest owners-file generation to trust,
  and an older owners file approves nothing (rollback protection, architect review point 7).

Outside a deployment the demo keys work as before, and HALL_MONITOR_ROOT_PUBLIC_KEY, if set,
still replaces the pinned demo root.
"""

from __future__ import annotations

import os

DEPLOYMENT_ENV = "HALL_MONITOR_DEPLOYMENT"
ROOT_ENV = "HALL_MONITOR_ROOT_PUBLIC_KEY"
GENERATION_FLOOR_ENV = "HALL_MONITOR_MIN_OWNERS_GENERATION"


def in_deployment() -> bool:
    return os.getenv(DEPLOYMENT_ENV, "").strip().lower() in {"1", "true", "yes"}


def configured_generation_floor() -> int | None:
    """The deployment's pinned minimum owners-file generation, or None if unset or not a whole
    number written in ASCII digits."""
    value = os.getenv(GENERATION_FLOOR_ENV, "").strip()
    return int(value) if value.isascii() and value.isdigit() else None


def generation_floor_malformed() -> bool:
    """Set, but not a whole number: then nothing is approved (review 64), not the floor ignored."""
    value = os.getenv(GENERATION_FLOOR_ENV, "").strip()
    return bool(value) and configured_generation_floor() is None


def configured_root() -> str | None:
    value = os.getenv(ROOT_ENV, "").strip()
    return value or None
