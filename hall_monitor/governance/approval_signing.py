"""Signed approvals: an approval counts only if the right people signed it (HM-01).

registry/approvals.yaml says what is approved: each agent's manifest digest and prompt hash, the
budgets', the adjusters' and the rollout setting's digests, and the stops cleared to restart an
agent. Each carries signatures, and this module decides whether they are enough.

- **Keys.** Everyone in registry/owners.yaml has an Ed25519 public key. The owners file is
  signed by the governance root, whose public key is pinned here (ROOT_PUBLIC_KEY): changing who
  holds a key, or who is a risk approver, takes the root's signature, and changing the root
  takes a code change.
- **Who signs what.** Wherever a change could loosen a control, two people: the owner, and a
  risk approver (the second line) who is someone else; a restart is the one exception.
  - an agent's manifest and prompt: the agent's owner (from its manifest) and a risk approver;
  - the budgets: every workflow owner they name and a risk approver;
  - the adjusters and their limits: the claims workflow's owner and a risk approver;
  - the rollout setting: the claims owner and a risk approver; or, for shadow (the most
    cautious mode), the claims owner alone, since tightening shouldn't wait for a second
    signature;
  - a stop cleared to restart an agent: the agent's owner alone. This is the one loosening a
    single person can approve: the owner stopped the agent alone too, and the stop and its
    clearing are both in the reviewed history.
  The claims workflow's owner is the one the approved budgets name.
- **What a signature covers.** The kind of approval, its name, its content (digests and
  versions, not the stops cleared, which are signed one by one), who signed and on what date.
  Change any of it and the signature no longer verifies.
- **Fail closed.** verified_approvals returns only what verifies, and every reader treats the
  rest as not approved: the registry refuses the agent, spend is refused, adjuster decisions
  are refused, claims fall back to shadow, a stop stays in force. If the root didn't sign the
  owners file, nothing is approved.
- **Expiry (optional, off by default).** owners.yaml's approval_max_age_days makes signatures
  older than that invalid, for a periodic re-approval such as an annual model validation. It
  doesn't apply to cleared stops, so a restart doesn't silently lapse. A signature dated in the
  future never counts.

Demo keys: every fictional person's key, and the root's, is derived from a public seed
(demo_key), so anyone can sign as them; owners.yaml marks them demo_key: true. A deployment
issues keys from its identity system, keeps the root offline or splits it, and pins its own.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from hall_monitor import strict_yaml
from hall_monitor.governance import signing
from hall_monitor.governance.deployment import (
    GENERATION_FLOOR_ENV,
    configured_generation_floor,
    configured_root,
    generation_floor_malformed,
    in_deployment,
)

APPROVALS_FILE = "approvals.yaml"
OWNERS_FILE = "owners.yaml"
BUDGETS_FILE = "budgets.yaml"
ROOT_ID = "governance-root"
DEMO_SEED = b"hall-monitor demo approval key, public by design, never use for real approvals: "

# The governance root's public key: the demo root, derived from the public seed (demo_key). A
# deployment sets its own in HALL_MONITOR_ROOT_PUBLIC_KEY (governance/deployment.py, review 57).
ROOT_PUBLIC_KEY = "JEh/5hYDiOOShRNCOlRRCDCOoaMVlBQTatkak1EvHHo="

# The rollout setting's digest when claims run in shadow (claims/rollout.py's Rollout.digest of
# {"claims": "shadow"}; a test checks the two agree). Approving it needs the owner alone.
SHADOW_ROLLOUT_DIGEST = hashlib.sha256(b'{"claims":"shadow"}').hexdigest()

KINDS = ("budgets", "adjusters", "rollout", "shadow_agreement")
# Approvals a registry may leave out: a shadow agreement exists only once a shadow run has been
# measured (claims/rollout.py).
OPTIONAL_KINDS = frozenset({"shadow_agreement"})
UNKNOWN_OWNER = "<owner unknown>"
_AGENT_ID = re.compile(r"^[a-z][a-z0-9_]*$")


def demo_key(person_id: str) -> Ed25519PrivateKey:
    """A fictional person's (or the demo root's) key, derived from a public seed."""
    seed = hashlib.sha256(DEMO_SEED + person_id.encode()).digest()
    return Ed25519PrivateKey.from_private_bytes(seed)


def _raw(public_key: object) -> bytes | None:
    """A base64 public key as the bytes signing.verify would use: it decodes leniently, so keys
    are compared as bytes, never as strings (re-review 57)."""
    try:
        return base64.b64decode(str(public_key))
    except ValueError:
        return None


def root_public_key() -> str | None:
    """The root the owners file must be signed by: the configured one, else the pinned demo
    root; in a deployment, never the demo root, however it is spelled (None: nothing is
    approved)."""
    root = configured_root() or ROOT_PUBLIC_KEY
    if in_deployment() and _raw(root) == _raw(ROOT_PUBLIC_KEY):
        return None
    return root


def _known_ids() -> set[str]:
    """Every person and adjuster ID the shipped registry names, for the demo-key check."""
    from hall_monitor.registry import DEFAULT_REGISTRY_DIR  # here: registry imports this module

    ids = {ROOT_ID}
    for name, key in ((OWNERS_FILE, "owners"), ("adjusters.yaml", "adjusters")):
        entries = read_yaml(DEFAULT_REGISTRY_DIR / name).get(key)
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                ids.add(entry["id"])
    return ids


def is_demo_key(person_id: str, public_key: object, ids: Iterable[str] = ()) -> bool:
    """Whether a public key is one anyone can derive from a public seed: the approval seed or
    the adjuster seed, for this ID, the root or any other listed ID (re-review 57)."""
    raw = _raw(public_key)
    if raw is None:
        return False
    for candidate in {person_id, *ids, *_known_ids()}:
        for key in (demo_key(candidate), signing.demo_private_key(candidate)):
            if raw == key.public_key().public_bytes_raw():
                return True
    return False


def canonical(obj: object) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def content(entry: dict) -> dict:
    """What an approval approves: the entry without its signatures or cleared stops."""
    return {k: v for k, v in entry.items() if k not in ("signatures", "cleared_stops")}


def item_message(kind: str, item: str, entry: dict, by: str, at: str) -> bytes:
    """What a person signs to approve one item."""
    return canonical({"kind": kind, "item": item, "content": content(entry), "by": by, "at": at})


def stop_message(agent: str, stop: str, by: str, at: str) -> bytes:
    """What an owner signs to clear a stop."""
    return canonical({"kind": "cleared_stop", "item": agent, "stop": stop, "by": by, "at": at})


def owners_digest(owners_doc: dict) -> str:
    return hashlib.sha256(canonical(owners_doc)).hexdigest()


def sign_item(kind: str, item: str, entry: dict, by: str, key: Ed25519PrivateKey, at: str) -> dict:
    message = item_message(kind, item, entry, by, at)
    return {"by": by, "at": at, "signature": signing.sign(message, key)}


def sign_stop(agent: str, stop: str, by: str, key: Ed25519PrivateKey, at: str) -> dict:
    message = stop_message(agent, stop, by, at)
    return {"stop": stop, "by": by, "at": at, "signature": signing.sign(message, key)}


def sign_owners(owners_doc: dict, key: Ed25519PrivateKey) -> dict:
    digest = owners_digest(owners_doc)
    return {"digest": digest, "signature": signing.sign(digest.encode(), key)}


# The highest owners-file generation `approvals verify` has recorded (architect review point
# 7). Readers refuse an owners file older than it, or than a deployment's pinned floor. Only the
# verify command raises it; the panel and the pipelines only read it. Anchored to the
# repository, not the working directory, so every process started from anywhere reads the same
# mark (review 64); HALL_MONITOR_OWNERS_MARK names another path.
DEFAULT_GENERATION_MARK = Path(
    os.getenv("HALL_MONITOR_OWNERS_MARK")
    or Path(__file__).resolve().parents[2] / "var" / "owners_generation"
)
GENERATION_MARK = DEFAULT_GENERATION_MARK
_MARK_FORMAT = re.compile(rb"([0-9]+)\n?")


def _generation(owners_doc: dict) -> int | None:
    value = owners_doc.get("generation") if isinstance(owners_doc, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _mark() -> int | None:
    """The recorded mark: 0 if none was recorded, None if the file can't be read or isn't a
    whole number (then nothing is approved: a corrupt mark mustn't lower the floor)."""
    try:
        raw = GENERATION_MARK.read_bytes()
    except FileNotFoundError:
        return 0
    except OSError:
        return None
    match = _MARK_FORMAT.fullmatch(raw)
    return int(match.group(1)) if match else None


def generation_of(owners_doc: dict) -> int | None:
    """An owners file's generation, if it is a whole number."""
    return _generation(owners_doc)


def recorded_mark() -> int | None:
    return _mark()


def generation_floor() -> int | None:
    """The lowest owners-file generation trusted here: the deployment's pinned floor or the
    recorded mark, whichever is higher. None if either is malformed."""
    mark = _mark()
    if mark is None or generation_floor_malformed():
        return None
    return max(configured_generation_floor() or 0, mark)


def record_generation(registry_dir: Path) -> int | None:
    """Raise the mark to the generation of the owners file, if the governance root signed it and
    it is higher. Returns the mark."""
    ctx = _Context(registry_dir)
    if ctx.people is None:
        return None
    generation = _generation(ctx.owners_doc)
    mark = _mark()
    if generation is not None and mark is not None and generation > mark:
        GENERATION_MARK.parent.mkdir(parents=True, exist_ok=True)
        tmp = GENERATION_MARK.with_suffix(".tmp")
        tmp.write_text(f"{generation}\n")
        tmp.replace(GENERATION_MARK)
    return _mark()


def today() -> date:
    return datetime.now(UTC).date()


def read_yaml(path: Path) -> dict:
    """A YAML mapping, or {} for anything missing, unreadable or of the wrong shape."""
    try:
        doc = strict_yaml.load(path.read_text())
    except Exception:
        return {}
    return doc if isinstance(doc, dict) else {}


# --- Reading one registry directory -------------------------------------------------------------


def _snapshot(registry_dir: Path) -> dict[str, bytes] | None:
    """Every YAML file in the registry, read once: verification and its cache key both come
    from these bytes (review 56). None if the directory can't be read."""
    try:
        return {f.name: f.read_bytes() for f in sorted(registry_dir.glob("*.yaml"))}
    except OSError:
        return None


def _parse(raw: bytes | None) -> dict:
    """A YAML mapping, or {} for anything missing, unreadable or of the wrong shape."""
    if raw is None:
        return {}
    try:
        doc = strict_yaml.load(raw)
    except Exception:
        return {}
    return doc if isinstance(doc, dict) else {}


def _mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


class _Context:
    """One registry directory's approvals, owners and the facts the signing rules need, all
    read from one snapshot of its files."""

    def __init__(self, registry_dir: Path, files: dict[str, bytes] | None = None):
        self.dir = registry_dir
        self.files = _snapshot(registry_dir) if files is None else files
        self.files = self.files or {}
        self.approvals = _parse(self.files.get(APPROVALS_FILE))
        owners_doc = _parse(self.files.get(OWNERS_FILE))
        self.owners_doc = owners_doc
        self.people = self._root_signed_people(owners_doc)
        max_age = owners_doc.get("approval_max_age_days")
        self.max_age = max_age if type(max_age) is int and max_age >= 0 else None
        # Set but not a whole number of 0 or more: a typo mustn't switch expiry off, so the
        # owners file counts as unsigned (review 67).
        self.max_age_malformed = "approval_max_age_days" in owners_doc and self.max_age is None
        if self.max_age_malformed:
            self.people = None
        self.budgets = _mapping(_parse(self.files.get(BUDGETS_FILE)).get("workflows"))
        self._claims_owner: str | None = None
        # True when choosing what someone should sign (unsigned_by): the claims owner is the one
        # the budgets file names, signed or not. Verification never sets it.
        self.provisional = False

    def agents(self) -> dict[str, object]:
        agents = _mapping(self.approvals.get("agents"))
        return {a: e for a, e in agents.items() if isinstance(a, str)}

    def _root_signed_people(self, owners_doc: dict) -> dict[str, dict] | None:
        record = self.approvals.get("owners")
        if not owners_doc or not isinstance(record, dict):
            return None
        try:
            digest = owners_digest(owners_doc)
        except (TypeError, ValueError):  # a value JSON can't carry, such as a YAML date
            return None
        if record.get("digest") != digest:
            return None
        root = root_public_key()
        if root is None or not signing.verify(
            digest.encode(), str(record.get("signature", "")), root
        ):
            return None
        # Rollback protection: an older owners file, even one the root signed, approves nothing.
        generation, floor = _generation(owners_doc), generation_floor()
        if generation is None or floor is None or generation < floor:
            return None
        if in_deployment() and (configured_generation_floor() or 0) < 1:
            return None
        people = owners_doc.get("owners")
        if not isinstance(people, list):
            return None
        ids = {p["id"] for p in people if isinstance(p, dict) and isinstance(p.get("id"), str)}
        return {
            p["id"]: p
            for p in people
            if isinstance(p, dict)
            and isinstance(p.get("id"), str)
            # In a deployment a key anyone can derive is no key at all (review 57).
            and not (in_deployment() and is_demo_key(p["id"], p.get("public_key"), ids))
        }

    # Who must sign ------------------------------------------------------------------------------

    def agent_owner(self, agent: str) -> str:
        if not isinstance(agent, str) or not _AGENT_ID.fullmatch(agent):
            return UNKNOWN_OWNER
        owner = _parse(self.files.get(f"{agent}.yaml")).get("owner")
        return owner if isinstance(owner, str) else UNKNOWN_OWNER

    def workflow_owners(self) -> set[str]:
        owners = {w.get("owner") for w in self.budgets.values() if isinstance(w, dict)}
        return {o for o in owners if isinstance(o, str)} or {UNKNOWN_OWNER}

    def claims_owner(self) -> str:
        """The claims workflow's owner, as the approved and signed budgets name it. So while a
        budgets change waits for its signatures, nothing needing the claims owner is approved."""
        if self.provisional:
            owner = _mapping(self.budgets.get("claims")).get("owner")
            return owner if isinstance(owner, str) else UNKNOWN_OWNER
        if self._claims_owner is None:
            owner = UNKNOWN_OWNER
            entry = self.approvals.get("budgets")
            if isinstance(entry, dict) and self.why_not("budgets", "budgets", entry) is None:
                from hall_monitor.budgets import Budgets  # here: budgets imports this module

                try:
                    budgets = Budgets.model_validate(_parse(self.files.get(BUDGETS_FILE)))
                    if budgets.digest() == entry.get("digest") and "claims" in budgets.workflows:
                        owner = budgets.workflows["claims"].owner
                except (TypeError, ValueError):  # not a valid budgets file (pydantic's too)
                    pass
            self._claims_owner = owner
        return self._claims_owner

    def required(self, kind: str, item: str, entry: dict) -> tuple[set[str], bool]:
        """The owners who must sign, and whether a risk approver must too."""
        if kind == "agent":
            return {self.agent_owner(item)}, True
        if kind == "budgets":
            return self.workflow_owners(), True
        if kind in ("adjusters", "rollout"):
            # Shadow is the most cautious mode: the claims owner alone may move claims there.
            # Anything else loosens the rollout and needs the second line too (review 56).
            shadow = kind == "rollout" and entry.get("digest") == SHADOW_ROLLOUT_DIGEST
            return {self.claims_owner()}, not shadow
        if kind == "shadow_agreement":
            # The evidence that lets claims run automatically: the second line signs it too.
            return {self.claims_owner()}, True
        raise ValueError(f"unknown approval kind {kind!r}")

    # Checking signatures ------------------------------------------------------------------------

    def _dated_ok(self, at: object, *, expires: bool = True) -> bool:
        if not isinstance(at, str):
            return False
        try:
            when = date.fromisoformat(at)
        except ValueError:
            return False
        if when > today():
            return False
        return not expires or self.max_age is None or (today() - when).days <= self.max_age

    def _verifies(self, person_id: str, message: bytes, signature: object) -> bool:
        person = (self.people or {}).get(person_id)
        if person is None or not isinstance(signature, str):
            return False
        return signing.verify(message, signature, str(person.get("public_key", "")))

    def signers(self, kind: str, item: str, entry: dict) -> set[str]:
        """The people whose signatures on this item verify."""
        valid = set()
        signatures = entry.get("signatures")
        for sig in signatures if isinstance(signatures, list) else []:
            if not isinstance(sig, dict) or not self._dated_ok(sig.get("at")):
                continue
            by, at = sig.get("by"), sig["at"]
            if isinstance(by, str) and self._verifies(
                by, item_message(kind, item, entry, by, at), sig.get("signature")
            ):
                valid.add(by)
        return valid

    def why_not(self, kind: str, item: str, entry: dict) -> str | None:
        """Why this approval isn't signed well enough, or None if it is. Malformed data is
        simply not approved (review 56); any other error is a bug and propagates."""
        if self.people is None:
            return f"{OWNERS_FILE} isn't signed by the governance root"
        try:
            owners, needs_risk = self.required(kind, item, entry)
            signed = self.signers(kind, item, entry)
        except _DATA_ERRORS as exc:  # a value JSON can't carry, an odd type: not approved
            return f"malformed approval ({type(exc).__name__})"
        if UNKNOWN_OWNER in owners:
            if kind in ("adjusters", "rollout"):
                return "the claims owner is unknown until the budgets are approved and signed"
            return "its owner is unknown"
        missing = sorted(owners - signed)
        if missing:
            return f"not signed by its owner {', '.join(missing)}"
        if needs_risk and not any(
            s not in owners and self.people[s].get("risk_approver") is True for s in signed
        ):
            return "not signed by a risk approver other than the owner"
        return None

    def cleared_stops(self, agent: str, entry: dict) -> list[str]:
        """The stops the agent's owner signed as cleared. A restart doesn't lapse with the
        optional maximum age: only approvals expire (review 56)."""
        owner = self.agent_owner(agent)
        records = entry.get("cleared_stops")
        cleared = []
        for record in records if isinstance(records, list) else []:
            if not isinstance(record, dict) or record.get("by") != owner:
                continue
            stop, at = record.get("stop"), record.get("at")
            if not isinstance(stop, str) or not self._dated_ok(at, expires=False):
                continue
            if self._verifies(owner, stop_message(agent, stop, owner, at), record.get("signature")):
                cleared.append(stop)
        return cleared

    def listed_stops(self, entry: dict) -> list[str]:
        records = entry.get("cleared_stops")
        records = records if isinstance(records, list) else []
        return sorted({str(r.get("stop")) for r in records if isinstance(r, dict)})


# --- What callers use ---------------------------------------------------------------------------

# What malformed data raises while it is checked. Anything else (a bug, an exhausted resource)
# propagates and isn't cached, rather than being remembered as "nothing approved" (review 56).
_DATA_ERRORS = (TypeError, ValueError, KeyError, AttributeError)

_CACHE: dict[Path, tuple[tuple, dict]] = {}
_EMPTY: dict = {"agents": {}, **{k: None for k in KINDS}}


def _fingerprint(files: dict[str, bytes]) -> str:
    digest = hashlib.sha256()
    for name, raw in sorted(files.items()):
        digest.update(name.encode() + b"\0" + raw + b"\0")
    return digest.hexdigest()


def verified_approvals(registry_dir: Path) -> dict:
    """The approvals file with only what its signatures support.

    Returns {"agents": {id: entry}, "budgets": entry|None, "adjusters": ..., "rollout": ...}:
    entries are as in the file, without their signatures; an agent's cleared_stops become the
    list of stop IDs its owner signed. Anything not signed by the right people is left out (an
    item) or None (budgets, adjusters, rollout), which every reader treats as not approved.
    A file that can't be read or is malformed approves nothing; an unexpected error (a bug)
    propagates and isn't cached.
    """
    files = _snapshot(registry_dir)
    if files is None:
        return copy.deepcopy(_EMPTY)
    # Which root and mode verified it count too: they come from the environment, not the files.
    key = registry_dir.resolve()
    fingerprint = (
        today(),
        _fingerprint(files),
        in_deployment(),
        root_public_key(),
        generation_floor(),
        configured_generation_floor(),
    )
    cached = _CACHE.get(key)
    if cached is not None and cached[0] == fingerprint:
        return copy.deepcopy(cached[1])
    out = copy.deepcopy(_EMPTY)
    ctx = _Context(registry_dir, files)
    if ctx.people is not None:
        for agent, entry in ctx.agents().items():
            if not isinstance(entry, dict) or ctx.why_not("agent", agent, entry) is not None:
                continue
            kept = content(entry)
            cleared = ctx.cleared_stops(agent, entry)
            if cleared:
                kept["cleared_stops"] = cleared
            out["agents"][agent] = kept
        for kind in KINDS:
            entry = ctx.approvals.get(kind)
            if isinstance(entry, dict) and ctx.why_not(kind, kind, entry) is None:
                out[kind] = content(entry)
    _CACHE[key] = (fingerprint, out)
    return copy.deepcopy(out)


def unsigned_reason(registry_dir: Path, kind: str, digest: str) -> str:
    """Why budgets, adjusters or rollout with this digest aren't approved, for a reader's
    refusal: the approvals file can't be read, it records another version, or the right people
    haven't signed it."""
    try:
        approvals = strict_yaml.load((registry_dir / APPROVALS_FILE).read_text())
    except Exception as exc:
        return f"can't be checked: {APPROVALS_FILE} can't be read ({type(exc).__name__})"
    if not isinstance(approvals, dict):
        return f"can't be checked: {APPROVALS_FILE} can't be read (not a mapping)"
    entry = approvals.get(kind)
    if not isinstance(entry, dict) or entry.get("digest") != digest:
        return "is not the approved version"
    why = _Context(registry_dir).why_not(kind, kind, entry) or "the files changed while checked"
    return f"is recorded but its approval isn't signed well enough ({why})"


def problems(registry_dir: Path) -> list[str]:
    """Every approval that isn't signed well enough, and why (for `approvals verify` and CI).
    IDs and reasons only."""
    ctx = _Context(registry_dir)
    if root_public_key() is None:
        return [
            "this is a deployment and the governance root is the public demo root: set "
            "HALL_MONITOR_ROOT_PUBLIC_KEY, so nothing is approved"
        ]
    if generation_floor_malformed():
        return [f"{GENERATION_FLOOR_ENV} isn't a whole number, so nothing is approved"]
    if in_deployment() and (configured_generation_floor() or 0) < 1:
        return [
            f"this is a deployment and {GENERATION_FLOOR_ENV} isn't set to 1 or more: pin the "
            f"lowest {OWNERS_FILE} generation to trust, so nothing is approved"
        ]
    if _mark() is None:
        return [
            f"the owners-generation mark ({GENERATION_MARK}) can't be read or isn't a whole "
            "number, so nothing is approved"
        ]
    generation, floor = _generation(ctx.owners_doc), generation_floor()
    if generation is None:
        return [f"{OWNERS_FILE} has no whole-number generation, so nothing is approved"]
    if floor is not None and generation < floor:
        return [
            f"{OWNERS_FILE} generation {generation} is older than {floor}, the lowest trusted "
            "here, so nothing is approved"
        ]
    if ctx.max_age_malformed:
        return [
            f"{OWNERS_FILE}'s approval_max_age_days isn't a whole number of 0 or more, so "
            "nothing is approved"
        ]
    if ctx.people is None:
        return [f"{OWNERS_FILE} isn't signed by the governance root, so nothing is approved"]
    found = []
    if not isinstance(ctx.approvals.get("agents"), dict):
        found.append("agents: not a mapping, so no agent is approved")
    for agent, entry in ctx.agents().items():
        why = ctx.why_not("agent", agent, entry) if isinstance(entry, dict) else "not a mapping"
        if why:
            found.append(f"agent {agent}: {why}")
        else:
            for stop in sorted(set(ctx.listed_stops(entry)) - set(ctx.cleared_stops(agent, entry))):
                found.append(f"agent {agent}: cleared stop {stop} isn't signed by its owner")
    for kind in KINDS:
        entry = ctx.approvals.get(kind)
        if entry is None and kind in OPTIONAL_KINDS:
            continue
        why = "no approval" if not isinstance(entry, dict) else ctx.why_not(kind, kind, entry)
        if why:
            found.append(f"{kind}: {why}")
    return found


def unsigned_by(registry_dir: Path, person: str) -> list[tuple[str, str]]:
    """The (kind, item) approvals this person's signature is needed on and not yet given: as an
    owner they must sign, or as a risk approver where one is still needed."""
    ctx = _Context(registry_dir)
    ctx.provisional = True
    if ctx.people is None or person not in ctx.people:
        return []
    risk = ctx.people[person].get("risk_approver") is True
    items = [("agent", a, e) for a, e in ctx.agents().items()]
    items += [(k, k, ctx.approvals.get(k)) for k in KINDS]
    todo = []
    for kind, item, entry in items:
        if not isinstance(entry, dict):
            continue
        try:
            owners, needs_risk = ctx.required(kind, item, entry)
            signed = ctx.signers(kind, item, entry)
        except Exception:
            continue
        if person in signed:
            continue
        if person in owners or (risk and needs_risk and person not in owners):
            todo.append((kind, item))
    return todo
