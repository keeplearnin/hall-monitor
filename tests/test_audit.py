"""The hash-chained audit log: append-only, tamper-evident, and what the workflow writes."""

import hashlib
import json
import sqlite3
import threading

import pytest
from langgraph.types import Command

from hall_monitor.claims.approval import AdjusterDecision
from hall_monitor.claims.data import iter_claims, load_ground_truth, load_policy_wording
from hall_monitor.claims.gateway import claims_gateway
from hall_monitor.claims.models import NextStep
from hall_monitor.claims.workflow import open_workflow
from hall_monitor.governance.audit import GENESIS_HASH, AuditLog, ChainHead, entry_hash
from hall_monitor.registry import Registry
from tests.fakes import TEST_REGISTRY_DIR, fake_client, outputs_from_truth, signed_decision

CLAIMS = {c.claim_id: c for c in iter_claims()}
REGISTRY = Registry.from_dir(TEST_REGISTRY_DIR)
GATEWAY = claims_gateway(REGISTRY)


@pytest.fixture
def log(tmp_path):
    log = AuditLog(tmp_path / "audit.sqlite")
    for n in range(1, 6):
        log.append(f"claim_00{n}", "agent_call", "intake", {"n": n})
    yield log
    log.close()


def _raw(log: AuditLog) -> sqlite3.Connection:
    """A direct connection, as someone with file access would have, triggers dropped."""
    db = sqlite3.connect(log.path, isolation_level=None)
    db.executescript("DROP TRIGGER audit_log_no_update; DROP TRIGGER audit_log_no_delete;")
    return db


def test_a_clean_chain_verifies(log):
    result = log.verify()
    assert result.ok and result.entries == 5 and result.problems == []
    assert result.head == log.head()
    assert log.entries()[0]["prev_hash"] == GENESIS_HASH


def test_updates_and_deletes_are_refused(log):
    db = sqlite3.connect(log.path)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.execute("UPDATE audit_log SET payload = '{}' WHERE seq = 2")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.execute("DELETE FROM audit_log WHERE seq = 2")


def test_a_changed_entry_is_detected(log):
    _raw(log).execute("UPDATE audit_log SET payload = '{\"n\":99}' WHERE seq = 3")
    result = log.verify()
    assert not result.ok
    assert "entry 3 was changed after it was written" in result.problems


def test_a_deleted_entry_is_detected(log):
    _raw(log).execute("DELETE FROM audit_log WHERE seq = 3")
    problems = log.verify().problems
    assert "entry 3 is missing (next entry is 4)" in problems
    assert "entry 4 doesn't follow the entry before it" in problems


def test_reordering_is_detected(log):
    db = _raw(log)
    db.execute("UPDATE audit_log SET claim_id = 'swap' WHERE seq = 2")
    db.execute("UPDATE audit_log SET claim_id = 'claim_002' WHERE seq = 4")
    assert not log.verify().ok


def _rewrite(log: AuditLog, key: bytes | None) -> None:
    """Change entry 3 and recompute every hash after it (and, given the key, every MAC)."""
    from hall_monitor.governance.audit import entry_mac

    db = _raw(log)
    db.execute("UPDATE audit_log SET payload = '{\"n\":99}' WHERE seq = 3")
    rows = db.execute(
        "SELECT seq, recorded_at, claim_id, event, actor, payload FROM audit_log ORDER BY seq"
    ).fetchall()
    prev = GENESIS_HASH
    for seq, at, cid, event, actor, payload in rows:  # recompute every hash
        digest = entry_hash(seq, at, cid, event, actor, payload, prev)
        mac = entry_mac(key, digest) if key else None
        db.execute(
            "UPDATE audit_log SET prev_hash = ?, entry_hash = ?, entry_mac = ? WHERE seq = ?",
            (prev, digest, mac, seq),
        )
        prev = digest
    AuditLog(log.path).close()  # a careful attacker puts the triggers back


def test_a_consistent_rewrite_without_the_key_is_caught_by_the_macs(log):
    _rewrite(log, key=None)
    assert any("carries no MAC" in p for p in log.verify().problems)


def test_a_consistent_rewrite_with_the_key_is_caught_only_by_an_anchor(log):
    """Someone holding the audit key too: so keep it in a secrets manager, not beside the log."""
    anchor = log.head()  # copied somewhere the attacker can't reach
    _rewrite(log, key=log._key)
    assert log.verify().ok  # internally consistent: the chain and MACs alone can't tell
    result = log.verify(expect=anchor)
    assert not result.ok and "anchored head" in result.problems[0]


def test_verify_accepts_a_matching_anchor(log):
    anchor = log.head()
    log.append("claim_006", "agent_call", "intake", {"n": 6})  # the log keeps growing
    assert log.verify(expect=ChainHead(anchor.seq, anchor.entry_hash)).ok


# --- What the workflow writes -----------------------------------------------------------


def _workflow(tmp_path, claim_id=None):
    client = fake_client(outputs_from_truth(load_ground_truth(claim_id))) if claim_id else None
    return open_workflow(
        tmp_path / "checkpoints.sqlite",
        audit_db=tmp_path / "audit.sqlite",
        registry=REGISTRY,
        gateway=GATEWAY,
        wording=load_policy_wording(),
        client=client,
    )


def test_an_automatic_claim_leaves_a_complete_trail(tmp_path):
    with _workflow(tmp_path, "claim_001") as workflow:
        workflow.submit(CLAIMS["claim_001"])
        entries = workflow.audit.entries("claim_001")
        assert workflow.audit.verify().ok

    events = [e["event"] for e in entries]
    assert events[0] == "claim_submitted"
    specialists = [
        e["actor"]
        for e in entries
        if e["event"] == "agent_call" and e["actor"] != "claims_supervisor"
    ]
    assert specialists == ["intake", "coverage_check", "risk_fraud", "critic", "recommendation"]
    # The supervisor chose each step and finished; every choice is in the trail (ADR 0028).
    steps = [e["payload"] for e in entries if e["event"] == "supervisor_step"]
    assert [s["action"] for s in steps][-1] == "finish" and len(steps) == 6
    assert "tool_call" in events and "triage_result" in events and "evidence_pack" in events
    assert events[-1] == "final_decision" and entries[-1]["actor"] == "auto"


def test_an_adjuster_decision_and_a_rejection_are_both_recorded(tmp_path):
    with _workflow(tmp_path, "claim_003") as workflow:
        status = workflow.submit(CLAIMS["claim_003"])  # pays 6,480: needs a person
    pay = {
        "next_step": NextStep.PAY,
        "payout_usd": 6480.0,
        "evidence_sha256": status["evidence_sha256"],
    }
    with _workflow(tmp_path) as workflow:
        # adj-101's authority is 5,000: rejected. adj-201 may approve it.
        workflow.decide("claim_003", signed_decision("claim_003", adjuster_id="adj-101", **pay))
        workflow.decide("claim_003", signed_decision("claim_003", adjuster_id="adj-201", **pay))
        entries = workflow.audit.entries("claim_003")
        assert workflow.audit.verify().ok

    rejected = [e for e in entries if e["event"] == "decision_rejected"]
    assert len(rejected) == 1 and rejected[0]["actor"] == "adjuster:adj-101"
    assert "authority" in rejected[0]["payload"]["rejected_because"]
    final = entries[-1]
    assert final["event"] == "final_decision" and final["actor"] == "adjuster:adj-201"
    assert final["payload"]["evidence_sha256"] == status["evidence_sha256"]


def test_the_log_holds_no_claim_text(tmp_path):
    claim = CLAIMS["claim_016"]  # a medical claim with a blood-alcohol reading
    with _workflow(tmp_path, "claim_016") as workflow:
        workflow.submit(claim)
        everything = str(workflow.audit.entries())
    assert claim.narrative[:40] not in everything
    assert "blood alcohol" not in everything


def test_the_log_keeps_each_agent_s_input_as_a_keyed_hash(tmp_path):
    """The recommendation agent is sent a structured summary with few possible values, so a
    plain hash of its input could be confirmed by guessing; the log keys it (HMAC)."""
    with _workflow(tmp_path, "claim_004") as workflow:
        workflow.submit(CLAIMS["claim_004"])
        result = workflow.app.get_state(workflow._config("claim_004")).values["result"]
        logged = [
            e["payload"] for e in workflow.audit.entries("claim_004") if e["event"] == "agent_call"
        ]
        plain = [c["input_sha256"] for c in result["agent_calls"]]
        assert len(logged) == len(plain) > 0
        assert all("input_sha256" not in c for c in logged)
        assert [c["input_hmac"] for c in logged] == [workflow.audit.keyed_hash(h) for h in plain]
        everything = str(workflow.audit.entries())
    assert not [h for h in plain if h in everything]  # under any event, not just agent_call


def test_a_tool_result_hash_can_t_confirm_the_insured_s_name(tmp_path):
    """Tool results go to the agent too. For a policy with no earlier claims, claims_history
    returns only the insured's name, so a plain hash of the result could be confirmed from a
    list of names; the log keys it."""
    from hall_monitor.claims.data import load_policy_records
    from hall_monitor.claims.recorder import TriageRecorder

    def name_only(name: str) -> str:
        body = json.dumps({"found": True, "insured_name": name, "claims": []}, sort_keys=True)
        return hashlib.sha256(body.encode()).hexdigest()

    for policy, record in load_policy_records().items():
        calls = []
        GATEWAY.call("risk_fraud", "claims_history", {"policy_number": policy}, calls, policy)
        if calls[-1].result_sha256 == name_only(record.insured_name):
            break
    else:
        pytest.fail("no policy without earlier claims")
    log = AuditLog(tmp_path / "audit.sqlite")
    TriageRecorder(log, "claim_x")("tool_call", calls[-1])
    payload = log.entries("claim_x")[-1]["payload"]
    assert name_only(record.insured_name) not in str(log.entries())
    assert payload["result_hmac"] == log.keyed_hash(name_only(record.insured_name))


def test_no_plain_hash_of_a_claims_agent_s_input_reaches_a_trace(tmp_path, monkeypatch):
    from hall_monitor import tracing

    sent = []
    monkeypatch.setattr(tracing, "update_span", lambda **kw: sent.append(kw))
    with _workflow(tmp_path, "claim_004") as workflow:
        workflow.submit(CLAIMS["claim_004"])
    assert sent and all("input_sha256" not in kw["metadata"] for kw in sent)


def test_the_log_keeps_the_adjusters_reason_as_a_hash(tmp_path):
    reason = "Crohn's medication changed 43 days before purchase (5.1)."
    with _workflow(tmp_path, "claim_004") as workflow:
        status = workflow.submit(CLAIMS["claim_004"])
        decision = signed_decision(
            "claim_004",
            adjuster_id="adj-101",
            next_step=NextStep.DENY,
            payout_usd=0,
            reason=reason,
            evidence_sha256=status["evidence_sha256"],
        )
        assert workflow.decide("claim_004", decision)["final"]["reason"] == reason
        everything = str(workflow.audit.entries())
        final = workflow.audit.entries("claim_004")[-1]["payload"]
    assert "Crohn" not in everything and "Jordan Avery" not in everything
    assert final["signature"] == decision.signature
    # Keyed, so guessing the reason and hashing it can't confirm it.
    assert "reason_sha256" not in final
    assert final["reason_hmac"] != hashlib.sha256(reason.encode()).hexdigest()
    assert final["reason_hmac"] == workflow.audit.keyed_hash(reason)


def test_evidence_is_stored_by_hash_and_checked_by_verify(tmp_path):
    with _workflow(tmp_path, "claim_004") as workflow:
        status = workflow.submit(CLAIMS["claim_004"])
        digest = status["evidence_sha256"]
        assert workflow.audit.get_evidence(digest) == status["evidence"]
        log = workflow.audit

        db = sqlite3.connect(log.path, isolation_level=None)
        db.execute("DROP TRIGGER evidence_no_update")
        db.execute("UPDATE evidence SET body = replace(body, 'deny', 'pay')")
        result = log.verify()
        assert not result.ok
        assert any("was changed after it was stored" in p for p in result.problems)

        db.execute("DELETE FROM evidence")  # erasure: allowed, reported, not tampering
        db.close()
        AuditLog(log.path).close()  # the dropped trigger is back
        result = log.verify()
        assert result.ok and result.evidence_erased == [digest]


def test_read_only_verify_reports_removed_triggers_and_malformed_entries(log):
    log.append("claim_009", "evidence_pack", "pipeline", {"no": "hash"})
    db = _raw(log)  # drops the triggers
    db.close()
    reader = AuditLog(log.path, read_only=True)
    result = reader.verify()
    reader.close()
    assert any("trigger audit_log_no_update is missing" in p for p in result.problems)
    assert any("evidence_pack entry is malformed" in p for p in result.problems)
    db = sqlite3.connect(log.path)
    triggers = db.execute("SELECT count(*) FROM sqlite_master WHERE type = 'trigger'").fetchone()
    db.close()
    assert triggers[0] == 1  # the read-only open put nothing back (evidence_no_update is untouched)


def test_keyed_hashes_depend_on_the_key(tmp_path, monkeypatch):
    monkeypatch.delenv("HALL_MONITOR_AUDIT_KEY", raising=False)
    first = AuditLog(tmp_path / "a" / "audit.sqlite")
    second = AuditLog(tmp_path / "b" / "audit.sqlite")
    key_file = tmp_path / "a" / "audit.key"
    assert key_file.exists() and key_file.stat().st_mode & 0o077 == 0  # owner-only
    assert first.keyed_hash("x") != second.keyed_hash("x")  # each log has its own key
    reopened = AuditLog(tmp_path / "a" / "audit.sqlite")
    assert reopened.keyed_hash("x") == first.keyed_hash("x")  # and keeps it
    monkeypatch.setenv("HALL_MONITOR_AUDIT_KEY", "k" * 64)
    assert AuditLog(tmp_path / "c" / "audit.sqlite").keyed_hash("x") == AuditLog(
        tmp_path / "d" / "audit.sqlite"
    ).keyed_hash("x")  # a key from the environment (a secrets manager) wins
    for log in (first, second, reopened):
        log.close()


def test_reads_and_writes_from_many_threads_stay_consistent(log):
    errors = []

    def write(n):
        try:
            for i in range(50):
                log.append(f"claim_{n}", "agent_call", "intake", {"i": i})
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    def read():
        try:
            for _ in range(50):
                assert log.verify().ok
                log.entries()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=write, args=(n,)) for n in range(3)]
    threads += [threading.Thread(target=read) for _ in range(3)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert errors == [] and log.verify().ok and log.verify().entries == 5 + 150


def test_verify_checks_an_anchor_at_sequence_zero(log):
    from hall_monitor.audit import main

    path = str(log.path)
    assert main(["--db", path, "verify", "--expect-seq", "0", "--expect-hash", "x" * 64]) == 3


# --- From the whole-repo review (Phase B) -------------------------------------------------


def test_a_rejected_decision_logs_no_names_or_submitted_text(tmp_path):
    """Rejections reach the log as `rejected_because`, so they name adjusters by ID only and
    never repeat what was submitted."""
    marker = "Ana Ruiz passport X1234567"
    with _workflow(tmp_path, "claim_003") as workflow:
        status = workflow.submit(CLAIMS["claim_003"])
        digest = status["evidence_sha256"]
        over_authority = signed_decision(
            "claim_003",
            adjuster_id="adj-101",
            next_step=NextStep.PAY,
            payout_usd=6480.0,
            reason="x" * 30,
            evidence_sha256=digest,
        )
        workflow.decide("claim_003", over_authority)
        unregistered = AdjusterDecision(
            adjuster_id=marker,
            next_step=NextStep.PAY,
            payout_usd=10.0,
            reason="x" * 30,
            evidence_sha256=digest,
        )
        workflow.decide("claim_003", unregistered)
        config = {"configurable": {"thread_id": "claim_003"}}
        workflow.app.invoke(
            Command(resume={"adjuster_id": "adj-101", "notes": marker}), config
        )  # a malformed submission: pydantic would echo the value
        rejections = [
            e for e in workflow.audit.entries("claim_003") if e["event"] == "decision_rejected"
        ]
        everything = str(workflow.audit.entries())
    assert len(rejections) == 3
    assert "Jordan Avery" not in everything
    assert "Ana Ruiz" not in everything and "X1234567" not in everything


def test_the_cli_reports_a_dropped_table_as_tampering(tmp_path, capsys):
    """A log whose table was dropped is tampered with (exit 3), not missing (exit 1)."""
    import sqlite3

    from hall_monitor import audit as audit_cli

    path = tmp_path / "audit.sqlite"
    sqlite3.connect(path).execute("CREATE TABLE other (x)").connection.commit()
    assert audit_cli.main(["--db", str(path), "verify"]) == 3
    assert "audit_log" in capsys.readouterr().out


def test_the_cli_doesnt_call_a_busy_log_tampered(tmp_path, capsys):
    """A log another process holds locked is busy (exit 4), not tampered with (exit 3)."""
    import sqlite3

    from hall_monitor import audit as audit_cli

    path = tmp_path / "audit.sqlite"
    AuditLog(path).close()
    holder = sqlite3.connect(path, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        assert audit_cli.main(["--db", str(path), "verify"]) == 4
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert "busy" in capsys.readouterr().err


def test_the_cli_reports_an_unparseable_entry_as_tampering(tmp_path, capsys):
    import sqlite3

    from hall_monitor import audit as audit_cli

    path = tmp_path / "audit.sqlite"
    log = AuditLog(path)
    log.append("claim_001", "claim_submitted", "channel:email", {"a": 1})
    log.close()
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("DROP TRIGGER IF EXISTS audit_log_no_update")
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
        db.execute(f"DROP TRIGGER {name}")
    db.execute("UPDATE audit_log SET payload = 'not json'")
    db.close()
    assert audit_cli.main(["--db", str(path), "show", "claim_001"]) == 3


@pytest.mark.parametrize("read_only", [False, True], ids=["normal-open", "read-only"])
def test_a_same_named_trigger_that_does_nothing_is_reported(log, read_only):
    """Review finding 19: verify checked only the triggers' names, so a no-op trigger with the
    right name passed (and a normal open's CREATE ... IF NOT EXISTS leaves it in place)."""
    db = _raw(log)
    db.execute("CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log BEGIN SELECT 1; END")
    db.execute("UPDATE audit_log SET actor = 'x' WHERE seq = 1")  # the no-op lets this through
    db.close()
    reader = AuditLog(log.path, read_only=read_only)
    problems = reader.verify().problems
    reader.close()
    assert any("trigger audit_log_no_update isn't the expected one" in p for p in problems)
    assert any("trigger audit_log_no_delete is missing" in p for p in problems) is read_only


def test_the_shipped_triggers_pass_the_check(log):
    assert log.verify().ok


def test_verify_still_checks_a_retired_example_s_pack_and_signed_record(tmp_path):
    """Review 52: a log written before the HR leave example was retired (2026-12-01) still holds
    its evidence packs and signed decision records; verify keeps checking them."""
    import json

    log = AuditLog(tmp_path / "audit.sqlite")
    digest = log.put_evidence({"request": "lr_001", "x": 1})
    log.append("lr_001", "leave_evidence", "system", {"evidence_sha256": digest})
    record = log.put_evidence({"decision": "approve"})
    log.append("lr_001", "leave_decision", "hr:hrs-101", {"decision_hmac": log.keyed_hash(record)})
    triggers = log._db.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name='evidence'"
    ).fetchall()
    for name, _ in triggers:
        log._db.execute(f"DROP TRIGGER {name}")
    changed = json.dumps({"request": "lr_001", "x": 2})
    log._db.execute("UPDATE evidence SET body = ? WHERE sha256 = ?", (changed, digest))
    for _, sql in triggers:
        log._db.execute(sql)
    log.erase_evidence(record)
    result = log.verify()
    assert not result.ok
    assert any("was changed" in p for p in result.problems)
    assert result.decision_records_erased == ["lr_001"]


# --- Review 57: a forged append ------------------------------------------------------------------


def _forge_append(log: AuditLog, claim_id: str, event: str, payload: dict, mac: str | None):
    """Append a correctly chained entry straight into the file, as someone with write access
    but (unless they pass a MAC) without the audit key would."""
    from datetime import UTC, datetime

    from hall_monitor.governance.audit import canonical

    db = sqlite3.connect(log.path, isolation_level=None)
    seq, prev = db.execute("SELECT seq, entry_hash FROM audit_log ORDER BY seq DESC").fetchone()
    seq += 1
    at = datetime.now(UTC).isoformat(timespec="microseconds")
    body = canonical(payload)
    digest = entry_hash(seq, at, claim_id, event, "pipeline", body, prev)
    db.execute(
        "INSERT INTO audit_log (seq, recorded_at, claim_id, event, actor, payload, prev_hash,"
        " entry_hash, entry_mac) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (seq, at, claim_id, event, "pipeline", body, prev, digest, mac),
    )
    return ChainHead(seq, digest)


def test_a_forged_append_without_the_key_fails_verification_even_against_an_anchor(log):
    anchor = log.head()
    _forge_append(
        log, "claim_001", "final_decision", {"decided_by": "auto", "payout_usd": 2400}, None
    )
    result = log.verify(expect=anchor)
    assert not result.ok
    assert any("entry 6" in p and "key" in p for p in result.problems), result.problems


def test_a_forged_append_with_another_key_fails_verification(log):
    import hmac as hmac_module

    head = _forge_append(log, "claim_001", "final_decision", {"decided_by": "auto"}, None)
    del head
    db = sqlite3.connect(log.path, isolation_level=None)
    db.executescript("DROP TRIGGER audit_log_no_update;")
    (digest,) = db.execute("SELECT entry_hash FROM audit_log WHERE seq = 6").fetchone()
    bad = hmac_module.new(b"another key", b"audit-entry:" + digest.encode(), "sha256").hexdigest()
    db.execute("UPDATE audit_log SET entry_mac = ? WHERE seq = 6", (bad,))
    assert any("entry 6" in p for p in log.verify().problems)


def test_entries_written_through_the_log_carry_a_valid_mac(log):
    rows = sqlite3.connect(log.path).execute("SELECT entry_mac FROM audit_log").fetchall()
    assert all(isinstance(m, str) and len(m) == 64 for (m,) in rows)
    assert log.verify().ok


def test_a_second_final_decision_for_a_claim_is_a_problem(log):
    log.append("claim_009", "final_decision", "pipeline", {"decided_by": "auto"})
    db = sqlite3.connect(log.path, isolation_level=None)
    del db
    # Written through the log, so properly keyed, but bypassing the once-only check.
    log.append("claim_009", "final_decision", "pipeline", {"decided_by": "adjuster:adj-201"})
    assert any(
        "claim_009" in p and "more than one final decision" in p for p in log.verify().problems
    )


def test_a_log_from_before_entries_were_keyed_opens_and_says_so(tmp_path):
    path = tmp_path / "old.sqlite"
    db = sqlite3.connect(path, isolation_level=None)
    db.executescript(
        "CREATE TABLE audit_log (seq INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL,"
        " claim_id TEXT NOT NULL, event TEXT NOT NULL, actor TEXT NOT NULL, payload TEXT NOT NULL,"
        " prev_hash TEXT NOT NULL, entry_hash TEXT NOT NULL UNIQUE);"
    )
    digest = entry_hash(1, "2026-11-01T00:00:00+00:00", "c1", "e", "a", "{}", GENESIS_HASH)
    db.execute(
        "INSERT INTO audit_log VALUES (1, '2026-11-01T00:00:00+00:00', 'c1', 'e', 'a', '{}', ?, ?)",
        (GENESIS_HASH, digest),
    )
    db.close()
    log = AuditLog(path)
    log.append("c1", "e2", "a", {})
    result = log.verify()
    assert result.ok, result.problems  # entry 1 predates keying; the migration entry says so
    assert result.unkeyed_before_keying == 1


# --- Re-review 57 ---------------------------------------------------------------------------


def test_no_keyed_hash_equals_an_entry_mac(log):
    """The MAC and the keyed hashes of free text use separate keys, so a reason chosen to be
    "audit-entry:<hash>" can't mint a valid entry MAC."""
    from hall_monitor.governance.audit import entry_mac

    digest = log.head().entry_hash
    assert log.keyed_hash("audit-entry:" + digest) != entry_mac(log._key, digest)
    assert log.keyed_hash(digest) != entry_mac(log._key, digest)


def _old_log(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.executescript(
        "CREATE TABLE audit_log (seq INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL,"
        " claim_id TEXT NOT NULL, event TEXT NOT NULL, actor TEXT NOT NULL, payload TEXT NOT NULL,"
        " prev_hash TEXT NOT NULL, entry_hash TEXT NOT NULL UNIQUE);"
    )
    prev = GENESIS_HASH
    for seq in (1, 2):
        at = f"2026-11-0{seq}T00:00:00+00:00"
        digest = entry_hash(seq, at, "c1", "e", "a", "{}", prev)
        db.execute(
            "INSERT INTO audit_log VALUES (?, ?, 'c1', 'e', 'a', '{}', ?, ?)",
            (seq, at, prev, digest),
        )
        prev = digest
    db.close()


def test_a_migrated_log_still_verifies_and_counts_its_unkeyed_entries(tmp_path):
    path = tmp_path / "old.sqlite"
    _old_log(path)
    AuditLog(path).close()
    log = AuditLog(path)  # opened again: migrated once
    result = log.verify()
    assert result.ok, result.problems
    assert result.unkeyed_before_keying == 2
    _forge_append(log, "c1", "final_decision", {"decided_by": "auto"}, None)
    assert any("carries no MAC" in p for p in log.verify().problems)


def test_verify_without_the_key_is_not_reported_as_tampering(log, monkeypatch, capsys):
    from hall_monitor import audit as audit_cli
    from hall_monitor.governance import audit as audit_module

    log.close()
    (log.path.parent / "audit.key").rename(log.path.parent / "elsewhere.key")
    monkeypatch.delenv(audit_module.KEY_ENV, raising=False)
    code = audit_cli.main(["--db", str(log.path), "verify"])
    assert code == 5


# --- The submission a decision rests on (claims-egress-and-hash review) ----------------------


def test_the_submission_is_the_latest_keyed_one_before_the_pack(tmp_path):
    log = AuditLog(tmp_path / "audit.sqlite")
    log.append("c9", "claim_submitted", "channel:web", {"claim_hmac": "first"})
    log.append("c9", "claim_submitted", "channel:web", {"claim_hmac": "restarted"})
    log.append("c9", "evidence_pack", "pipeline", {"evidence_sha256": "0" * 64})
    log.append("c9", "claim_submitted", "channel:web", {"claim_hmac": "after the pack"})
    _forge_append(log, "c9", "claim_submitted", {"claim_sha256": "forged"}, None)
    assert log.submitted_claim("c9") == {"claim_hmac": "restarted"}


def test_an_unkeyed_submission_before_the_pack_counts_for_nothing(tmp_path):
    log = AuditLog(tmp_path / "audit.sqlite")
    log.append("c9", "claim_submitted", "channel:web", {"claim_hmac": "real"})
    _forge_append(log, "c9", "claim_submitted", {"claim_sha256": "forged"}, None)
    log.append("c9", "evidence_pack", "pipeline", {"evidence_sha256": "0" * 64})
    assert log.submitted_claim("c9") is None


def test_a_submission_from_before_the_log_was_keyed_still_counts(tmp_path):
    path = tmp_path / "old.sqlite"
    db = sqlite3.connect(path, isolation_level=None)
    db.executescript(
        "CREATE TABLE audit_log (seq INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL,"
        " claim_id TEXT NOT NULL, event TEXT NOT NULL, actor TEXT NOT NULL, payload TEXT NOT NULL,"
        " prev_hash TEXT NOT NULL, entry_hash TEXT NOT NULL UNIQUE);"
    )
    body = '{"claim_sha256":"plain"}'
    digest = entry_hash(
        1, "2026-11-01T00:00:00+00:00", "c9", "claim_submitted", "a", body, GENESIS_HASH
    )
    db.execute(
        "INSERT INTO audit_log VALUES (1, '2026-11-01T00:00:00+00:00', 'c9', 'claim_submitted',"
        " 'a', ?, ?, ?)",
        (body, GENESIS_HASH, digest),
    )
    db.close()
    log = AuditLog(path)
    log.append("c9", "evidence_pack", "pipeline", {"evidence_sha256": "0" * 64})
    assert log.submitted_claim("c9") == {"claim_sha256": "plain"}


def test_a_deployment_refuses_an_audit_key_file_beside_the_log(tmp_path, monkeypatch):
    # In a deployment the MAC key must come from a secrets manager: a key file beside the log is
    # readable by anyone who can read the log, so its MACs would protect nothing (P0-3a).
    from hall_monitor.governance.audit import KEY_ENV, NO_KEY, AuditKeyError
    from hall_monitor.governance.deployment import DEPLOYMENT_ENV

    monkeypatch.delenv(KEY_ENV, raising=False)
    demo = AuditLog(tmp_path / "audit.sqlite")  # demo mode: creates audit.key beside the log
    demo.append("claim_001", "agent_call", "intake", {"n": 1})
    demo.close()
    assert (tmp_path / "audit.key").exists()
    monkeypatch.setenv(DEPLOYMENT_ENV, "1")
    with pytest.raises(AuditKeyError):
        AuditLog(tmp_path / "audit.sqlite")  # the existing file key isn't used
    with pytest.raises(AuditKeyError):
        AuditLog(tmp_path / "new" / "audit.sqlite")
    assert not (tmp_path / "new" / "audit.sqlite").exists()  # nothing created, nothing written
    assert not (tmp_path / "new" / "audit.key").exists()
    monkeypatch.setenv(KEY_ENV, "short")
    with pytest.raises(AuditKeyError):
        AuditLog(tmp_path / "new" / "audit.sqlite")  # too short to be a real secret
    reader = AuditLog(tmp_path / "audit.sqlite", read_only=True)
    # Read-only verify still runs, but never trusts the file key: it reports the key missing.
    assert any(NO_KEY in problem for problem in reader.verify().problems)
    reader.close()
    monkeypatch.setenv(KEY_ENV, "k" * 64)
    log = AuditLog(tmp_path / "new" / "audit.sqlite")
    log.append("claim_001", "agent_call", "intake", {"n": 1})
    assert log.verify().ok
    assert not (tmp_path / "new" / "audit.key").exists()
    log.close()
