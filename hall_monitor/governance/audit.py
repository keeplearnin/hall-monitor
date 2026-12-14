"""Tamper-evident audit log: append-only, hash-chained, in SQLite.

Each entry's hash covers its own fields and the previous entry's hash, so changing, deleting
or reordering any entry breaks every hash after it, and `verify` reports where. Database
triggers refuse UPDATE and DELETE, so nothing is changed by accident.

What this does not do on its own: someone with write access to the file can drop the triggers
and rewrite the whole chain consistently. The defence is to copy the chain head (`head`) to
somewhere they can't change, and verify against that copy (`verify(expect=...)`). Entries hold
IDs, hashes and decisions, never claim text, so no personal data goes into a log that can't
be edited.
"""

from __future__ import annotations

import functools
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from hall_monitor.governance.deployment import in_deployment

GENESIS_HASH = "0" * 64
DEFAULT_AUDIT_DB = Path(__file__).resolve().parents[2] / "var" / "audit.sqlite"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    seq INTEGER PRIMARY KEY,
    recorded_at TEXT NOT NULL,
    claim_id TEXT NOT NULL,
    event TEXT NOT NULL,
    actor TEXT NOT NULL,
    payload TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL UNIQUE,
    entry_mac TEXT
);
CREATE TABLE IF NOT EXISTS evidence (
    sha256 TEXT PRIMARY KEY,
    body TEXT NOT NULL
);
"""
# The triggers, as sqlite_master keeps them (without IF NOT EXISTS): verify compares the stored
# SQL with these, so a same-named trigger that does something else is reported.
_TRIGGER_SQL = {
    "audit_log_no_update": "CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log\n"
    "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END",
    "audit_log_no_delete": "CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log\n"
    "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END",
    "evidence_no_update": "CREATE TRIGGER evidence_no_update BEFORE UPDATE ON evidence\n"
    "BEGIN SELECT RAISE(ABORT, 'evidence is content-addressed and never changes'); END",
}
_SCHEMA += "".join(
    sql.replace("CREATE TRIGGER ", "CREATE TRIGGER IF NOT EXISTS ", 1) + ";\n"
    for sql in _TRIGGER_SQL.values()
)


def _normal_sql(sql: str) -> str:
    return " ".join(sql.split()).rstrip(";").strip()


def canonical(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def entry_hash(
    seq: int, recorded_at: str, claim_id: str, event: str, actor: str, payload: str, prev: str
) -> str:
    return sha256(
        canonical(
            {
                "seq": seq,
                "recorded_at": recorded_at,
                "claim_id": claim_id,
                "event": event,
                "actor": actor,
                "payload": payload,
                "prev_hash": prev,
            }
        )
    )


@dataclass(frozen=True)
class ChainHead:
    seq: int
    entry_hash: str


@dataclass
class Verification:
    ok: bool
    entries: int
    head: ChainHead | None
    problems: list[str] = field(default_factory=list)
    # Evidence packs the log refers to that are no longer stored (erased, for example under a
    # data-protection request). Not tampering: their hashes are still in the chain.
    evidence_erased: list[str] = field(default_factory=list)
    # Requests whose signed HR decision record (RECORD_EVENTS) is no longer stored: erased or
    # deleted. The log keeps only its keyed hash, so verify can't tell which; it lists them here.
    decision_records_erased: list[str] = field(default_factory=list)
    # Entries written before the log was keyed (up to the migration entry): they carry no MAC,
    # and are counted here rather than reported, since nothing could have keyed them.
    unkeyed_before_keying: int = 0


class AlreadyRecorded(RuntimeError):
    """An event that may happen once per claim (a final decision) is already in the log."""


class EvidenceChanged(RuntimeError):
    pass


def evidence_body(pack: dict) -> str:
    """The stored form of an evidence pack; its SHA-256 is the pack's hash
    (claims.approval.evidence_sha256)."""
    return json.dumps(pack, sort_keys=True)


TRIGGERS = tuple(_TRIGGER_SQL)
# Entries that point at stored evidence: a claim's pack, a never-sent draft
# (complaints/drafts.py), and, in a log written before the HR leave example was retired
# (2026-12-01), a leave request's pack. Nothing writes that one now; verify still checks it, so
# an old log's packs can't be changed unnoticed (review 52).
EVIDENCE_EVENTS = ("evidence_pack", "draft_stored", "leave_evidence")
# Entries that point at a stored signed record by a keyed hash of its SHA-256 (decision_hmac),
# which verify finds by that hash: the retired HR example's signed leave decisions, in logs
# written before 2026-12-01. Kept for the same reason.
RECORD_EVENTS = ("leave_decision",)


def _evidence_ref(payload: str) -> str | None:
    """The evidence hash an evidence entry refers to, or None if the entry is malformed."""
    try:
        digest = json.loads(payload)["evidence_sha256"]
    except (ValueError, KeyError, TypeError):
        return None
    return digest if isinstance(digest, str) else None


KEY_ENV = "HALL_MONITOR_AUDIT_KEY"


# The shortest audit key a deployment accepts: 32 characters (a 32-byte key in hex is 64).
MIN_DEPLOYMENT_KEY_LENGTH = 32


class AuditKeyError(RuntimeError):
    """A deployment opened the audit log for writing without a key from the environment."""


def _deployment_key() -> bytes | None:
    """In a deployment, the key comes from the environment (a secrets manager) or not at all: a
    key file beside the log is readable by anyone who can read the log, so its MACs would
    protect nothing (P0-3a). A key too short to be a real secret counts as none."""
    value = os.getenv(KEY_ENV, "")
    return value.encode() if len(value) >= MIN_DEPLOYMENT_KEY_LENGTH else None


def _load_key(path: Path, create: bool) -> bytes | None:
    """The key for keyed hashes: from the environment (a secrets manager in production), else,
    outside a deployment only, a file beside the log, created owner-only on first use."""
    if in_deployment():
        return _deployment_key()
    if os.getenv(KEY_ENV):
        return os.environ[KEY_ENV].encode()
    key_file = path.parent / "audit.key"
    if key_file.exists():
        return key_file.read_bytes()
    if not create:
        return None
    key = secrets.token_hex(32).encode()
    fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    return key


# The entry recording that a log from before entries were keyed was migrated (AuditLog._migrate).
KEYED_EVENT = "audit_log_keyed"
KEYED_LOG_ID = "audit-log"
NO_KEY = "no audit key"


def entry_mac(key: bytes, digest: str) -> str:
    """A keyed MAC over an entry's hash. The chain shows an entry wasn't changed or removed;
    the MAC shows it was written by something holding the audit key, so an entry appended
    straight into the file, correctly chained, still fails verification (review 57). It uses a
    key derived for this purpose alone: with the audit key itself, a keyed hash of a reason
    chosen to read "audit-entry:<hash>" would be a valid MAC (re-review 57)."""
    mac_key = hmac.new(key, b"hall-monitor audit entry MAC key", hashlib.sha256).digest()
    return hmac.new(mac_key, digest.encode(), hashlib.sha256).hexdigest()


def owner_only(path: Path) -> None:
    """Create the file readable and writable by its owner only, if it doesn't exist yet. The
    logs and checkpoints hold hashes, IDs and (checkpoints) claim text; no other account on the
    host should read them (review 57)."""
    try:
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        pass


def _locked(method):
    """Run a method under the log's lock: the connection is shared by threads, and a read
    must never see another thread's half-written entry."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


class AuditLog:
    """One connection shared by threads; every read and write takes the same lock.

    read_only=True opens the file without creating or changing anything, for inspection: verify
    then also reports triggers someone removed, which a normal open would quietly put back.

    Free text that may hold personal data (an adjuster's reason, a critic's issue) is stored as
    a keyed hash (HMAC-SHA256), so it can be matched by someone holding the key but not
    confirmed by guessing the text and hashing it. (A final decision's signature, which covers
    the reason, is logged too and can confirm a guess with the public key: HM-06 gap.)
    """

    def __init__(self, path: Path = DEFAULT_AUDIT_DB, *, read_only: bool = False):
        if not read_only and in_deployment() and _deployment_key() is None:
            # Refused before anything is created: a log written without the deployment's key
            # couldn't be verified by it.
            raise AuditKeyError(
                f"a deployment writes the audit log only with {KEY_ENV} set to a key of at least "
                f"{MIN_DEPLOYMENT_KEY_LENGTH} characters from its secrets manager; a key file "
                "beside the log is not used"
            )
        self.path = path
        self._lock = threading.RLock()
        if read_only:
            self._db = sqlite3.connect(
                f"{path.resolve().as_uri()}?mode=ro",
                uri=True,
                check_same_thread=False,
                isolation_level=None,
            )
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            owner_only(path)
            self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            self._db.executescript(_SCHEMA)
        self._key = _load_key(path, create=not read_only)
        if not read_only:
            self._migrate()

    def _migrate(self) -> None:
        """Give a log from before entries were keyed its MAC column, once, under the write lock
        (two processes opening it at once mustn't both add it), and record how far its unkeyed
        entries go in a keyed entry, so verify can tell them from a later forged append."""
        if self._has_mac_column():
            return
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                through = None
                if not self._has_mac_column():
                    self._db.execute("ALTER TABLE audit_log ADD COLUMN entry_mac TEXT")
                    through = self._db.execute("SELECT MAX(seq) FROM audit_log").fetchone()[0]
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        if through:
            self.append(KEYED_LOG_ID, KEYED_EVENT, "audit_log", {"unkeyed_through": through})

    def _has_mac_column(self) -> bool:
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(audit_log)")}
        return "entry_mac" in columns

    def keyed_hash(self, text: str) -> str:
        if self._key is None:
            raise RuntimeError(f"no audit key available: set {KEY_ENV}")
        return hmac.new(self._key, text.encode(), hashlib.sha256).hexdigest()

    def close(self) -> None:
        self._db.close()

    def append(
        self,
        claim_id: str,
        event: str,
        actor: str,
        payload: dict,
        *,
        once: bool = False,
        once_per: str | None = None,
    ) -> ChainHead:
        """Add an entry. With once, refuse (AlreadyRecorded) if the claim already has this
        event, checked inside the same write transaction, so two processes deciding the same
        claim at the same moment can't both record a decision. With once_per (a payload field),
        refuse only if the claim already has this event with the same value in that field: once
        per version, say, where the event may recur."""
        body = canonical(payload)
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                if once and self._first(claim_id, event) is not None:
                    raise AlreadyRecorded(f"{claim_id} already has a {event} in the audit log")
                if (
                    once_per is not None
                    and self._db.execute(
                        "SELECT 1 FROM audit_log WHERE claim_id = ? AND event = ?"
                        " AND json_extract(payload, ?) = ? LIMIT 1",
                        (claim_id, event, f"$.{once_per}", payload[once_per]),
                    ).fetchone()
                ):
                    raise AlreadyRecorded(
                        f"{claim_id} already has a {event} for this {once_per} in the audit log"
                    )
                row = self._db.execute(
                    "SELECT seq, entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1"
                ).fetchone()
                seq, prev = (row[0] + 1, row[1]) if row else (1, GENESIS_HASH)
                recorded_at = datetime.now(UTC).isoformat(timespec="microseconds")
                digest = entry_hash(seq, recorded_at, claim_id, event, actor, body, prev)
                if self._key is None:
                    raise RuntimeError(f"no audit key available: set {KEY_ENV}")
                self._db.execute(
                    "INSERT INTO audit_log (seq, recorded_at, claim_id, event, actor, payload,"
                    " prev_hash, entry_hash, entry_mac) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        seq,
                        recorded_at,
                        claim_id,
                        event,
                        actor,
                        body,
                        prev,
                        digest,
                        entry_mac(self._key, digest),
                    ),
                )
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return ChainHead(seq, digest)

    def put_evidence(self, pack: dict) -> str:
        """Store an evidence pack under its own hash and return the hash. The log entry that
        refers to it carries the same hash, so a changed pack can't go unnoticed; deleting one
        (erasure) is allowed and shows up in verify as erased, not as tampering."""
        body = evidence_body(pack)
        digest = sha256(body)
        with self._lock:
            self._db.execute("INSERT OR IGNORE INTO evidence VALUES (?, ?)", (digest, body))
        return digest

    @_locked
    def erase_evidence(self, digest: str) -> None:
        """Delete a stored record: an erasure, or one whose write lost a race and that no entry
        refers to. The chain is untouched; verify reports a referenced pack as erased."""
        self._db.execute("DELETE FROM evidence WHERE sha256 = ?", (digest,))

    @_locked
    def get_evidence(self, digest: str) -> dict | None:
        """The stored pack, or None if it isn't stored. Raises EvidenceChanged if it no longer
        matches its hash."""
        row = self._db.execute("SELECT body FROM evidence WHERE sha256 = ?", (digest,)).fetchone()
        if row is None:
            return None
        if sha256(row[0]) != digest:
            raise EvidenceChanged(f"evidence pack {digest[:12]} was changed after it was stored")
        return json.loads(row[0])

    def _first(self, claim_id: str, event: str) -> tuple[int, str] | None:
        return self._db.execute(
            "SELECT seq, payload FROM audit_log WHERE claim_id = ? AND event = ?"
            " ORDER BY seq LIMIT 1",
            (claim_id, event),
        ).fetchone()

    @_locked
    def has(self, claim_id: str, event: str) -> bool:
        return self._first(claim_id, event) is not None

    def _rows(self, claim_id: str, event: str, limit: int) -> list[tuple]:
        """(seq, payload, entry_hash, entry_mac) of a claim's entries of one kind, in order."""
        mac = "entry_mac" if self._has_mac_column() else "NULL"
        return self._db.execute(
            f"SELECT seq, payload, entry_hash, {mac} FROM audit_log WHERE claim_id = ?"
            " AND event = ? ORDER BY seq LIMIT ?",
            (claim_id, event, limit),
        ).fetchall()

    @_locked
    def final_decision(self, claim_id: str) -> dict | None:
        """The final decision the log recorded for a claim (there is at most one), only if it
        was written with this log's key. Raises EvidenceChanged if the claim's final-decision
        entry wasn't: a row written into the file without the key can't make a claim read as
        decided (review 67)."""
        rows = self._rows(claim_id, "final_decision", 1)
        if not rows:
            return None
        seq, payload, digest, mac = rows[0]
        if not self._authentic(seq, digest, mac):
            raise EvidenceChanged(
                f"the final decision recorded for {claim_id} wasn't written with the audit key"
            )
        return json.loads(payload)

    def _evidence_entry(self, claim_id: str) -> tuple[int, str] | None:
        rows = self._rows(claim_id, "evidence_pack", 2)
        if len(rows) > 1:
            # Triage records at most one pack per claim (the append is once-only), so a second
            # was appended by something else: trust neither.
            raise EvidenceChanged(f"more than one evidence pack is recorded for {claim_id}")
        if not rows:
            return None
        seq, payload, digest, mac = rows[0]
        # Only an entry written with the key vouches for the pack, and for the result and
        # claim it records (review 67), as only a keyed submission does (review 58).
        if not self._authentic(seq, digest, mac):
            raise EvidenceChanged(
                f"the evidence pack recorded for {claim_id} wasn't written with the audit key"
            )
        return seq, payload

    @_locked
    def evidence_payload(self, claim_id: str) -> dict | None:
        """The keyed evidence-pack entry's payload (the rollout mode, the hashes), or None.
        Raises EvidenceChanged as evidence_hash does."""
        row = self._evidence_entry(claim_id)
        payload = json.loads(row[1]) if row else None
        return payload if isinstance(payload, dict) else None

    @_locked
    def evidence_hash(self, claim_id: str, *, strict: bool = True) -> str | None:
        """The hash of the evidence pack recorded at the claim's triage. Raises EvidenceChanged
        if more than one is recorded: an entry appended later can't replace it. strict=False
        returns the first one regardless, for showing an adjuster what triage stored."""
        if not strict:
            row = self._first(claim_id, "evidence_pack")
            return _evidence_ref(row[1]) if row else None
        row = self._evidence_entry(claim_id)
        return _evidence_ref(row[1]) if row else None

    def _unkeyed_through(self) -> int:
        """How far a migrated log's unkeyed entries go, as its first keyed migration entry
        records; 0 for a log keyed from the start."""
        if self._key is None or not self._has_mac_column():
            return 0
        row = self._db.execute(
            "SELECT seq, payload, entry_hash, entry_mac FROM audit_log WHERE event = ?"
            " ORDER BY seq LIMIT 1",
            (KEYED_EVENT,),
        ).fetchone()
        if row is None or row[3] is None:
            return 0
        if not hmac.compare_digest(str(row[3]), entry_mac(self._key, row[2])):
            return 0
        try:
            value = json.loads(row[1]).get("unkeyed_through")
        except (ValueError, AttributeError):
            return 0
        return value if type(value) is int and 0 < value < row[0] else 0

    def _authentic(self, seq: int, digest: str, mac: str | None) -> bool:
        """Written with this log's key, or before the log was keyed."""
        if self._key is None:
            return False
        if mac is None:
            return seq <= self._unkeyed_through()
        return hmac.compare_digest(str(mac), entry_mac(self._key, digest))

    @_locked
    def submitted_claim(self, claim_id: str) -> dict | None:
        """The submission the claim's triage rests on: the latest claim_submitted entry before
        its evidence pack (a triage restarted after a crash submits the claim again), and only
        if it was written with this log's key or before the log was keyed. None otherwise: an
        entry appended later, or one written into the file without the key, never counts."""
        pack = self._evidence_entry(claim_id)
        mac = "entry_mac" if self._has_mac_column() else "NULL"
        row = self._db.execute(
            f"SELECT seq, payload, entry_hash, {mac} FROM audit_log WHERE claim_id = ?"
            " AND event = 'claim_submitted' AND seq < ? ORDER BY seq DESC LIMIT 1",
            (claim_id, pack[0] if pack else 2**63 - 1),
        ).fetchone()
        if row is None or not self._authentic(row[0], row[2], row[3]):
            return None
        payload = json.loads(row[1])
        return payload if isinstance(payload, dict) else None

    @_locked
    def result_hash(self, claim_id: str) -> str | None:
        """The hash of the triage result the claim's evidence pack was built from: recorded in
        the pack's entry, or, in a log written before it was, the latest result logged before
        the pack (a restarted triage records another). Never one appended after."""
        pack = self._evidence_entry(claim_id)
        if pack is not None and (recorded := json.loads(pack[1]).get("result_sha256")):
            return recorded
        mac = "entry_mac" if self._has_mac_column() else "NULL"
        row = self._db.execute(
            f"SELECT seq, payload, entry_hash, {mac} FROM audit_log WHERE claim_id = ?"
            " AND event = 'triage_result' AND seq < ? ORDER BY seq DESC LIMIT 1",
            (claim_id, pack[0] if pack else 2**63 - 1),
        ).fetchone()
        if row is None or not self._authentic(row[0], row[2], row[3]):
            return None
        return json.loads(row[1]).get("result_sha256")

    @_locked
    def documents_recorded(self, documents_hmac: str, except_claim: str) -> bool:
        """Whether a triage result for any claim but except_claim recorded these documents."""
        row = self._db.execute(
            "SELECT 1 FROM audit_log WHERE event = 'triage_result' AND claim_id != ?"
            " AND json_extract(payload, '$.documents_hmac') = ? LIMIT 1",
            (except_claim, documents_hmac),
        ).fetchone()
        return row is not None

    @_locked
    def head(self) -> ChainHead | None:
        row = self._db.execute(
            "SELECT seq, entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        return ChainHead(*row) if row else None

    @_locked
    def entries(self, claim_id: str | None = None) -> list[dict]:
        """Every entry, or a claim's, in order. Each carries `keyed`: whether it was written with
        this log's key (or before the log was keyed), or None when no key is available here
        to tell; readers that act on an entry count only keyed ones (review 67)."""
        mac = "entry_mac" if self._has_mac_column() else "NULL"
        query = "SELECT seq, recorded_at, claim_id, event, actor, payload, prev_hash, entry_hash"
        query += f", {mac} FROM audit_log" + (" WHERE claim_id = ?" if claim_id else "")
        query += " ORDER BY seq"
        rows = self._db.execute(query, (claim_id,) if claim_id else ()).fetchall()
        keys = (
            "seq",
            "recorded_at",
            "claim_id",
            "event",
            "actor",
            "payload",
            "prev_hash",
            "entry_hash",
        )
        return [
            dict(zip(keys, r[:8], strict=True))
            | {
                "payload": json.loads(r[5]),
                "keyed": None if self._key is None else self._authentic(r[0], r[7], r[8]),
            }
            for r in rows
        ]

    @_locked
    def verify(self, expect: ChainHead | None = None) -> Verification:
        """Recompute the chain. `expect` is a head copied out earlier: it must still be in it."""
        rows = self._db.execute(
            "SELECT seq, recorded_at, claim_id, event, actor, payload, prev_hash, entry_hash"
            " FROM audit_log ORDER BY seq"
        ).fetchall()
        problems: list[str] = []
        prev, expected_seq = GENESIS_HASH, 1
        hashes: dict[int, str] = {}
        for seq, recorded_at, claim_id, event, actor, payload, prev_hash, digest in rows:
            if seq != expected_seq:
                problems.append(f"entry {expected_seq} is missing (next entry is {seq})")
            if prev_hash != prev:
                problems.append(f"entry {seq} doesn't follow the entry before it")
            if entry_hash(seq, recorded_at, claim_id, event, actor, payload, prev_hash) != digest:
                problems.append(f"entry {seq} was changed after it was written")
            hashes[seq] = digest
            prev, expected_seq = digest, seq + 1
        unkeyed = self._check_macs(problems)
        finals: dict[str, int] = {}
        for _, _, claim_id, event, _, _, _, _ in rows:
            if event == "final_decision":
                finals[claim_id] = finals.get(claim_id, 0) + 1
        for claim_id, count in sorted(finals.items()):
            if count > 1:
                # The workflow records one, inside a transaction; a second can only have been
                # written around it.
                problems.append(f"{claim_id} has more than one final decision ({count})")
        if expect is not None and hashes.get(expect.seq) != expect.entry_hash:
            problems.append(
                f"the anchored head (entry {expect.seq}, {expect.entry_hash[:12]}) is not in the "
                "chain: it was rewritten or truncated"
            )
        present = dict(
            self._db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'")
        )
        for name, expected in _TRIGGER_SQL.items():
            if name not in present:
                problems.append(
                    f"trigger {name} is missing: entries could have been changed in place"
                )
            elif _normal_sql(present[name] or "") != _normal_sql(expected):
                problems.append(
                    f"trigger {name} isn't the expected one: entries could have been changed "
                    "in place"
                )
        erased = []
        for seq, _, _, event, _, payload, _, _ in rows:
            if event not in EVIDENCE_EVENTS:
                continue
            digest = _evidence_ref(payload)
            if digest is None:
                problems.append(f"entry {seq}: {event} entry is malformed")
                continue
            try:
                if self.get_evidence(digest) is None:
                    erased.append(digest)
            except EvidenceChanged as exc:
                problems.append(f"entry {seq}: {exc}")
            except ValueError:  # stored under its hash, but not a readable pack
                problems.append(f"entry {seq}: evidence pack {digest[:12]} can't be read")
        records_erased = self._check_records(rows, problems)
        head = ChainHead(rows[-1][0], rows[-1][7]) if rows else None
        return Verification(
            ok=not problems,
            entries=len(rows),
            head=head,
            problems=problems,
            evidence_erased=erased,
            decision_records_erased=records_erased,
            unkeyed_before_keying=unkeyed,
        )

    def _check_macs(self, problems: list[str]) -> int:
        """Every entry must carry a MAC made with this log's key (review 57), except those
        written before the log was keyed, as its keyed migration entry records. Returns how
        many of those there are."""
        if self._has_mac_column():
            rows = self._db.execute(
                "SELECT seq, event, payload, entry_hash, entry_mac FROM audit_log ORDER BY seq"
            ).fetchall()
        else:
            rows = [
                (*row, None)
                for row in self._db.execute(
                    "SELECT seq, event, payload, entry_hash FROM audit_log ORDER BY seq"
                )
            ]
        if not rows:
            return 0
        if self._key is None:
            problems.append(
                f"{NO_KEY} to check that entries were written by this system: set {KEY_ENV}"
            )
            return 0

        def keyed(digest, mac) -> bool:
            return mac is not None and hmac.compare_digest(str(mac), entry_mac(self._key, digest))

        through = 0
        for seq, event, payload, digest, mac in rows:
            if event == KEYED_EVENT and keyed(digest, mac):
                try:
                    value = json.loads(payload).get("unkeyed_through")
                except (ValueError, AttributeError):
                    value = None
                if type(value) is int and 0 < value < seq:
                    through = value
                break  # only the first migration entry counts
        unkeyed = 0
        for seq, _, _, digest, mac in rows:
            if mac is None and seq <= through:
                unkeyed += 1
            elif mac is None:
                problems.append(f"entry {seq} carries no MAC: written without the audit key")
            elif not keyed(digest, mac):
                problems.append(f"entry {seq}'s MAC doesn't match: not written with this log's key")
        return unkeyed

    def _check_records(self, rows: list, problems: list[str]) -> list[str]:
        """Signed records the log refers to by keyed hash: each must still be stored unchanged.
        Returns the IDs whose record is no longer stored; adds changed ones to problems."""
        entries = [(r[0], r[2], r[5]) for r in rows if r[3] in RECORD_EVENTS]
        if not entries:
            return []
        if self._key is None:
            problems.append(f"{NO_KEY} to check signed decision records: set {KEY_ENV}")
            return []
        stored = {
            self.keyed_hash(digest): digest
            for (digest,) in self._db.execute("SELECT sha256 FROM evidence")
        }
        missing = []
        for seq, claim_id, payload in entries:
            try:
                ref = json.loads(payload)["decision_hmac"]
            except (ValueError, KeyError, TypeError):
                ref = None
            if not isinstance(ref, str):
                problems.append(f"entry {seq}: signed decision entry is malformed")
            elif ref not in stored:
                missing.append(claim_id)
            else:
                try:
                    self.get_evidence(stored[ref])
                except EvidenceChanged as exc:
                    problems.append(f"entry {seq}: signed decision record: {exc}")
                except ValueError:
                    problems.append(f"entry {seq}: signed decision record can't be read")
        return missing


class EventRecorder:
    """Writes a case's agent and tool calls to the log as they happen, under the case's ID.

    An agent's input hash is keyed (HMAC): an input with few possible values (the claims
    recommendation agent's, say) could be confirmed from a plain hash by guessing. A tool
    result's hash is keyed for the same reason. Each example records its own other events by
    adding a _<event> method (the claims TriageRecorder, in hall_monitor.claims.recorder).
    """

    def __init__(self, log: AuditLog, claim_id: str):
        self.log, self.claim_id = log, claim_id

    def __call__(self, event: str, item) -> None:
        actor, payload = getattr(self, f"_{event}")(item)
        self.log.append(self.claim_id, event, actor, payload)

    def _agent_call(self, call) -> tuple[str, dict]:
        payload = call.model_dump(mode="json")
        payload["input_hmac"] = self.log.keyed_hash(payload.pop("input_sha256"))
        return call.agent_id, payload

    def _tool_call(self, tool) -> tuple[str, dict]:
        # The result went to the agent too, and can have few possible values (a policy with no
        # earlier claims returns only the insured's name), so its hash is keyed as well.
        payload = tool.model_dump(mode="json")
        result = payload.pop("result_sha256")
        payload["result_hmac"] = None if result is None else self.log.keyed_hash(result)
        # A withheld argument value is keyed too: a policy number has few possible values. The
        # hash lives only in memory; a call rebuilt from JSON has none, and records None.
        hashes = tool._withheld_sha256
        payload["argument_hmacs"] = {
            name: self.log.keyed_hash(hashes[name]) if name in hashes else None
            for name in payload.pop("arguments_withheld")
        }
        return tool.actor, payload
