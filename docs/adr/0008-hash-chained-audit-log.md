# ADR 0008: A hash-chained SQLite audit log, anchored outside the database

- **Status:** Accepted (milestone 6; events written as they happen since milestone 11)
- **Control:** [HM-06](../controls.md#hm-06)

## Context

An auditor needs to know that the record of what happened hasn't been changed since. Ordinary
application logs can be edited by anyone with access.

## Decision

[`governance/audit.py`](../../hall_monitor/governance/audit.py) keeps an append-only log in
SQLite. Each entry's hash covers its own fields and the previous entry's hash; triggers refuse
updates and deletes; `verify` reports any changed, missing or reordered entry. Events are written
as they happen: the pipeline reports each agent call, tool call, review, revision and
correction to a recorder that appends it at once, so a run that dies part-way still leaves its
trail, and a claim whose events can't be recorded doesn't proceed.

Entries hold IDs, hashes, decisions and costs, and no claim narrative or documents, to keep
personal data out of a log that can't be edited. The adjuster's written reason, critic issues,
each agent call's hash of what the agent was sent and each tool call's hash of its result are kept
as keyed hashes (HMAC-SHA256, key from `HALL_MONITOR_AUDIT_KEY` or a file beside the
log), so the hash can be matched but not confirmed by guessing; the adjuster's ID is kept rather
than their name; the full decision stays in the workflow's record. The decision's signature, also
logged, covers the reason, so with the public key it can still confirm a guess (HM-06 gap).
The input and tool-result hashes were plain until Review 12: the recommendation agent is sent a
structured summary with few possible values, and a policy with no earlier claims returns only the
insured's name, so a guess could confirm either. Traces leave the input hash out.
Entries do hold policy numbers and decision fields. A tool-call argument's value is kept only in
the shape its example declares; any other value is named, with a keyed hash (ADR 0035).

Someone with write access to the file could rebuild the whole chain, so the chain head
(`audit head`) is meant to be copied somewhere they can't change, and `verify` checks against
that copy.

## Alternatives considered

- **A ledger database or blockchain.** Rejected: more infrastructure for the same property,
  given an external anchor.
- **Write-once cloud storage (for example S3 Object Lock).** The right production anchor; the
  chain head is small enough to store there.

## Consequences

- Tampering is detectable, not prevented. That is stated plainly in the code and the docs.
- The anchor is only as good as where it's kept, which is a deployment decision.
- A log outage stops claims rather than letting them through unrecorded.
- Evidence packs are stored beside the log, by hash, where they can be erased without breaking
  the chain ([ADR 0014](0014-signed-decisions-and-stored-evidence.md)). The claims workflow's
  checkpoint file keeps its own copy, which erasing a pack doesn't reach (HM-10 gap).
- Copying the chain head out is still manual.
- SQLite suits one writer; production would move to Postgres with the same hashing.

## Amended (review 57): keyed entries

The chain alone caught an edit, a deletion or a reordering, and an anchor caught a rewrite, but
anyone with write access could append a correctly chained entry, such as a "paid automatically"
decision for a claim waiting for an adjuster, and it passed verification against the anchor.

- Each entry now carries a MAC over its hash, made with the audit key. Verify reports an entry
  with no MAC, or one made with another key, so an append by someone without the key fails.
  A log from before entries were keyed gains the column when it is next opened for writing,
  under the write lock, and a keyed entry records how far its unkeyed entries go: verify
  counts those apart rather than reporting them, while an unkeyed entry after it fails.
- The MAC uses a key derived from the audit key for this purpose alone, so no keyed hash of
  free text (a reason the adjuster chose, say) can double as an entry MAC.
- Verify without the key can't check the MACs; the audit CLI exits 5 for that, not 3.
- Verify also reports more than one final decision for a claim: the workflow records one,
  inside a transaction, so a second can only have been written around it.
- The MACs are only as good as the key's custody. With the default key file beside the log,
  whoever can write the file can read the key, so a deployment keeps it in a secrets manager
  (`HALL_MONITOR_AUDIT_KEY`); since 2026-12-14 a deployment (`HALL_MONITOR_DEPLOYMENT=1`)
  refuses to write the log without it, or with one under 32 characters, and never reads the
  key file. Someone holding the key can still forge, which only an anchored
  head catches for a rewrite, and nothing catches for an append.
