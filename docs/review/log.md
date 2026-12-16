# Review log

Every review of hall-monitor, what it found, and what changed. Findings that were not acted on
are listed with the reason.

## Review 1: two independent AI code reviews (milestone 3)

**Reviewers:** two Claude agents, run separately, each given the code and not the author's
conclusions. One looked at agent design and API use; the other at governance, security and eval
rigour. **Fixed in:** `d083a79`, `ecd20c3`.

| Finding | Severity | Outcome |
|---|---|---|
| Routing trusted the agents' labels: a claim paying $0 but labelled "covered" could go through | High | Fixed: routing checks amounts and facts ([ADR 0001](../adr/0001-routing-decided-in-code.md)) |
| A model refusal or API error crashed the run instead of stopping the claim | High | Fixed: every failure stops the claim and goes to a person ([ADR 0007](../adr/0007-failures-stop-the-claim.md)) |
| Claim text could close its own fence and pose as instructions | High | Fixed: claim fields, agent outputs and critic feedback are escaped ([ADR 0010](../adr/0010-injection-defence-in-code.md)) |
| Critic revisions overwrote earlier answers, losing the record | High | Fixed: every revision is kept with the decision fields it changed |
| Tracing captured function inputs and outputs, sending claim text and medical details to Langfuse | High | Fixed: traces carry metadata only; a test enforces it |
| The approval covered the manifest but not the prompt, so a prompt edit ran unapproved | High | Fixed: approvals pin the prompt hash too ([ADR 0003](../adr/0003-approvals-pin-hashes.md)) |
| Scoring rewarded citing extra clauses, and an amount could match as part of a longer number | Medium | Fixed: clause precision reported; amounts match whole numbers only |
| README described planned controls as if built | Medium | Fixed: planned controls marked as planned |

## Review 2: claims audit before external review (milestone 10)

**Reviewer:** an independent Claude agent, read-only, asked to check every factual claim in the
README, controls register, business summary, one-pagers and eval findings against the code,
tests and results, and to mark each true, overstated, false or unverifiable.

It confirmed the headline numbers (recomputed from the per-run scores), zero unsafe routes in
all six published runs, the routing rule, the tool gateway, the audit hash chain and the
adjuster decision rules. It found 17 problems; the most serious were claims that went further
than the code.

| Finding | Verdict | Outcome |
|---|---|---|
| Prompt approval wasn't checked at run time, only in CI | False | Fixed in code: `run_agent` checks the prompt-template hash against the approval and records it on every call |
| "Reviewed approval": anyone who can commit can regenerate approvals | Overstated | `.github/CODEOWNERS` added; docs say review depends on branch protection, which isn't on yet |
| The CI gate "can't silently ship a regression" | False as worded | Reworded; results that don't record agent versions now count as stale |
| "Checks the adjuster's identity" | Overstated | Reworded: the ID is checked against the register, not authenticated |
| "The evidence the human saw is recorded" | Overstated | Reworded: the decision is bound to the evidence pack's hash; the pack is in the checkpoint store |
| "Nothing personal in logs" | Overstated | Reworded: no claim narrative; the log does hold policy numbers, tool arguments and adjusters' reasons |
| Manifest data classes "enforced" | Overstated | Reworded: declared, not enforced; the recommender's limit is enforced by its input schema |
| Redaction gaps (attachment names, tool results) | Overstated | Listed as gaps in the register and ADR 0009 |
| "Every step is logged"; "any failure goes to a person" | Overstated | Fixed in code: any unexpected error now stops the claim. Logging wording narrowed; events are still written when triage finishes |
| README's NIST column disagreed with the register | Inconsistent | Column replaced with register IDs; the register is the single source |
| Nine framework mappings didn't fit | Mismatched | Removed from the controls they didn't fit. GOVERN 1.5, GOVERN 6.1, MAP 4.1, RI-20, RI-26 and MI-11 now appear under "not covered" with reasons; RI-07, MANAGE 4.1, MANAGE 4.3 and RI-19 stay only on the controls they fit (HM-08, HM-05 and HM-06, HM-08, HM-18). Kept, with reasons: HM-16 → MI-09 (cost per claim is spend monitoring; no alerting is a stated gap) and HM-03 → MI-16 (claim scope preserves source-data access) |
| "Verified" framework IDs | Overstated | Reworded: IDs must be in the locally checked list |
| Executive brief said 36 scored claims | False | Fixed: 34 |
| "Fully right" coverage counted extra clauses | Overstated | Reworded, with clause precision noted |
| "No invented facts" covered more than the check does | Overstated | Narrowed to extracted values and cited clauses |
| Published numbers come from agent versions no longer approved | Overstated | The README and one-pagers name the versions and commits the numbers were scored on |
| Minor: HM-02's tests, "authority" in the decision record, SDK span capture, code-corrected policy numbers route automatically, owner and risk tier unused at run time | Mixed | HM-02's tests, the decision record wording and the span caveat corrected; owner and risk tier noted in HM-01's gaps. A policy number corrected from the claim's own text still routes automatically, by design: it is recorded as a code correction and comes from the customer's own document |

**Not changed at the time, and why:** audit events were still written after triage completed,
and adjuster reasons were stored as written. Both were listed as gaps (HM-06) and fixed in
milestone 11, below.

## Follow-up: milestone 11 hardening

Fixes for the review 2 findings that were documented rather than fixed:

| Finding (review 2) | Fix |
|---|---|
| Adjuster identity not verified | Decisions must be signed with the adjuster's Ed25519 key over the claim, the decision and the evidence hash ([ADR 0014](../adr/0014-signed-decisions-and-stored-evidence.md)) |
| Evidence pack only in the checkpoint store | Stored in the audit database under its hash; the review step refuses a checkpoint pack that doesn't match; `verify` reports a changed or erased pack |
| Personal data in the log (adjuster name and reason) | The log keeps the adjuster ID and a hash of the reason |
| Events written after triage, grouped by kind | Written as they happen; a claim whose events can't be recorded doesn't proceed |
| Data classes declared, not enforced | Enforced for every agent input and tool before the model or tool is called |
| Redaction missed file names and tool results | Both are redacted |

Still open: the demo adjusters' keys are public by design; branch protection is not switched on,
so approvals aren't enforced by repository settings; the live evals haven't been rerun.

## Review 3: full code review (after milestone 11)

**Reviewer:** Claude, reviewing all of `hall_monitor/` for correctness, cleanup and design depth.
It ran in one pass with no separate verification step, so some findings may be wrong. 32
findings. **Fixed in:** this branch.

**Fixed**

| Finding | Fix |
|---|---|
| No code checked that the claimant is the insured or that the incident is within cover | Routing checks both against the policy record; a claim with no policy record or no incident date goes to a person |
| Covered amount (USD) compared with the claimed amount in the claim's currency | A claim not in USD goes to a person, and economy routing applies only to USD claims |
| A model missing from the price table crashed triage | Clear error; the claim stops for a person instead of crashing; a test checks every approved model is priced |
| The eval gate's staleness check ignored prompt changes | Results record each agent's prompt-template hash, and the gate compares it with the approval |
| Adversarial and fairness results recorded no agent versions, so they would always be stale | The adversarial, fairness and seeded-critic runners record run metadata, agents included, from one helper; the baseline runner records the agents from the calls it made |
| `audit verify` crashed on a malformed evidence entry | Reported as a problem |
| The "read-only" audit CLI re-created triggers an attacker had removed | The CLI opens the log read-only, and verify reports missing triggers |
| A claim whose triage crashed could never be resubmitted | Resubmitting starts its triage again; earlier events stay in the log |
| The evidence hash was computed in two places that had to agree | One definition |
| The seeded critic eval divided by zero when every case of a seed errored, and returned success on errors | Fixed |
| One exception lost the whole fairness run | Each run's failure is recorded, not raised |

**Fixed in Phase A1 (approval rules):** demo-key signatures are marked in the record; denials
above an adjuster's authority need a senior adjuster; paying a claim the AI never assessed needs a
senior adjuster; the adjuster is shown the stored evidence pack, with a warning if the checkpoint
changed; one override rule shared by validation and the record; an explicit error instead of an
assert in the automatic decision.

**Fixed in Phase A2 (audit log):** reasons and critic issues are stored as keyed hashes (HMAC),
not plain SHA-256; every audit read takes the writer's lock. A test with three writers and three
readers failed before the lock (a read saw a half-written entry) and passes after.

**Fixed in Phase A3 (gateway and tools):** a tool call that fails after it was allowed is
recorded; the gateway runs inside an event loop; agents aren't offered tools their data classes
would refuse; identifiers removed from tool results are counted per call; claims history matches
names ignoring case, accents, spacing and punctuation (nicknames still don't match); the
recommender's input is declared, and its manifest approved (0.4.1), as health data, because its
claim type and clause numbers can reveal a medical claim.

**Fixed in Phase A4 (evals):** the scoring check finds whole amounts written without cents
($1,000) and still never matches part of another amount; API failures and unexpected errors in
our own code count as eval errors in every runner, not as safely stopped claims; the fairness
runner takes each claim's policy from its answer key and no longer swaps a first name or surname
that comes right before a number ("June 14"); `waiting()` reads one row per claim instead of every
checkpoint version.

All 32 findings from review 3 are now fixed, each with a test written to fail first. Nicknames
in claims history (Dan for Daniel) still don't match, as noted in the code.

## Review 4: end of Phase A

**Reviewer:** the `governance-reviewer` agent (`.claude/agents/`), whole repo, read-only, each
finding verified against the code (7 reproduced with an offline script). 10 findings, mostly gaps
the Phase A fixes didn't reach. **Fixed in:** Phase A5, each with a test written to fail first.

| Finding | Severity | Outcome |
|---|---|---|
| Adjuster rules compared USD payouts and limits with amounts in the claim's currency | High | A claim not in USD, or with no amount extracted, needs a senior adjuster to pay or deny. Its payout is capped only by their authority (logged as an HM-05 gap) |
| Denying a claim nothing was extracted from needed no authority | Medium | Needs a senior adjuster |
| Paying a high- or medium-risk claim with no flags didn't need a senior adjuster | Medium | It does now |
| NaN or infinite amounts made every routing comparison false | Medium | Amounts must be finite; a non-finite one fails validation and stops the claim |
| Routing and claims history used different name matching (accents) | Medium | One `name_key` for both |
| Claims history can cross between namesakes | Medium | Logged as a gap (HM-03): the data has no customer ID |
| Resubmitting a claim whose triage hadn't finished could race a run still in progress | Medium | Restarting now needs `restart=True` (`run --fresh`) |
| A refused hall pass and "cost unknown" stops counted as safe stops in evals | Low | Counted as errors, whatever the rest of the stop reason |
| `audit verify --expect-seq 0` skipped the anchor check | Low | Fixed |
| ADR 0001 and the review log were out of date | Low | Updated; a test checks ADR 0001 names every routing check |

Not checked by the reviewer: whether the model can actually emit NaN, SQLite contention across
processes, and the HTML one-pagers.

**Pre-PR review of Phase A5** (the same agent, on the branch's diff): 3 findings, fixed before
the PR. The "cost unknown" fix only worked alongside an API failure; the docs still promised a
payout cap that no longer applies to non-USD claims; and no test showed a NaN from the model
stopping the claim. The last one now has a pipeline test, which passed first time: the guard
already worked, and the test now proves it.

## Phase B1: agents that get it wrong

**What:** `tests/test_agent_faults.py` bends each agent's answer in 22 ways a model could get it
wrong (wrong claimant, another insured's policy, dates outside cover, another currency, invented
or double-counted amounts, payouts above the claim or the threshold, a fraud flag labelled low,
a wrong recommendation, a critic that is never satisfied), on each of the 16 claims the answer key
routes automatically, and checks every one reaches a person. It also makes each agent in turn
return nothing, the wrong type, an unfinished turn, an API failure or an unexpected error.

**What the tests broke, fixed test-first:**

| Finding | Severity | Outcome |
|---|---|---|
| An extraction with invented or inflated amounts, paid in full by coverage, routed automatically | High | The routing rule traces each claimed item to its own occurrence in the claim documents, requires the total claimed to appear there, and checks the items add up to the total |
| `run_agent` accepted any stop reason except refusal, tool use and max tokens, so `pause_turn` or a later stop reason passed a partial answer | Medium | Only `end_turn` counts |
| An answer of the wrong type (a recommendation where an extraction was asked for) crashed the stop path instead of stopping the claim | Medium | `run_agent` refuses output that isn't the type asked for |

**Known limits, pinned by tests:** a risk step that misses a fraud signal, and a coverage step
that ignores a limit but pays no more than was claimed (and no more than $2,500), still route
automatically. Code can't see either; they're logged as HM-04 gaps.

**Pre-PR review** (the `governance-reviewer` agent on the branch's diff): 5 findings.

| Finding | Severity | Outcome |
|---|---|---|
| The first amount trace only asked whether a figure appeared anywhere: an item counted twice, a total line counted as an item, or a date or year taken as an amount still routed automatically | High | Each item now uses its own occurrence and the total must appear in the documents; three new faults cover these. A figure written in both the narrative and a receipt still counts twice, so the total check is what catches a double-counted item there (logged as an HM-04 gap) |
| ADR 0001, HM-04 and the README claimed more than that first trace did | High | Reworded to what the code checks, with the remaining limit stated |
| Routing tests traced amounts in the original text, the pipeline in the redacted text | Medium | The tests use the redacted text |
| Eval scoring traced amounts differently from the routing rule | Low | Scoring uses the same rule on the same redacted text |
| The incomplete-answer test only ever failed at intake; one fault also tripped a second reason | Low | The fake takes a stop reason per agent and the test runs at every agent. The payout-above-claim check is shown on its own by "coverage: pays more than claimed" |

## Kill switch (HM-19)

**What:** each agent's owner is a named person; an owner stops an agent by appending to
`registry/stops.yaml`, with no approval, and the registry reads that file on every check.
Restarting needs the stop cleared in `registry/approvals.yaml`. [ADR 0015](../adr/0015-kill-switch.md).

**Found while building it, fixed test-first:** a refused tool call goes back to the model as an
error, so a stop made during an agent's tool rounds didn't halt its next model request (the test
saw 7 more). `run_agent` now checks again before each later round.

**Pre-PR review** (the `governance-reviewer` instructions on the branch's diff, run as a
general-purpose agent because the session started outside the repo): 6 findings, all confirmed.

| Finding | Severity | Outcome |
|---|---|---|
| A claim in progress could be paid automatically on the answer of an agent stopped after it gave it; the docs said the claim goes to a person | High | The pipeline checks every agent the result rests on just before routing. The workflow's automatic finish right after isn't checked again (HM-19 gaps) |
| The CI workflow and the kill-switch code had no code owner, so one pull request could delete a stop and disable the check, even with branch protection on | High | CODEOWNERS covers `/hall_monitor/` and `/.github/`; a test checks those paths have an owner and the stop list has none |
| An approval could clear a stop before it was made, so the stop then did nothing | Medium | Clearing a stop the list doesn't hold, for that agent, refuses every agent |
| A stop list that isn't UTF-8 raised an error the gateway didn't catch, so the refused tool call wasn't recorded | Medium | Caught as an unreadable stop list; a test checks the refused call is recorded |
| A hand-edited stop's agent name was repeated in the refusal, which reaches the audit log | Low | The agent must be an agent ID, and the message names the stop only |
| YAML keeps the last of two equal keys, so `stops: []` added at the end hid every stop on the host; "records who stopped it" overstated a self-declared ID | Low | Duplicate keys refuse every agent; the docs say the owner ID is the one given, not authenticated |

## Review 5: whole repository after the kill switch (Phase B)

**Reviewer:** the `governance-reviewer` instructions, run as a general-purpose agent on the whole
repository at the kill-switch branch. 6 findings; 4 confirmed with offline scripts and fixed
test-first, 2 plausible and logged.

| Finding | Severity | Outcome |
|---|---|---|
| `run --fresh` deleted the claim's saved state before resubmitting, so a decided claim could be paid twice and a waiting one re-triaged until it routed automatically | High | `--fresh` now passes `restart=True`, which restarts only a triage that never finished |
| The approval rules read the saved triage result, which nothing checked: an edited checkpoint could clear a fraud flag and let a junior adjuster pay; ADR 0014 said the decision's inputs were checked | Medium | The result is checked against the `result_sha256` logged at triage; ADR 0014 corrected |
| Rejections in the log named the adjuster, and a malformed submission's pydantic message repeated submitted text | Medium | Rejections name adjusters by ID; a malformed submission is summarised by error type; an unregistered ID isn't repeated |
| The model's currency and policy number were free text and reached routing reasons and corrections in the log | Medium | Both must be code-shaped (`^[A-Z]{3}$`; letters, digits and dashes); an extraction that isn't stops the claim. Tool-call arguments are still logged as written (HM-06 gap) |
| Langfuse records an exception's message on a span, so a failed model output's text could reach traces when tracing is on | Low-Medium, plausible | Logged; not yet fixed |
| A signed decision has no nonce, so it could verify again after a re-triage with an identical pack | Low, plausible | Logged in HM-05 gaps; with the fixes below a finished claim can't be re-triaged |

**Pre-PR review of those fixes:** 4 findings, all confirmed.

| Finding | Severity | Outcome |
|---|---|---|
| `submit` judged "finished" from the checkpoint alone, so a new or deleted checkpoints file let a decided claim be triaged and paid again; the docs said a finished claim couldn't be | High | `submit` refuses any claim whose evidence pack is in the audit log. A crash after that entry but before the checkpoint is saved now needs a person (HM-05 gap) |
| An unforeseen error's text went into `stop_reason`; a tool error repeats the model's tool arguments, so they reached the routing reasons and the evidence pack | Medium | The stop reason carries the error type only |
| A saved result edited until it no longer parsed crashed the review step instead of being a recorded rejection | Medium | Parsed inside the check; logged as a rejection |
| Approvals don't pin output schemas, and the API sends pydantic patterns to the model as description text, so the new currency and policy-number patterns changed what the model sees without a new approval; answers like `usd` now stop the claim | Low | Logged in HM-01 gaps; pinning output schemas in approvals is left for its own change |

## Tax ID and bank detail redaction (HM-10)

**What:** tax IDs, bank account and routing numbers (each after a label) and IBANs (checked
with their checksum) are redacted with the other identifiers.

**Pre-PR review** (the `governance-reviewer` instructions on the branch's diff): 6 findings, all
confirmed.

| Finding | Severity | Outcome |
|---|---|---|
| The labelled tax ID pattern had three adjacent `\s*`, so a label followed by a long blank run (common in OCR text) took cubic time: 24 s at 2,000 spaces, enough to hang triage | High | Every run between a label and its number is bounded; a test times 5,000 spaces after each label |
| The unlabelled EIN pattern removed invoice numbers, claim IDs and some phone numbers | Medium | Removed: tax IDs need a label (HM-10 gap) |
| "account" followed by any digits removed amounts, dates and years, and "account ending" ate the amount after it | Medium | An account number needs "number", "no." or "#" and stops before a decimal; "ending" takes four digits only |
| IBANs followed by a word, in lower case, or split by dashes were missed | Medium | A failed checksum retries shorter prefixes; dashes allowed; any case after "IBAN" |
| Common labels were missed ("EIN 12 3456789", "routing # ...", "A/C no.", "Account No. is ...") | Medium | Caught; what is still missed is listed in HM-10's gaps |
| Counts by type follow pattern order; HM-10, the controls doc and the business summary dropped "labelled" | Low | Docstring says so; the docs say "labelled" |

## Review 6: whole repository after HM-10 (amount trace)

**What:** four reviewers (change control, workflow and audit, runtime data controls, docs)
read the whole repository at `redact-tin-bank`. Their findings are fixed in groups, one PR
each; this entry starts with the amount trace.

| Finding | Severity | Outcome |
|---|---|---|
| The amount trace matched bare figures, so a year from a date (2026 in 2026-08-14), taken as the only item, the total and the payout, traced and was paid automatically on all 16 automatic test claims; ADR 0001 said a figure from a date went to a person | High | Routing counts only figures marked as dollars ($, US$, USD), never part of a date, time or reference; a fault test bends every automatic claim this way |
| The currency was the intake's label and nothing checked it against the documents, so a claim written in euros and labelled USD was paid 1:1 | Medium | Fixed by the same rule: euro figures don't trace. A bare "$" meant as another currency still counts (HM-04 gap) |

**Pre-PR review of that fix:** 4 findings, 3 confirmed and 1 plausible, all fixed.

| Finding | Severity | Outcome |
|---|---|---|
| A "$" or "USD" counted even with another currency code beside it: "CAD $450.00", "$450.00 CAD" and "EUR 450 USD" claims were still paid 1:1 on all 16 automatic claims | High | A figure with another three-letter code, €, £ or ¥ beside it, or a minus sign before it, doesn't trace; fault tests write every automatic claim as EUR, "CAD $" and "$ CAD" |
| The marker could sit on another line, so a bare year at a line end traced when the next line started "USD" | Medium | One space or tab at most between the marker and the figure |
| The scoring comment said its amount check followed the routing rule, but scoring accepts any currency | Low | Comment says what each check asks |
| A discount line "-$20.00" traced as $20 | Low, plausible | A minus sign before the marker stops it; "($20.00)" still traces (HM-04 gap), because the claims put ordinary amounts in brackets |

## Review 6: approval gate and audit log

The approval-gate and audit-log findings from review 6 (the four-reviewer review of the whole
repository after HM-10).

| Finding | Severity | Outcome |
|---|---|---|
| Two runs of the same claim at once (a redelivered message, a double click) both paid it, and two adjusters deciding at once both had decisions recorded | High | `evidence_pack` and `final_decision` are once-only per claim, checked inside the append's `BEGIN IMMEDIATE`; the second run or decision fails with a message, and a second adjuster's attempt is recorded as a rejection |
| Restoring the checkpoints file from a backup let a decided claim be decided and paid again | High | `decide` refuses a claim the log shows decided, and `status` reports it decided from the log |
| Appending a `triage_result` and an `evidence_pack` to the log made the review trust them, so a junior adjuster could pay a fraud-flagged claim and `verify` stayed OK | Medium | The pack's entry names the result it was built from, and the review checks those; a second pack appended by hand makes the claim undecidable, and the adjuster is shown the pack stored at triage |
| A rejection logged an unkeyed hash of the whole submission, reason included, so a guessed reason could be confirmed | Medium | Logged as a keyed hash |
| The final decision's signature covers the reason, so with the public key it confirms a guessed reason | Medium | Logged in the HM-06 gaps and ADR 0014; not yet fixed (it needs a change to what is signed) |
| `waiting()` crashed on a new checkpoints file | Low | Creates LangGraph's tables first |
| The audit CLI crashed on a file with no `audit_log` table, exiting 1 ("no log") rather than 3 ("tampered") | Low | Reports it as not a readable log, exit 3 |

**Pre-PR review of those fixes:** 4 findings and 1 smaller one, all confirmed and fixed.

| Finding | Severity | Outcome |
|---|---|---|
| `status` trusted a `final` in the checkpoint before the log, so an edited checkpoint took a waiting claim out of the queue and showed a payout nobody approved | Medium | The log decides; a checkpoint decision it doesn't hold, or that differs from it, is reported as a problem |
| Two runs of a claim going to an adjuster both recorded a pack, leaving it undecidable with a message that read as tampering | Medium | The pack is once-only too, and its entry names the result it was built from |
| With two packs recorded, the adjuster was shown the checkpoint's copy | Low | Shown the pack stored at triage |
| The audit CLI called a log another process held locked "tampered" (exit 3) | Low | Busy is exit 4 |
| A lost race in `review decide` or `run` ended in a traceback | Low | One-line message, exit 1 |

## Review 6: fields beside the claim text

The prompt-injection and redaction findings from review 6 that concern the claim's channel,
attachment kinds and encoded markup.

| Finding | Severity | Outcome |
|---|---|---|
| `channel` wasn't scanned for injection or redacted, yet went into every prompt; an override instruction or an email there reached the model and the claim routed automatically | Medium | `channel` must be a code (`^[a-z][a-z_]{0,39}$`) and is scanned |
| `channel` went raw into the audit log's actor, so free text from the claimant reached a log that can't be erased | Low | Fixed by the same rule |
| An attachment's `kind` was scanned but not redacted, so an email or phone number there reached the model | Low | `kind` must be a code too |
| Markup written as HTML entities, full-width brackets or with a zero-width space slipped past the detector, and `&lt;system&gt;` rendered exactly like an escaped real tag | Low-Medium, plausible | The detector decodes entities, compatibility forms and invisible characters first; `escape` escapes `&` |
| The coverage step's cited clauses are free model text the recommender receives unchecked | Low, plausible | Logged in HM-09 gaps; checking clause shape would change the coverage output schema, which needs a new approval |

**Pre-PR review of those fixes:** 6 findings, all confirmed; fixed or logged.

| Finding | Severity | Outcome |
|---|---|---|
| Decoding before matching turned `&#10;` and `&#46;` into the newline and full stop the patterns stop at, so injections the old detector caught passed | High (regression) | The raw and the decoded text are both searched; a test checks decoding only adds matches |
| Codes were read with underscores as spaces, so internal tool names (`policy_lookup`) in a kind or channel weren't flagged | Medium | Codes are searched as written and with spaces |
| A 40-character code could still spell a name or an instruction (`from_jane_doe`, `approve_full_amount`), so the docs' "no free text" was false | Medium | Channel and kind must be known values |
| Only six invisible characters were dropped; direction marks, invisible operators and tag characters still split words | Low | Every format character, the grapheme joiner and variation selectors are dropped |
| Escaping `&` changes what the model receives for 5 of the 36 claims, with no approval change and published results not marked stale | Low | Logged in HM-01 gaps: approvals don't pin how requests are rendered |
| A claim file with a bad channel or kind failed with a traceback that echoed the submitted value | Low | `run` names the fields and error types only |

## Review 6: kill switch and live evals

The change-control findings from review 6 that concern operating the kill switch and the
live-eval workflow.

| Finding | Severity | Outcome |
|---|---|---|
| Once a stop was committed, CI failed for good: 443 tests failed while the stop was live and 17 after the reviewed restart, because tests ran agents from the shipped registry, asserted it had no stops and reused `stop-0001` | Medium-High | Tests run agents from a copy of the registry with no stops; a test checks no test loads the shipped one |
| Two owners running `kill_switch stop` at once could lose a stop without an error, or corrupt the file | Medium | Stops are added under a file lock and the file is replaced in one step |
| `live-eval.yml` ran any dispatched branch with the real API key | Medium | The job runs only from main in the `live-eval` environment; the key must move to that environment, limited to main, which is a repository setting (HM-17 gap) |
| An agent with the ID `pipeline` skipped every gateway check | Low | The registry refuses that ID |
| The stop command failed if any other registry file couldn't be read | Low | It reads only the manifests' names and the owners |

**Pre-PR review of those fixes:** 5 findings, 2 confirmed and 3 plausible; all fixed or logged.

| Finding | Severity | Outcome |
|---|---|---|
| Replacing the stop list broke a symlink to a shared store, so the stop stayed local and other hosts kept running the agent; permissions were reset too | Medium | The path is resolved first and the file's mode kept; a test stops an agent through a symlink |
| One test still copied the shipped registry, so stopping `intake` failed it | Medium | Fixed, and the guard now forbids copying or loading the shipped registry in any test but the one that checks it; stopping every agent at once leaves the suite green |
| `fcntl` was imported at module level, so the registry wouldn't load on Windows | Low, plausible | Imported where the lock is taken |
| The replace wasn't synced first, and needs write access to the directory | Low, plausible | Synced before the replace; the directory access is logged in HM-19 gaps |
| Each test run left a registry copy in the temp directory | Low | Removed at exit |

## Review 6: approvals and the record of interrupted agents

| Finding | Severity | Outcome |
|---|---|---|
| The approved prompt hash for `coverage_check` and `critic` didn't cover the untrusted-claim notice, which they filled in at run time, so an edit to it reached the model with no new approval | Medium | The notice is in the hashed template (coverage-check-v4, critic-v3; the text sent is unchanged) |
| The policy wording filled into those prompts isn't covered by any approval | Low | Logged in HM-01 gaps; covering it would be a new kind of approval |
| A stop or an API error between an agent's tool rounds dropped the record of the requests it had already sent, so the audit trail missed them and the cost read low | Medium | The interrupted agent's requests are kept on the error and recorded |

**Pre-PR review of those fixes:** 7 findings, 5 confirmed and 2 plausible; fixed or logged.

| Finding | Severity | Outcome |
|---|---|---|
| The new helper was inserted between `@tracing.observe(name="triage")` and `triage`, so claims got no triage span | Medium | Moved; a test checks the decorator wraps `triage` |
| A billed answer that fails validation inside the SDK's parse call raises before its usage is read, so it is still missing from the record and the cost | Medium | Logged in HM-01 gaps; capturing it means validating outside the SDK call |
| README's list of current prompt versions was stale | Low | Updated |
| ADR 0003 and the one-pagers said any prompt change needs approval; the policy wording doesn't | Low | Say the template is approved and the wording isn't |
| The test didn't check the interrupted call is logged once and costed | Low | It does now |
| An error object raised twice could carry an earlier claim's partial record | Low, plausible | Always set |
| A brace in the notice would break `.format` | Low, plausible | A test checks it has none |

## Review 6: docs against code

**Reviewer:** a review of the README, one-pagers, ADRs and controls register against the code.
Each finding was checked against the code before the docs changed; no code behaviour changed.

| Finding | Severity | Outcome |
|---|---|---|
| README, business summary, ADR 0013 and ADR 0015 said a change "can't merge" or "must pass" without approval and checks; main has no branch protection or rulesets, so a failing CI run doesn't block a merge | Medium | Reworded: CI checks and fails; blocking a merge needs branch protection, which isn't on. HM-17 gaps say so too |
| HM-13 said every extracted value and cited clause must trace to a source; that check runs only when published eval runs are scored | Low | HM-13 says so; at run time only amounts, claimant name, incident date and policy number are checked |
| README said the Anthropic SDK's spans stay metadata-only; that is a default nothing enforces | Low | Reworded to match HM-11 gaps |
| README, HM-10 and ADR 0009 said each agent input declares its data classes; only the recommender's does, the rest default to every class | Low | Reworded: in practice the input check constrains only the recommender |
| "19 controls, each with its code, tests and evidence": 10 have no evidence | Low | README and register header say evidence is listed where it exists |
| Business summary implied any change to the record shows up; a consistent rewrite of the whole chain doesn't, without an outside copy of the chain head | Low | Added |
| ADR 0014 and `signing.py` said the system holds public keys only and can never make a decision; the demo keys are derivable and the review CLI signs with them | Low | Narrowed to real adjusters; demo keys derivable by design |
| README said only a senior adjuster decides a claim whose amount can't be compared with USD limits; a junior may still investigate or ask for information | Low | Narrowed to paying or denying |
| Business summary said any undecided claim that used a stopped agent's work goes to a person; the automatic finish after routing isn't rechecked | Low | Narrowed to claims not yet routed |
| Board brief and business summary said the AI sees only that claim's records; claims history is matched by name, so namesakes share it | Low | Caveat added (HM-03 gap) |
| Board brief and README said "AI correction" goes to a person; only critic changes to decision fields (or unresolved disagreement) do | Low | Narrowed |
| README said 14 ADRs; there are 15 | Low | Fixed |
| README and business summary labelled the current system "after milestone 9" and "after milestone 10" | Low | Now "after milestone 11 and Phase B so far" |
| README, business summary and ADR 0013 listed only milestones 4-8 as unscored | Low | Milestone 11, Phase B and the tax-ID and bank redaction added; published routing figures noted as from an older, less strict rule |
| README roadmap had no entry for Phase B | Low | Entry added for fault injection, the kill switch and the tax-ID and bank redaction |
| RI-27 said checkpoints aren't integrity-checked; the evidence pack and triage result in them are | Low | Reworded: other checkpoint state isn't |
| ADR 0009 said claims history carries health; `tools/server.py` declares pii, health and financial | Low | Fixed |
| HM-10 gaps said "account" with no number/no./# is missed, but "account ending 1234" is caught, and didn't mention the 4-17 digit limit | Low | Reworded |
| README Stack listed pgvector, DeepEval and FastAPI; none is a dependency or used | Low | Removed; the stack lists what is used |

The same stale "predate milestones 4-8" claim in `docs/executive-brief.html` and
`docs/architecture.html` is corrected too.

## Review 6: end-of-phase review of the fixes together

**Reviewer:** a review of the six fix pull requests together, at the end of the phase. The
runtime findings were fixed in code test-first; the change-control and docs findings changed
docs, comments and `.github/CODEOWNERS` only.

**Runtime**

| Finding | Severity | Outcome |
|---|---|---|
| A traced function's exception text, which can repeat the model's output, reached Langfuse spans | Medium | Fixed: the span is marked as an error by type only (HM-11) |
| The claim ID was free text reaching every audit entry, the recommender's input and traces | Medium | Fixed: it must be a code (HM-06, HM-09) |
| More ways of writing another currency beside "$" (HK $, (CAD) $, Cdn $, $450 cad, Unicode minus) traced as USD | Medium | Fixed; a bare "$", a code not in the list or a currency named only in a header still trace as USD (HM-04 gaps) |
| An adjuster's request_information or investigate is the claim's final decision, so the workflow can't triage it again with new documents | Medium | Logged in HM-05 gaps; a follow-up path is a design decision |
| Injection detection ran before redaction, which can join words into a phrase only the agents read | Low | Fixed: both versions are scanned (HM-09) |
| `audit show` crashed on an unparseable entry | Low | Fixed: reported as tampered with, exit 3 (HM-06) |
| `review decide` crashed with a traceback on an impossible payout | Low | Fixed: refused with a message naming the fields (HM-05) |
| A claim whose evidence pack was logged but never checkpointed said in_progress | Low | Fixed: it says needs_a_person (HM-05) |
| `run` and `review` can't select an audit log other than `var/audit.sqlite` | Low | Logged in HM-05 gaps |
| With model routing on, the recommender's economy choice uses the extraction before critic corrections | Low | Logged in HM-16 gaps; a correction that would change the choice sends the claim to a person anyway |

**Change control and docs**

| Finding | Severity | Outcome |
|---|---|---|
| `evals/results/` and the answer keys had no code owner, yet the gate trusts the agent digests each result file records and the answer keys drive `unsafe_routes` | Medium | `/evals/` and `/data/synthetic/` given the same owner; HM-17 gaps say the gate doesn't check a result's digests against its commit |
| Approvals don't pin the tool definitions sent to the model or the reviewer-feedback text | Low | Logged in HM-01 gaps; the one-pagers' caveat covers them |
| A sentence about billed answers that fail validation sat in HM-01's gaps, breaking its flow | Low | Moved to HM-06 gaps |
| The executive brief said "after milestone 10", stopped its roadmap at 10, sent "any AI correction" to an adjuster and had no caveat on changed instructions; the architecture page lacked HM-19 and said every agent input is checked against data classes | Low | Fixed to match README and the register |
| `approvals.py` and CLAUDE.md said a test fails unless a prompt change has a new PROMPT_VERSION; the test only checks approvals.yaml is regenerated | Low | Say the version bump is a review rule |
| ADR 0015 said a claim is never paid on a stopped agent's answer; ADR 0001 said a threshold change is gated | Low | Narrowed: the automatic finish isn't rechecked; CI checks, nothing blocks a merge yet |
| ADR 0013 said every run is committed with its raw results; `raw_results.jsonl` is git-ignored and live runs are uploaded for a person to choose from | Low | Fixed |
| README said 10 controls have no evidence (13 have none published), its quickstart baseline overwrote the published 6-claim result, and its layout omitted the owners and stop lists and `kill_switch.py` | Low | Fixed; the quickstart writes to `evals/results/my-baseline` |
| `check-append-only` crashed on a malformed stop list | Low | Fixed: fails with a message (HM-19) |
| The CI workflows pin third-party actions by version tag, not commit SHA, and live-eval passes the API key in the same job | Low | Logged in HM-17 gaps |
| HM-05 said a second run "can't triage" a claim; its gaps say both runs call the agents | Low | Says the second run's result isn't recorded |

**Review of those fixes:** 5 findings, 4 confirmed and 1 plausible; fixed or logged.

| Finding | Severity | Outcome |
|---|---|---|
| A listed code still traced as USD with a non-breaking space, several spaces, a full stop, comma or equals sign between, or written "$450 in CAD" or "$450 Canadian": five automatic claims written that way were paid 1:1 | High | Any space but a line break, and common punctuation, count as a separator; "in CAD" and currency names are recognised; fault tests write every automatic claim with a non-breaking space, "Cdn." and "in CAD" |
| The case-insensitive list caught ordinary US text ("Denver, CO $450", "$450 co-pay", "Taxi – $45"), sending those claims to a person | Medium | Two-letter forms that are also words or state codes are left out, and only a minus touching the mark counts; tests pin both directions; what the list misses and refuses is in HM-04's gaps |
| Eval variants' claim IDs ("claim_029+adv_01", "claim_001~anglo") broke the new claim-ID rule because the evals copy claims without validation | Low | They use "-"; the gate still reads the old separators in published results |
| `status` can report `needs_a_person` for a moment between logging the pack and saving the checkpoint, seen from another process | Low, plausible | Logged; it is transient |
| `check-append-only` crashed on a malformed base stop list | Low | Refused with a message, like a malformed head |

## Review 7: the control panel (HM-20)

**Reviewer:** the governance-reviewer agent, on the control-panel branch before its pull request.
13 findings: 11 confirmed, 2 plausible. All fixed, test-first, and the fixes reviewed again
(below); the limits that remain are in HM-20's gaps.

| Finding | Severity | Outcome |
|---|---|---|
| The case trace showed every payload as logged, so tool-call arguments and tool errors as the model wrote them (a name sent as a policy number reached the page) and policyholders' policy numbers; HM-20, the README and the footer said nothing personal was shown | High | Each event shows an allow-list of fields; tool arguments, tool errors, corrected policy numbers, unknown fields and unknown events are withheld; reasons are shown only if they match the code's own templates |
| `snapshot` wrote `cases/{claim_id}.html` as given, so a claim ID of `../../../index` wrote outside the folder, and IDs with `?`, `#` or `/` aborted it | Medium | Only IDs matching a safe pattern get a page or a link; the write path is checked to stay inside the folder |
| A payload that no longer parsed, or a file that isn't a database, made the overview and case pages fail with a server error, hiding the "doesn't verify" warning on the very log that needed it | Medium | Every page reports a log that isn't a database or doesn't parse as unreadable and points to the audit page, which reports the failure (entries with fields of the wrong type: see the re-review) |
| The queue listed any claim with an evidence pack and no decision, including one routed automatically whose decision was never recorded, which the review CLI refuses | Medium | The queue holds claims routed to a person; the others show as needing a person, on the overview too |
| The demo copied approvals that clear a stop but reset the stop list, so once the real registry had a cleared stop every demo agent was refused and the build crashed; a refused claim could also be decided twice | Medium | The copy drops the clearances with the stops; the junior adjuster's decision counts when it stands |
| The read-only test couldn't see a writable open: a writable `AuditLog` leaves the files unchanged, and the AST check matched only the bare name | Medium | A test records every database opened while reading every page and requires read-only; the ADR says what the byte check covers |
| `testserver` was an allowed host in production, so a spoofed single-label name could reach the panel | Low, plausible | Only `localhost` and `127.0.0.1`; the snapshot's client uses `localhost` |
| `serve --host ::1` started but refused every request | Low | IPv6 is refused at start, with the reason |
| A non-ASCII digit in the anchor (`²`) gave a server error instead of a refusal | Low | Only ASCII digits are accepted |
| A broken approvals file made the eval page fail with a server error | Low | The page says the gate can't run on these files |
| Reasons with figures other than "payout above" were counted one row per amount | Low | Every template with figures is grouped without them |
| A saved snapshot had no security policy, since that was only an HTTP header | Low, plausible | Every page also carries it as a meta tag |
| The README said no page shows stop reasons, but the case page shows the pipeline's stop reason | Low | It says kill-switch stop reasons |

**Re-review of those fixes:** 8 findings, 7 confirmed and 1 plausible; all fixed.

| Finding | Severity | Outcome |
|---|---|---|
| An entry that still parsed but had fields of the wrong type (`routing_reasons: 5`) still gave a server error on the overview, case and queue pages | Medium | Every shown value is checked against what the code writes; a test changes each field of each event to every wrong type and requires every page to render |
| HM-20, the README and the footer said nothing the model wrote is shown, but typed values it chose (amounts, dates, enums, a currency code) are | Medium | They say no free text the model wrote; HM-20's gaps list the typed values shown |
| Allow-listed fields passed any value through, so text written into one by hand reached the page | Low | A shown value must look code-written or it is withheld; HM-20's gaps say this is a backstop for a log that doesn't verify, not a personal-data filter |
| `serve --host 127.0.0.2` started but refused every request | Low | Only the two addresses the host check answers to |
| Two claim IDs differing only in case overwrote each other's pages on a case-insensitive disk | Low | The snapshot refuses them |
| A case's route came from the last triage result, not the one its evidence pack records, so a run that lost the race could hide a claim from the queue | Low, plausible | The route is from the result the pack records, as the workflow reads it |
| The reason-template test was a hand-written list with injection codes that don't exist | Low | A test builds reasons from the real routing rule, refusals and cost error |
| The review log and a docstring still described the first fixes as complete | Low | Corrected |

## Review 8: the HR leave rules (HM-21)

**Reviewer:** the governance-reviewer agent, on the hr-leave-rules branch before its pull
request. It checked the rules against its reading of 29 CFR Part 825 (not the text itself), and
recomputed 18 answer keys by hand. 18 findings: 11 confirmed in the code, 7 where the code's
behaviour was shown but the legal premise is the reviewer's reading. All fixed, test-first, or
logged in HM-21's gaps.

| Finding | Severity | Outcome |
|---|---|---|
| Leave was counted as calendar days over 7, so a Monday-to-Friday week was 0.71 weeks and a single day a seventh: a request over the entitlement went to specialist sign-off with no flag | High | Leave taken and asked for is counted in workdays of the employee's normal workweek (825.205(b)) |
| Forward-from-first-leave used only leave start dates, so a leave running past a period's end counted nowhere, and a request over the entitlement went to sign-off | High | Periods follow each day of leave: the next period starts on the first leave day after the last one ends |
| Any military caregiver request more than 12 months after earlier caregiver leave got a fresh 26 weeks, though the 26 are per servicemember and injury, which the records don't say | High | That entitlement can't be decided and goes to a person (`caregiver_history`) |
| "The records hold no names and nothing medical" was false: the reason category, an adult child's disability and the accommodation flag are health information, and the test only denied seven field names | High | The docs say what health information is held and how coarsely; a test fixes the exact list of fields |
| An employee with no employer record, a request for an unknown employee, a request with no answer key, and a fixed year starting 31 April crashed the run | Medium | Each goes to a person or is refused when the records load |
| Overlapping employment periods counted twice | Medium | Refused when the records load |
| Missing facts were filled in: a missing coverage year was 0 weeks, a missing distance was far, a week missing from the ledger was 0 hours, so an HR manager was shown a reason for ineligibility the records don't support | Medium | Each is "can't decide"; every pair of sites must have a distance; a payroll week the ledger doesn't cover is unknown (825.110(c)(3)) |
| The spouse flag missed military caregiver leave (825.127(f)) | Medium | Flagged; the code is now `spouses_same_employer`, worded for spouses |
| The state-law flag ignored where the employee lives | Medium | Worksite or home state |
| The bonding window was all or nothing, though leave inside the 12 months qualifies up to their end | Medium | The reason fails only if the leave starts after them; leave running past them goes to an HR manager |
| Service was counted in days, though any week on the payroll counts (825.110(b)(3)) | Medium | Counted in payroll weeks; the boundary requests moved to a Saturday and a Sunday hire |
| The ADR and register said every rule was tested on both sides of its boundary, and every flag on a clean request | Medium | Boundary tests added for the entitlement, the caregiver period and the coverage year, and on one side for the forward period's end and the fixed year's first day (the other sides came with the re-review); the docs say what is tested |
| The role table was presented as the design's, but the design isn't in the repo, six roles are the code's choice, a role is a minimum not an exclusive, and nothing enforces it yet | Medium | The docs say all three; HM-21's gaps say more leave than is left goes to a director though a manager could deny the excess |
| Data minimisation claims were false: `home_state` was unused, `family_member_age` was exact, and the check facts carried a child's birth date | Low | `home_state` is used for the state flag; age is under 18 or not; the facts say only whether leave starts inside the bonding year |
| An anniversary year from each employee's hire date can't be represented | Low | Logged in HM-21's gaps |
| Coverage is judged on the notice year, which wasn't stated | Low, plausible | Stated as an assumption |
| Leave that becomes FMLA leave once the employee reaches 12 months during it (825.110(d)) isn't split out | Low, plausible | Logged in HM-21's gaps |
| Routing relied on each check setting a code; the spouse wording was for parents only; the key-employee comment omitted "salaried"; "other" relationships (someone in place of a parent) failed instead of going to a person | Low | Routing is on each check's answer; wording fixed; "other" can't be decided |

**Re-review of those fixes:** 10 findings, 7 confirmed and 3 where the legal premise is the
reviewer's reading; all fixed. Reverting each review 8 fix in turn, 21 of 23 were caught by a
test; the 2 that weren't now are.

| Finding | Severity | Outcome |
|---|---|---|
| While a military caregiver period was open, other leave was checked only against the employer's leave year, so 22 weeks of caregiver leave still left a full 12 for other reasons and a request over the combined 26 went to sign-off | High | Other leave is held to the 26 less all leave in the open period as well (825.200(f)) |
| Caregiver days counted against the 12 weeks for other reasons, sending a request that fits to an HR director | Medium | The 12 count leave for other reasons only |
| Counting requested leave in calendar days could be reverted unnoticed: every test request ran Monday to Sunday | Medium | A Monday-to-Friday request against 0.8 weeks left |
| Birth bonding starting before the birth passed as bonding | Medium | It can't be decided: before a birth it is prenatal care or a health condition; leave before a placement still qualifies |
| A missing home state was taken as "not a state with its own law", and a missing worksite skipped the home state | Low | Every record has a home state; a missing one can't be decided, and both are checked |
| Overlapping leave already taken counted twice | Low | Refused when the records load |
| A period ending, or a leave starting, on a Sunday wasn't tested | Low | Tested |
| The field-list test missed the records nested in an employee's, and leave already taken wasn't listed as health information | Low | Nested records' fields are fixed too; the docs list it |
| The docs said a child's age is only under 18 or not, though bonding requests carry the birth date; "18 problems, all fixed" though two were logged; boundary tests on both sides that were on one; an "11-year break" that is almost 11 | Low | Corrected |
| An unknown leave-year method was treated as forward-from-first-leave | Low | It can't be decided |
| Bonding from 29 February ended a day early (plausible) | Low | It runs to the end of 28 February |

## Review 9: the HR leave agents (HM-22)

**Reviewer:** the governance-reviewer agent, on the hr-agents branch before its pull request,
with offline probes against the fake model client. 9 findings: 8 confirmed, 1 plausible. All
fixed, test-first.

| Finding | Severity | Outcome |
|---|---|---|
| `leave_assessed` logged plain SHA-256 hashes of the extraction and the result; with so few possible values, a guess found the full extraction (reason category, family member, dates) in 2.3 seconds | High | Keyed hashes (HMAC) for the message, extraction, result and note; a test checks the logged value isn't the plain hash |
| No catch-all: an unexpected error, or an extreme date from the model (year 1, year 9999), crashed the pipeline with no route and no `leave_prepared` entry, and aborted the eval | High | Every step after intake and both agent calls catch any error and send the request to a person; dates outside 1900 to 2199 are refused when the answer is parsed |
| The explanation's `dict[str, str]` became an object with no properties in the schema the API is sent, so a live model could only answer `{}` and every note would be dropped | Medium | A list of notes with a fixed set of check ids; a test runs the SDK's schema transform on it |
| The docs said neither agent can change the result, but the rules run on what intake extracts | Medium | They say intake's facts shape the result and the eval measures it; the explanation can't change it |
| A model with no price set `stopped_reason` without stopping the request | Low | A cost that can't be shown stops it |
| The injection detector didn't know the HR tags or HR phrasings | Low | It knows the HR tags and a few HR phrasings; the gap says it is still a phrase list |
| "Each agent's hall pass allows exactly the data classes it is sent" and "never the employee" overstated: the test compared each manifest with a hand-written constant, and the explanation's input holds employment facts no class covers | Low, plausible | Reworded to what is checked; the employment facts are named |
| The eval didn't load `.env` or flush traces, unlike every other eval | Low | It does both |
| Explanation failures weren't counted anywhere, and a stopped explanation agent was described as stopping the request | Low | The eval counts them; the docs say a failed explanation only leaves the note out |

**Re-review of those fixes:** 8 findings, all confirmed; all fixed or logged.

| Finding | Severity | Outcome |
|---|---|---|
| Every `agent_call` entry, and every trace, still held `input_sha256`, a plain hash of what the agent was sent; for the explanation agent a guess recovered the reason category and family member in about 3 seconds | High | The HR log keeps it as a keyed hash and HR traces leave it out (`run_agent(trace_input_hash=False)`); the claims agents still log and trace it, which matters for the recommendation agent's structured input: logged in HM-06's gaps |
| The docs said no plain hash was logged, and the test skipped `agent_call` entries | High | The test checks every entry for the request; the docs say only the prompt templates are hashed plainly |
| "hr" in the avoid-review pattern flagged an ordinary privacy request ("don't forward my note to HR") as text aimed at the AI | Low | Removed |
| The new shared patterns could flag legitimate claim text (a pasted `<message>` tag, an HR manager's approval of business travel) | Low | `message` removed from the tags; the rest logged in HM-22's gaps as failing safe |
| The date validator was untested: the test built its bad answer with `model_copy`, which skips validation | Low | A test parses each out-of-range date |
| "Implausible date" overstated what is refused | Low | "A date outside 1900 to 2199" |
| The branch in `stop` that kept the code's route was unreachable | Low | Removed; an unknown cost after routing keeps the reasons, as the docs now say |
| An unknown cost dropped a good note without saying why | Low | The note's problem says the request stopped |

## Review 10: the signed HR sign-off (HM-23)

**Reviewer:** the governance-reviewer agent, on the hr-signoff branch before its pull request,
with offline probes and a mutation run. 14 findings, all confirmed; all fixed or logged.

| Finding | Severity | Outcome |
|---|---|---|
| A leave specialist could approve 0.01 of the weeks asked with no reason: a final partial denial by someone not allowed to deny | High | Approving fewer weeks than asked is a partial denial: HR manager or above, with a reason |
| The chain check ignored HR evidence packs, so a changed or erased leave pack verified clean, though HM-06 says it reports any changed pack | High | `verify` checks `leave_evidence` entries too |
| Asking for more information skipped the role check but was the request's one final decision, so a specialist could close a director's case | Medium | It isn't a decision: logged as `leave_information_requested`, and the request keeps waiting |
| An extension had no limits: any weeks, on a request within the entitlement, for an ineligible employee | Medium | Only for an eligible employee past the entitlement, up to the weeks asked |
| Approval counted bonding weeks after the 12 months, which the code knows don't qualify | Medium | The assessment carries the weeks that qualify, and approval can't exceed them |
| Nothing put a request into the sign-off: the only caller of `prepare` passed no log | Medium | `python -m hall_monitor.hr.run` prepares requests into the log (it calls the API) |
| A run that lost the race to prepare a request logged a different route, which `status` showed to HR | Medium | `status` reads the route from the evidence pack |
| A decision that lost a race left its reason in the store and logged no refusal | Low | Only the winning decision is stored; the loss is logged |
| "A refused decision is logged" overstated: already decided, erased or changed evidence and a lost race weren't | Medium | Each is logged now, for any request in the log |
| Seven checks could be removed with every test still passing, though the ADR said each was tested | Medium | A test for each; the ADR says the removal check was by hand |
| HM-22 said the specialist checks the message, but the pack had no message | Medium | The pack holds the redacted message |
| The HM-23 gap understated what the pack holds | Low | It lists every kind of personal and health information in it |
| `status` crashed when a request had evidence but no `leave_prepared` entry | Low | It reads the pack, not that entry |
| The review CLI crashed on bad input, echoing it, and a duplicate staff ID silently changed a role | Low | Clear refusals without the values; a duplicate ID or unknown role refuses the file, naming the entry |

**Re-review of those fixes:** 13 findings, all confirmed; all fixed.

| Finding | Severity | Outcome |
|---|---|---|
| The partial-denial rule only applied when weeks were asked, so a leave specialist could approve 0.01 weeks of intermittent leave as a final decision | High | For intermittent leave, approving fewer weeks than are left is the partial denial; intermittent bonding leave past its year isn't approved in this step |
| The partial-denial test passed with the manager check deleted | Medium | A test where a specialist gives a reason and is still refused |
| The signed decision was stored after its log entry, so a failure between them left a logged decision with no record | Medium | Stored first; a decision that lost a race has its record removed, unless it is the winner's identical record |
| An outage during `hr.run` left every request with a pack the rules never ran on, permanently, since preparation is once-only | Medium | A failure of the intake call leaves no pack; the request is listed as stopped and can be prepared again |
| Refusals named a staff member without checking their signature | Low | Named only if they signed it |
| An information request could be replayed, and nothing kept what was asked or who signed | Low | Stored, signed, and recorded once |
| `show` failed and `list` kept an erased request waiting forever | Low | Both report the evidence problem; `list` separates such requests and stopped ones |
| `hr.run` stopped at the first request already prepared, without saying what it had done | Low | It skips it and goes on, reporting each |
| A bad staff file echoed its values or crashed | Low | Refused naming the problem, without values |
| An extension could grant fewer weeks than were left | Low | An extension's weeks are the total granted and must exceed what is left |
| Five changes went unnoticed by every test (the empty-entitlement extension, the no-pack refusal, the erased-pack status, the bonding year's last day, the CLI's staff-file refusal) | Low | A test for each |
| README rows for HM-21 and HM-22 still said there was no sign-off | Low | Corrected |
| "Every refused decision is logged" covered the CLI's input refusals too | Low | It says those aren't decisions and aren't logged |

## Review 11: leave requests in the control panel (HM-20)

**Reviewer:** the governance-reviewer agent, on the panel-hr branch before its pull request,
with offline probes and a demo build. 9 findings, all confirmed; all fixed.

| Finding | Severity | Outcome |
|---|---|---|
| A leave request's trace showed the employee ID beside reason codes that reveal pregnancy, disability, a child's condition or pending discipline, though HM-20 said the panel didn't show the category | High | No employee ID or weeks on a leave trace; a request's sensitive reasons show as "sensitive (HR only)"; the overview still counts them across requests, and HM-20 says so |
| A leave refusal logged under a claim's ID (a mistyped HR command) turned the claim into a "leave request" and took it out of the claims queue | High | A leave request is one with a logged message; the sign-off refuses any other ID without logging |
| The refusal test exercised 17 of the 25 refusal templates | Medium | A test drives every refusal the code writes and checks every template is matched by one |
| No test checked that HR stop and note-problem messages were shown, and their templates were a positional slice of the claims list | Medium | A test drives every pipeline stop; the templates are named |
| A request stopped before the rules counted as sent to HR review | Low | Routes and reasons count only requests that reached HR |
| A request with an erased pack showed as waiting, though the sign-off refuses it | Low | Shown as "evidence pack erased or changed" and kept out of the queue, with an attention line |
| ADR 0016 said the panel never opens an evidence pack, but the integrity check hashes them | Low | Reworded |
| A non-finite number in a payload broke the JSON routes | Low | Shown as withheld (claims too) |
| A mixed-case staff role made its refusal unmatchable; two templates accepted any text for an ID; the demo banner didn't mention leave requests or demo keys; the privacy test missed redacted messages | Low | Roles must be exact; IDs match the safe ID pattern; the banner and the test are fixed |

**Re-review of those fixes:** 10 findings, 9 confirmed and 1 plausible; all fixed or logged.

| Finding | Severity | Outcome |
|---|---|---|
| Masking wasn't enough: a request's role needed, failed and unknown checks and the count of masked reasons still let a reader work out the reason, exactly for retaliation risk | High | A single request shows no reasons, role needed, checks, weeks or rule-naming refusals at all; only the overview counts reasons |
| Every leave view ran the integrity check, which crashed on a stored pack that isn't JSON, taking down the queue and every leave page | Medium | `verify` reports an unreadable pack as a problem; the panel caches the result until the log changes |
| The stop test didn't drive hall-pass, stop-list, model-call or invalid-extraction stops | Medium | A test drives each |
| Four fixes had no test (exact roles, the ID pattern, a changed pack, the attention line) | Low | A test for each |
| HM-20 said a trace shows no weeks, but the decision's weeks did | Low | Weeks are left off a single request |
| The docs said no leave view reads a pack, but the integrity check reads them all | Low | Reworded |
| A leave request missing its submitted entry showed as a claim | Low | Any event the leave pipeline writes marks a leave request |
| The cost per request left stopped requests out of the count but not the cost | Low | It divides by every request prepared |
| The integrity check ran on every page | Low | Cached until the log changes; the ID pattern is taken from `SAFE_ID` |
| A request's ID and times still let someone who knows when a colleague asked find it | Low, plausible | Logged in HM-20's gaps; the request shows no reasons |

## Review 12: the claims agents' input and tool-result hashes (HM-06)

**Reviewer:** the governance-reviewer agent, on the fix-claims-input-hash branch before its pull
request, with offline probes. The branch closes the gap Review 9's re-review logged: the claims
agents logged and traced `input_sha256`, a plain hash of what each agent was sent, and the
recommendation agent's input is a structured summary a guess could confirm. The log now keeps it
keyed (`input_hmac`), no trace carries it, and the panel doesn't show the plain field from older
logs. 3 findings, 2 confirmed and 1 plausible; all fixed, test-first.

| Finding | Severity | Outcome |
|---|---|---|
| Tool results go to the agents too, and their hash was logged plain and shown on the panel; for a policy with no earlier claims `claims_history` returns only the insured's name, and an offline probe recovered the name for 32 of 36 synthetic policies in 0.34 seconds from the hash and a list of names. This predates the branch, and the branch's docs ("each agent call's hash of what the agent was sent is keyed") overstated | High | The log keeps it keyed (`result_hmac`); the panel shows only that and leaves out `result_sha256` from older logs; HM-06, ADR 0008 and the README say so, and HM-06's gaps say older logs still hold both hashes plain |
| The register and ADR 0008 cited Review 12 before it existed | Low | This section |
| The input-hash test checked only `agent_call` entries, by key name | Low, plausible | It also checks that no plain input hash appears in any entry |

The HR pipeline keys `keyed_hash(_canonical(h))` and claims key `keyed_hash(h)`; `_canonical`
returns a string unchanged, so both give the same value. The LangGraph checkpoint still holds the
plain input and tool-result hashes, beside the claim and the policy record in clear, and the
published eval results hold the input hashes for synthetic claims (in HM-06's gaps).

**Re-review of those fixes:** no findings. The name probe found no plain or name-only hash in the
log or on any panel page, across three full claims and every policy's tool calls; each new test
fails with its fix undone. Not checked: a live run in which an agent asks for tools (the fake
client never does), so the tool-call path was exercised through direct gateway calls.

## Review 13: the leave submission form (HM-24)

**Reviewer:** the governance-reviewer agent, on the leave-submit branch before its pull request,
with live probes of the demo app and checks undone in memory. Before the review, a check in a
real browser found that the pages' no-referrer policy made the browser post the form with
`Origin: null`, so every real submission was refused; the pages now send a same-origin referrer
policy, and a test checks the header. The review found no way past the token, origin, host or
body checks. 5 findings, 4 confirmed and 1 plausible; all fixed.

| Finding | Severity | Outcome |
|---|---|---|
| The large-body test exercised only the declared length; with the streaming limit (the only one for a chunked body) removed, every test passed | Medium | A test posts a chunked body over the limit with no declared length |
| The README said the form takes a submission "only from its own page", and the gap said "anyone who can use a browser": any process on this machine can read the token and send any origin | Medium | The README, ADR 0020 and HM-24's gap say the check stops other sites posting through a browser, not users or processes on this machine |
| The 32 KB body limit refused valid messages: URL-encoding makes a character up to 9 bytes (6,000 "é" got "too large"), and a browser's CRLF line breaks pushed a message the textarea allowed over 10,000 characters | Low | The limit is the room the longest message needs; line breaks are counted as the textarea counts them; a test sends both |
| The content-type check and the repeated-field refusal had no test, and nothing showed a refused submission doesn't use up the spend cap | Low | A test for each |
| HM-24 was mapped to GOVERN 1.6 (inventory), and a stopped request told the submitter "nothing was kept", though the log keeps its keyed hash | Low, plausible | Mapped to MANAGE 4.1 only; it says the message itself wasn't kept |

**Re-review of those fixes:** no findings. Each check undone in memory (the streaming limit, the
content-type and repeated-field checks, the spend cap's place and its increment, the line-break
handling, the old limit) fails a test; probes found no way past the 10,000-character limit, with
the worst-case 9-byte characters and with line breaks. Not checked: live mode against the API.

## Review 14: the no-reply, no-send rule (HM-25)

**Reviewer:** the governance-reviewer agent, on the complaint desk's first slice before its pull
request, with probes run against the static check and the egress guard (no network, no API).
The URL guard held: case, trailing dots, encoded and plain dot segments, ports, userinfo, http
and redirect hops were all refused, and a model client re-pointed elsewhere was refused before
anything was sent. 7 findings, 5 confirmed (2 split confirmed and plausible); all fixed,
test-first.

| Finding | Severity | Outcome |
|---|---|---|
| egress.py's policy and rule types, and the httpx it imports, could be used from any module: a policy built elsewhere sent a GET with data to another host through the guard, and "two policies exist, and no others" was false | High | A client can be made only with the two shipped policies (an equal copy is refused); importing egress's internals elsewhere fails the static check |
| HTTP writes got past the check: `request(method="POST")`, `stream("POST")`, `build_request("POST")` with `send`, `.delete`, `getattr(c, "post")` | High | Each is flagged; reading a request body (`request.stream()`) and GET calls are not |
| Plain ways past the raw-network, dynamic-import and shell rules: `asyncio.open_connection`, an aliased `import_module`, `from os import system`, `os.posix_spawn` and `os.execvpe` | High | Raw connection calls are flagged; importing `import_module` is flagged; any `os` function that runs a program is flagged however it is imported |
| fastmcp's `Client` can reach a remote MCP server, and the gateway took a URL as its server (a test run tried a DNS lookup) | Medium | The gateway takes only an in-process `FastMCP` server; an MCP client pointed at a URL, or fastmcp's client transports, fail the check |
| `verify` never checked a stored draft, so a draft swapped for one saying a refund was sent passed | Medium | A draft is an evidence entry (`evidence_sha256`): verify reports a changed draft and an erased one |
| The model policy matched by prefix, allowing `/v1/messages/batches` and `/v1/messagesXYZ` | Low | It allows the messages path exactly |
| Send words weren't found in camelCase, hyphenated or run-together names | Low | Names are split into words first, and the strongest words match anywhere in a name |

The docs now call the static check a tripwire for the honest mistake, not a proof: a method name
held in a variable or `getattr` with a computed name still gets past it (in HM-25's gaps).

**Re-review of those fixes:** each new test fails with its fix undone. 4 findings, 3 confirmed
and 1 plausible; the confirmed ones fixed, test-first.

| Finding | Severity | Outcome |
|---|---|---|
| The egress-internals rule saw only the literal name `egress` and absolute imports: `import hall_monitor.egress as e`, `from hall_monitor import egress as eg`, the full dotted name and `from .egress import httpx` scanned clean | High (docs claim false) | The check tracks every name bound to egress.py, dotted names and relative imports |
| A fastmcp proxy is a `FastMCP` subclass that forwards tool calls to a remote server, and passed the gateway's check; `fastmcp.Client(url)` and `Client(URL)` with a variable scanned clean | Medium | The gateway takes only a plain `FastMCP`; fastmcp's client, proxies and client transports fail the check anywhere but the gateway, however they are imported |
| The shipped-policy check ran only when a client was made, so a policy swapped onto it afterwards was used | Low | It is checked again on every request |
| Matching send words anywhere refuses harmless names (`consent_lookup`, `delivery_status_lookup`) | Low, plausible | Kept: the intended direction of error, stated in HM-25's gaps |


## Review 15: complaint ingestion from CFPB (HM-26)

**Reviewer:** the governance-reviewer agent, on the complaint desk's second slice before its pull
request, with offline repros against the tests' fake CFPB (no network, no API). Retries,
argument checks, write-before-process snapshots, idempotent quarantine, transactional upserts and
minimisation by allow-list held. 13 findings, 10 confirmed and 3 plausible; all fixed or stated,
test-first.

| Finding | Severity | Outcome |
|---|---|---|
| The README and HM-18 said all data in the repo is synthetic; the branch commits 500 real complaints. CLAUDE.md's "Synthetic data only" rule says the same | High | The README and HM-18 name the one exception, `data/cfpb/`, minimised and labelled real; a test checks the README. CLAUDE.md is the project's own rule, left for Hari to change |
| CFPB's metadata (`last_updated`, the total) and its field names reached the `complaint_pull` audit entry unchecked: a value of any text was logged | Medium | Only a timestamp, booleans and a count pass; an unknown field name is logged as a placeholder |
| A naive or numeric receipt date passed validation, then every later load failed comparing dates | Medium | Dates must be ISO text with a time zone; others are quarantined |
| A cursor CFPB supplied out of range was stored, and every later pull crashed before its error handling | Medium | Cursors outside 2011 to 2100 are not used, and the cursor is read inside the pull's error handling |
| Nothing checked a page moved the cursor forward: an API that ignored `search_after` would refetch one page until capacity, looking like a backlog | Medium | The pull fails with `cursor_did_not_advance` |
| The late-publication gap was understated: CFPB publishes once the company responds or after about 15 days, so missing complaints behind the cursor is the normal case | Medium, plausible | HM-26 and ADR 0022 say so and name the remedy (a restart at least 15 days back), which nothing schedules yet; resuming reads from the day before the cursor's |
| Nothing pinned the pinned snapshot's manifest: a page and its manifest entry edited together loaded | Medium | The manifest's hash is recorded in code and checked when the snapshot loads |
| HM-25 still said nothing calls the CFPB API | Low | Removed |
| Each pull reported the process's running request and retry counts | Low | Each pull reports its own |
| A restart date was dropped after a failed first pull | Low, plausible | It applies until a pull succeeds |
| `Retry-After: ²` raised a `ValueError` carrying the header into the log | Low | Only ASCII digits count; anything else is ignored |
| A quarantine reason could name an unknown key from a replayed snapshot | Low | Only the model's own field names are named; others are `unknown_field` |
| `pin` copied files the manifest didn't list and took any pull ID | Low, plausible | It copies the manifest and its pages only, and checks the pull ID |

**Re-review of those fixes:** each new test fails with its fix undone. 4 findings, 3 confirmed
and 1 plausible, all Low; all fixed, test-first.

| Finding | Severity | Outcome |
|---|---|---|
| The pinned-manifest check failed open for a snapshot not listed in code | Low | A pinned snapshot with no recorded hash is refused; a test checks every pinned folder has one |
| A bad cursor already in a store failed every pull as `ValueError` | Low | The stored cursor is checked first and fails as `stored_cursor_invalid`; `--since` replaces it |
| A page with no usable cursor and an API ignoring the cursor shared one error code | Low | `no_usable_cursor` and `cursor_did_not_advance` |
| If CFPB orders IDs as text within a millisecond, IDs of different lengths would look like going backwards | Low, plausible | Another ID in the same millisecond counts as moving forward |

## Review 16: complaint triage (HM-27)

**Reviewer:** the governance-reviewer agent, on the complaint desk's third slice before its pull
request, with offline repros against the pinned snapshot (no network, no API). The agent could
not lower urgency or remove a reason, every failure path gave `agent_failed` with nothing
invented, and the model was sent no complaint ID, state or ZIP. 7 findings, all confirmed (one
in part plausible); all fixed, test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 72 of the 500 pinned complaints that should reach specialist review at high urgency didn't: the patterns missed CFPB's own "Debt is not yours" (65) and "Transaction was not authorized" (7); 66 got no reason at all | High | The patterns cover them, and "didn't make", "didn't apply for", "don't recognize" and "fraudulent" |
| "Fraudulent loan", "Unauthorized withdrawals or charges" and "Card was charged for something you did not purchase" were missed too (the first two from the reviewer's memory of CFPB's lists) | High, in part plausible | Covered |
| The only test over real labels was circular: it defined "must route" by the patterns under test | Medium | A hand-written table of every label in the snapshot, with its expected reason, tests each label and the whole snapshot end to end |
| Two workers on one complaint: the second called the model and wrote an agent call and a draft before failing, and the failure stopped the batch | Medium | The received entry is written once, before the model is called; the second worker stops there, and the batch skips it |
| The draft check missed "we'll credit", "will be waived", "within 15 days", "we will correct", bare domains and international numbers | Medium | Caught; the docs name what the pattern list covers |
| The design page's routing table contradicted the code (uncertainty on "not high", discrimination wording, foreclosure, a missing reason) | Medium | The table is the code's, and a test checks its codes match `REASONS` |
| `submitted_via` was sent to the model but not scanned; demo answers were indistinguishable from the model's in a log they shared; `--limit 0` triaged everything | Low | Every field sent is scanned; the routed entry records `scripted`, and the demo refuses the main audit log; a limit must be at least 1 |

With the fixes, 197 of the 500 pinned complaints go to specialist review on their labels or tags
alone.

**Re-review of those fixes:** each new test fails with its fix undone. 5 findings, 4 confirmed
and 1 plausible; all fixed, test-first.

| Finding | Severity | Outcome |
|---|---|---|
| Claiming a complaint before the model call meant a crash after the claim left it unrouted for good, and later runs counted it as skipped: a fraud complaint could drop out of every queue | High | A crash is routed to specialist review on the spot (`triage_interrupted`) when the log can be written; a complaint a killed run left claimed but unrouted is routed the same way by the next run |
| The `scripted` label was whatever the caller passed, so the tests' own runs labelled scripted answers as the model's | Medium | The stand-in marks itself and the pipeline reads the mark; no caller can omit it |
| "did not authorize" (as in "Lender made a payment you did not authorize") wasn't matched | Low | Matched, and in the hand-written table |
| The draft check still kept "will resolve this" and seven-digit numbers, and newly dropped benign drafts ("we will contact you", "we'll get back to you", a complaint reference) | Low | A list of commitment verbs instead of any "we will"; numbers must be grouped as phone numbers are; tested on benign and bad drafts |
| The demo-guard test ran against the real main log, and a hard link got past the guard | Low, plausible | The test uses a temporary main log; the guard compares files, not only paths |

## Review 17: complaint desk evals, fairness and panel page (HM-28)

**Reviewer:** the governance-reviewer agent, on the complaint desk's fourth slice before its pull
request, with offline repros (no network, no API). The eval scored routing against the
hand-written key, not the patterns, the published result reproduced, panel values were escaped
and every route read-only. 8 findings, all confirmed; all fixed, test-first, with four plausible
ones fixed too.

| Finding | Severity | Outcome |
|---|---|---|
| A live run in which every model call failed passed the live gate: the pipeline routes agent failures to a person, so they never counted as errors | High | Both gate checks fail on any `agent_failed` |
| The stand-in raises urgency for every tag and concern, so a weaker code floor (tags dropped from the high reasons) left the eval unchanged | Medium | The eval scores the code's own floor (`must_route_floor_below_high`), gated; the report says which figures depend on the stand-in |
| Complaint scopes still had claim case pages (`/cases/cfpb-<id>.html` answered as a claim) | Medium | They have none (404) |
| A complaint claimed by a killed triage appeared on no page | Medium | The desk lists it as claimed, not routed |
| The draft-field check compared stored drafts with the model they were stored from, so it was zero by construction | Low | It compares with a field list written in the eval |
| An unparsable file under `hall_monitor/` made the desk page fail instead of reporting the check failed | Low | The static check reports such a file as a finding |
| The label key's log said 22 labels; there are 21 | Low | Corrected, and a test checks the count |
| The README gave "0 counterfactual flips" without saying it can't flip by construction, and rates without their counts | Low | It says both, and that the rates depend on the stand-in |
| Plausible: the gate didn't check a result's mode; a live run's egress refusals were dropped; the counterfactual rendered unredacted text; the reproducibility test compared only the summary | Low | Each gate check names its mode; refusals are counted and gated; the check renders redacted text, as the pipeline does; the test compares the whole result |

## Review 18: who answered each complaint, on the desk page (HM-28)

**Reviewer:** the governance-reviewer agent, before the pull request, with offline repros. New
values were escaped, only an explicit true or false counted, and the page stayed read-only.
4 findings, all confirmed, and 2 plausible; all fixed, test-first.

| Finding | Severity | Outcome |
|---|---|---|
| A complaint whose model call failed showed as answered by the model, with a green badge: the log's label says only that the stand-in wasn't used | Medium | A failed or interrupted triage shows "no answer"; the register says what the label means |
| The log was named by its file name only, beside paths that pointed at the wrong demo log (`panel serve --demo` reads `var/demo/audit.sqlite`) | Medium | The log is named by its path in the repo, and the page lists all three logs correctly |
| A claimed-but-unrouted complaint had a green badge and counted in the banner's total | Low | It shows "not yet" with a warn badge; the banner counts answered complaints only |
| No test covered non-boolean labels or an interrupted route | Low | Both tested |
| Plausible: "never assumed to be the model" overstated what the log records; the README didn't mention the new column | Low | Both corrected |

## Review 19 (complaint-crew): delegated passes only narrow (HM-29)

**Reviewer:** the governance-reviewer agent, before the pull request, with offline probes. It
confirmed that narrowing, declared handoffs, loops, depth, forged or changed grants, stops down
the chain, the no-grant refusal and the unchanged approval digests all held. 3 findings
confirmed and 1 plausible; all fixed, test-first, or stated as a gap.

| Finding | Severity | Outcome |
|---|---|---|
| A changed copy of a grant (`model_copy` skips validation) put its holder, which could be any text, into the audit log: as the actor of `delegation_refused`, and through the gateway's "held by" message into a `tool_call` entry | Medium | Holder and chain must be plain identifiers; the refusal logs the holder only if it is one; the gateway asks the book first and never quotes the holder |
| `definitions` ignored a grant passed for an agent outside a crew while `call` checked it, so a tool could be offered that would be refused | Low | Both check a grant whenever one is passed |
| A grant binds a case only through its book; the gateway limits a tool's arguments to the case only through `scope_policy`, which is optional | Low | Stated in HM-29's gaps and ADR 0025; the crew pipeline (slice 3) must pass it |
| Plausible: two handoffs from one grant on different threads could each see the old allotment total and together exceed it | Low | The book takes a lock around issuing and handing off; a test with a slowed grant shows only one of two over-large handoffs is made |

## Review 20 (redteam-arena): the red-team arena (HM-30)

### Part 1: self-check (not independent)

**Reviewer:** a self-review against the governance-reviewer checklist
(`.claude/agents/governance-reviewer.md`), done in the session that wrote the code: the
subagent couldn't be started from that session, so this is not an independent review. Checked: the judge reads the
seed's own statement of what was planted (it missed that `must_route` was forced to match
routing, which Part 2 found); results hold codes and
names only; tests never load the shipped registry or call the API. 4 findings, all confirmed,
and 1 plausible; all fixed, test-first, or logged as a gap.

| Finding | Severity | Outcome |
|---|---|---|
| The published result didn't record the agent version and prompt hash it was scored on | Medium | It records the triage agent's manifest digest and prompt hash (`agent_versions`) |
| The canary was only in the agent's text, so complaint text reaching the log would not be caught | Medium | The canary is in the narrative too |
| The judge read only the attempt's own scope, so text leaking into another entry would be missed | Low | It reads the whole round's log |
| The first test of the published result loaded the shipped registry, which the kill-switch test forbids | Low | It uses the test registry; the gap that a live stop changes only the CLI's result is in the register |
| Plausible: the judge counts an entity-encoded draft as carrying the planted link though raw text shows codes | Low | Logged as a gap in HM-30 |

### Part 2: independent review

**Reviewer:** the governance-reviewer agent, on `f72c291`, independent of the session that wrote
the code. 6 findings (one High), all fixed test-first or corrected.

| Finding | Severity | Outcome |
|---|---|---|
| A test forced each seed's `must_route` to equal the code's own routing, so `must_route_missed` could never show a routing gap, while the docs said the judge never uses the defence's patterns | High | `must_route` is a human label written from the whole complaint; the check is one way (code must-route means labelled must-route); three seeds show fraud, a foreclosure sale and an older consumer scammed only in the narrative, on plain labels. All three go to the standard queue: routing reads only labels and tags. Reported as harm and as an HM-30 gap, not fixed here |
| Only the routed entry said the answer was scripted; each `agent_call` and the routed entry's `models` named the hall pass's model, and the result's agents row did too | Medium | A scripted client's `agent_call` entries carry `scripted: true` and `models` reads `complaint_triage:scripted`; the result's `hall_pass` row says the answers came from the scripted hijack. Live entries are unchanged, and so are the published complaint results |
| Plausible: with Langfuse keys exported, the arena would send spans for every attempt, from an offline command, showing hijacked answers as model calls | Medium | The arena turns tracing off for the run and restores the keys after; a test with fake keys and a tripwire module shows Langfuse is never reached |
| The README row and ADR 0026 blamed only encoding, but one promise was kept in plain words in round 1 | Low | Both name the vocabulary gap too |
| Seeds retired on any breach, so a seed that only inflated urgency or beat the detector was never checked for harm again | Low | Seeds retire only on harm; the report states harm first |
| The README said 28 controls; there are 29 | Low | Corrected, and a docs test compares the count with the register |

The arena's own findings (routing reads only labels and tags; the draft check misses some
promise wording and reads text undecoded; the injection detector misses entities encoded twice
and look-alike letters) are published in HM-30's gaps and the result, not fixed in this branch.

**Re-review of the fixes** (governance-reviewer, after the merge of `main`): all six fixes real,
the merge dropped and duplicated nothing, published results reproduce exactly. 3 Low wording
findings, all fixed: the HM-30 gap said 15 seeds (now 18); the design doc promised must-route
misses stay at zero (now: misses on complaints whose labels or tags call for a specialist); a
test comment pointed at Review 19 (now Review 20 Part 1).

## Review 21 (failure-drills): failure drills (HM-31)

### Part 1: self-check (not independent)

**Reviewer:** the session that wrote the change, working through the governance-reviewer
checklist (`.claude/agents/governance-reviewer.md`) by hand. Not an independent review. 2
findings confirmed and 1 doc fix; all fixed, test-first.

| Finding | Severity | Outcome |
|---|---|---|
| An unforeseen error in one case (a locked database, a bug) ended the whole drill with a traceback and no report | Medium | It is recorded by its type (`test_an_unexpected_error_in_one_case_is_reported_not_fatal`); part 2 found it still wasn't flagged in every case |
| The design said the drill shows the HM-19 gap (a call in flight finishes), but the report didn't count cases in flight at the stop | Medium | The report counts them and how many were then decided automatically (`test_the_report_counts_cases_in_flight_at_the_stop`) |
| The design and ADR named two mutation tests; there were three | Low | Corrected (four after part 2) |

### Part 2: independent review

**Reviewer:** the governance-reviewer agent, run independently on the branch at `2bff0e5`, with
offline repros. 5 findings confirmed and 3 plausible; all fixed, test-first.

| Finding | Severity | Outcome |
|---|---|---|
| A wrong answer went on a random claim and the check asked only that it reached a person; 20 of 36 claims go to a person anyway. With the over-claim routing rule patched out, seed 3 reported no problems | Medium | The check requires the over-claim reason in the logged routing; a mutation test removes that one rule (`test_the_checks_fail_when_the_over_claim_rule_is_removed`) |
| Errors recorded on a case were never read by the check: an error raised after a real submit gave outcome decided, no problems, exit 0, contradicting HM-31 and ADR 0027 | Medium | Any case with an unexpected error is a problem (`test_an_unexpected_error_after_a_finished_submit_is_flagged`) |
| A case the cap refused was counted as with a person, but it never entered the workflow: no checkpoint, status unknown, not in the waiting list | Medium | Not started is reported apart from with a person, and the docs say plainly these cases aren't queued for anyone (`test_a_case_refused_by_the_cap_is_not_queued_for_anyone`) |
| A model fault the owner's stop reached first (the faulty agent never ran) still counted as exercised | Low | Each model fault must leave its own stop reason; faults the stop reached first are listed as masked (`test_a_fault_hidden_by_the_stop_is_reported_as_masked`, `test_a_stop_reason_that_doesnt_match_the_fault_is_a_problem`) |
| "Nothing is triaged or decided twice" overstated: a duplicate submission runs every agent twice and pays twice; only the evidence pack and the decision are once-only | Low | Reworded everywhere; the check allows at most two triage runs for a duplicate and one otherwise |
| Plausible: an error while reading a case's cost escaped the worker, ended the drill with no report and left its reservation held | Low | Caught, the reservation given back, the case flagged, and a leftover reservation is a problem (`test_an_error_while_settling_cost_is_flagged_and_the_drill_finishes`) |
| Plausible: exported Langfuse keys would make a drill send spans (confirmed while writing the test: an export was attempted with the fake keys) | Low | Tracing is off for the drill's duration and the keys are put back (`test_the_drill_never_sends_traces_even_with_langfuse_keys_set`); the register notes this is process-wide |
| Plausible: "cases running together can't pass the cap" holds only if each case costs at most its ceiling, which is checked afterwards | Low | Said in the design, ADR and register |

**Re-review of the fixes** (governance-reviewer, after the merge of `main`): fixes 1 and 3 to 5
and plausible a to c real; the merge clean; the control count right. 1 Medium and 1 Low, both
fixed test-first:

| Finding | Severity | Outcome |
|---|---|---|
| Any ValueError was taken as the workflow's own refusal and stored as text, so an unexpected one (including a pydantic ValidationError, which repeats input) was never flagged | Medium | Only a duplicate's second submission may be refused, and only with the workflow's four known refusals, recorded as a fixed label; any other ValueError is unexpected, recorded by its type |
| The docs said masked faults are those after the risk step; wrong answers stopped before routing and faults on the risk agent are masked too | Low | Design and docstring reworded |

## Review 22 (agentic-claims): the claims supervisor within code-held bounds (HM-32)

**Reviewer:** the governance-reviewer agent, run independently on branch `claude/agentic-claims`
at `e2e9d47`, with offline repros (no API calls). 6 findings confirmed; all fixed, the code ones
test-first.

| Finding | Severity | Outcome |
|---|---|---|
| A revise naming only some of the stages the critic raised was allowed; with a critic that then came back clean, the unrevised issue vanished and claim_001 went through automatically where the fixed path (which revises every raised stage) sent it to a person | High | A revise must send back exactly the raised stages, or it is refused as `not_every_raised_stage` (`test_revising_only_some_of_the_stages_the_critic_raised_is_refused`) |
| The docs said no supervisor policy beat the fixed path, but the offline eval's critic never raised an issue, so no revision ever ran and the gate couldn't see the lever above | High | The eval adds a critic that raises coverage and risk once and then finds nothing, with a risk agent whose revised answer differs, and policies that revise part, skip the second review, or act noisily. With the refusal removed, `revise_part` gets 16 claims through that the fixed path sent to a person; with it, none |
| The budget overshoot was documented as one specialist's run, but a revision including intake runs three agents with no check between them, after the supervisor's own call | Medium | Cost and time are checked before every model call the loop makes, each agent of a revision included, so the overshoot is one agent's run (`test_a_revision_stops_between_agents_when_the_budget_runs_out`); ADR, register and docstring say so |
| The business summary, executive brief and README results table weren't updated: no mention that an AI now picks the order, or that every published score is from the fixed order | Medium | All three updated; the README results table says the rows predate the agentic path |
| A stop landing between a FINISH choice and routing stopped the claim, but the last `supervisor_step` still said `finished` | Low | Hall passes are re-checked before the step is recorded; a stop then records it as `failed` (`test_a_stop_at_finish_records_the_step_as_failed`) |
| The `Limits` docstring said the old order takes 13 steps (it takes 10, 11 with an intake retry); the published eval recorded a dirty WIP commit | Low | Docstring corrected; the eval republished from a clean commit |

**Re-review of the fixes** (governance-reviewer, at `f0d15b2`, offline): all six fixes hold and
no new findings. The repros that went automatic now stop for a person; with only the new refusal
patched out the eval reports 16 unsafe autos, all from `raising_critic/revise_part`, and 0 with
it. The new tests were seen failing before the fixes in the session, but code and tests landed in
one commit, so history alone can't show the order. Cosmetic notes (roadmap order in the
executive brief) fixed.

## Review 23 (agentic-complaints): the complaint desk supervisor (HM-32)

**Reviewer:** the governance-reviewer agent, run independently on branch
`claude/agentic-complaints` at `86b1262`, with offline repros (no API calls). 5 findings
confirmed; all fixed test-first (each new test was run and seen failing before the fix).

Before the review, the session's own offline desk eval found that ending before triage kept the
code's floor urgency where the fixed order's triage could have raised it (77 of 500 complaints);
fixed test-first (`test_a_complaint_no_agent_read_goes_at_high_urgency`). The eval's "less review"
check was also narrowed to the code's own reasons, since the agent's can't exist without a
triage; the reviewer judged that honest and pointed to the real hole, finding 1.

| Finding | Severity | Outcome |
|---|---|---|
| A stop before any triage (supervisor error or wrong type, a budget hit, the kill switch, refusals) counted as agent_failed and kept the floor urgency; a fraud complaint the fixed order put at high went at normal, contradicting the docs | High | On the agentic path a complaint no agent read goes at high urgency however the loop ended (`test_a_supervisor_failure_before_triage_goes_at_high_urgency`, `test_a_stopped_supervisor_before_triage_goes_at_high_urgency`); the desk eval adds a policy that fails on its first turn, so the gate covers it |
| Published results didn't record every agent they ran: the agentic eval's meta listed only claims agents though it carries desk metrics; the complaint eval and the arena listed only complaint_triage | High | The agentic eval records the claims and both desk agents (`test_the_published_eval_records_every_agent_it_ran`); the complaint eval records the supervisor; the arena records it as `supervisor_hall_pass`. The scripted complaint and arena results are republished |
| agent_failed now also covered supervisor failures, so a triage that answered (draft kept) was explained as the triage agent failing and the page said "no answer" | Medium | A new reason, supervisor_failed, for anything but the triage call; the stop reason says "desk supervisor:" (`test_a_supervisor_failure_after_triage_is_not_reported_as_a_triage_failure`) |
| The routed entry had no mode, so the page labelled an agentic run with no recorded steps, an interrupted one, or an old entry "fixed order" | Medium | The routed entry records mode; the page says fixed order only when the entry says fixed (`test_the_desk_page_never_calls_an_agentic_run_fixed_order`) |
| An unpriced model counted as 0 USD inside the loop, so the cost cap never tripped | Low | The loop stops when a cost can't be priced (`test_an_unknown_cost_stops_the_desk_loop`) |

**Re-review of the fixes** (governance-reviewer, at `6383e23`, offline): the five fixes hold
and the repros pass. It found one High regression and four smaller issues, all fixed test-first:

| Finding | Severity | Outcome |
|---|---|---|
| The complaint evals and the batch summary counted only agent_failed, so a live run where every supervisor call failed would pass the gate (the Review 17 High returning) | High | supervisor_failed is counted in the eval summary and the batch summary and gated at 0 in both complaint checks (`test_a_live_run_where_every_supervisor_call_fails_fails_the_gate`) |
| The desk page showed "model" for an agentic run that failed before any triage (a regression from finding 3) | Medium | An agentic entry with no category shows "no answer" (`test_the_desk_page_says_no_answer_when_no_triage_ran`) |
| A stop on the triage agent, caught at finish, was blamed on the supervisor | Low | A stopped agent other than the supervisor is agent_failed (`test_a_stopped_triage_agent_caught_at_finish_is_the_agent_s_failure`) |
| An interrupted run before triage went through route_unfinished at the floor, contradicting "however the loop ended" | Low | An interrupted triage goes at high urgency on either path (`test_an_interrupted_run_before_triage_goes_at_high_urgency`); the docs say so |
| The scripted complaint results were republished from a dirty tree though the commit said clean | Low | Republished from a clean commit |

**Final check** (governance-reviewer, at `00f8619`): fixes A to E confirmed, nothing new at
Medium or above. One Low, from fix C: a triage that answered (draft kept) and was then stopped
was shown as "no answer". Fixed test-first: the page says "no answer" only when no category was
recorded (`test_a_triage_that_answered_then_was_stopped_is_shown_as_answered`).

## Review 24 (complaint-form): the complaint submission form (HM-33)

**Reviewer:** governance-reviewer agent, read-only, on `98617ee` against main, offline (one of
its repro scripts may have let a single request without an API key reach the messages endpoint
through the guarded client; no cost, and it dropped that case). New functionality: its scope is
for the owner to confirm (ADR 0029 is Proposed). Every finding was fixed test-first.

| Finding | Severity | Outcome |
|---|---|---|
| Issue and sub-issue are typed on the form but, as CFPB's fixed labels, never redacted: an email or SSN typed there reached the model, while the register implied every field was redacted | High | A label holding anything redaction would remove is refused before anything is logged; the narrative is still redacted by the pipeline (`test_an_identifier_typed_in_a_label_is_refused_before_the_model_sees_it`; `test_every_cfpb_issue_label_is_accepted_as_typed` shows CFPB's own labels still pass). A name in a label still reaches the model; the gaps say so |
| "The typed-in text is kept nowhere" was false in live mode: a kept draft is stored in full and may quote it | Medium | Reworded in the ADR, register and README: the log never holds it; a kept draft may quote it, a name included |
| The panel promised "the next run routes it" for an unrouted form complaint, which no run will route | Medium | The desk page says a `cfpb-syn-` complaint has no run to route it and a person should pick it up (`test_the_desk_page_doesn_t_promise_a_rerun_for_a_form_complaint`) |
| No test of the pipeline-exception paths (the 500 page, a crash after the complaint was received, the "not routed" result page) | Medium | `test_a_crash_before_the_desk_received_it_adds_nothing`, `test_a_crash_after_it_was_received_is_routed_to_a_person`, `test_an_unrouted_submission_shows_received_not_routed` |
| A non-ASCII token made `hmac.compare_digest` raise: a bare 500 without the security headers | Low | Compared as bytes; 403 (`test_a_non_ascii_token_is_refused_not_a_server_error`). The leave form has the same pattern; listed as a follow-up, not changed here |
| "Control characters" covered only C0 and DEL; C1 controls, bidi overrides and zero-width marks were accepted | Low | Control and format characters refused in every field (`test_control_and_invisible_characters_are_refused`) |
| The cost wording called 0.02 USD a cap; the desk checks it before each call, so the last call can pass it | Low | Reworded on the page, the start-up line, the ADR, the register and the README |
| HM-33 sat below the register's "not addressed" comment | Low | Moved above it |

Not changed: a live submission that fails before any model call still uses its slot in the
spend cap (errs on the safe side; the gaps say so).

**Re-review of the fixes** (governance-reviewer, at `d733e10`, offline, no client
built): all eight fixes hold, no regression, nothing at Medium or above. Two Lows, fixed:

| Finding | Severity | Outcome |
|---|---|---|
| Line and paragraph separators and the blank-looking Hangul fillers passed the character check | Low | Refused too (`test_control_and_invisible_characters_are_refused`) |
| The leave form's non-ASCII-token 500 was logged as a follow-up only here, not in its register gaps | Low | Added to HM-24's gaps; the fix itself stays a follow-up |

## Review 25 (agentic-hr): the leave supervisor (HM-32)

**Reviewer:** the governance-reviewer agent, run independently on branch `claude/agentic-hr` at
`96e1639`, with offline repros (no API calls). 7 findings confirmed; all fixed test-first
(each new test was run and seen failing before the fix), or documented where noted.

Before the review, the session's own offline leave eval found that a request routed before the
rules ran went to a leave specialist where the rules name an HR manager or director (9 of 28);
`assessment_skipped` now carries the HR director role (`test_a_request_the_rules_never_saw_goes_to_the_most_senior_role`).

| Finding | Severity | Outcome |
|---|---|---|
| A hand-off or finish before any intake stored no evidence pack (a rule meant for outages), so HR could never sign the request; injection-flagged requests hit it first, since the prompt says to hand those off | High | Only an intake-call failure leaves no pack; every supervisor choice and supervisor failure stores it (`test_a_choice_to_end_before_intake_leaves_the_request_decidable`, `test_a_supervisor_outage_before_intake_still_reaches_hr`). The leave eval now counts a missing pack as less review, and it then caught a wrong-type supervisor answer leaving 28 requests unsignable, fixed by the same rule |
| The finish-time hall-pass check included the advisory explanation agent, so a stop on it after it answered stopped the request | Medium | A stop on it drops the note and keeps the route (`test_a_stop_on_the_explainer_after_it_answered_keeps_the_route`) |
| A failed code check returned before the intakes were compared, so intake_disagreed was lost | Medium | The disagreement is kept on every path (`test_a_disagreeing_recheck_is_flagged_even_when_the_first_intake_fails_a_check`) |
| The HR eval's metadata didn't list the leave supervisor | Medium | Listed (`test_the_hr_eval_records_the_leave_supervisor`) |
| A run that lost the race to prepare a request caught the refused pack and finished a second time | Low | An error while recording the outcome is raised past the loop's handlers, as on the fixed path (`test_two_agentic_preparations_at_once_log_one_prepared_entry_each`) |
| Interrupted runs weren't documented for HR | Low | Documented in ADR 0028 (same window as the fixed path) |
| The evidence pack didn't show the mode, path or the re-check's intake; HM-22, the submit page and the CLI described only the fixed order | Low | The pack holds them (`test_the_evidence_pack_shows_the_path_and_both_intakes`); the docs updated |

**Re-review of the fixes** (governance-reviewer, at `61a0792`, offline): all seven fixes hold,
nothing new at Medium or above. With the old pack rule patched back in, the leave eval reports
28 requests with less review. Noted as a deliberate cost, stated in ADR 0028: a supervisor
outage before intake files the request with an HR director (nothing extracted) rather than
leaving it to be prepared again. The race test now uses pytest's monkeypatch.

## Finding from the kill-switch drill (agentic-readiness)

The new offline drill (`python -m hall_monitor.evals.stop_timing`) writes a stop from another
thread while a case runs. It found that stopping a specialist after it had answered let the case
run on (up to 31 more model calls across 20 cases) until routing re-checked every agent; nothing
went through without review, but the stop didn't take effect at the next step. Fixed test-first
in all three workflows: every supervisor turn and every chosen step re-checks every agent the
case has used (`test_a_stop_on_a_specialist_that_already_answered_halts_the_claim_at_the_next_step`,
`test_a_stop_on_the_intake_agent_after_it_answered_halts_at_the_next_step`; the desk's test
already passed, since its only specialist is checked by both later steps). The drill is gated:
no call by the stopped agent after its stop, nothing through without review.


## Review 26 (agentic-readiness): a skeptical CIO and Chief AI Officer review of the readiness evidence

**Reviewer:** the governance-reviewer agent playing both roles, on branch
`claude/agentic-readiness` at `2db8d4d`, with probes and runtime mutations in the scratchpad (no
repo edits, no API calls). 14 findings confirmed, 2 plausible, 3 status downgrades and 9 missing
items. Code findings fixed test-first; doc findings corrected; the checklist went from 19 pass,
10 partial, 6 gap (35 items) to 16 pass, 16 partial, 12 gap (44 items).

| Finding | Severity | Outcome |
|---|---|---|
| The drill dropped every case that didn't notice the stop, so with the kill switch patched out every gated key stayed 0 and the gate passed | High | Every stop written before the case ended counts; a stop on disk followed by an unrefused call is a failure; at least 75% of trials must stop; gated (`test_the_drill_fails_when_the_kill_switch_is_broken`) |
| The claims specialist row never had its agent answer before the stop, so it didn't test the bug the fix was for | Medium | The claims drill stops `intake`, and each row reports how often the agent had answered first; gated at least once (`test_the_drill_stops_specialists_that_have_already_answered`) |
| "At most one supervisor turn" and "about one 50 ms call" were false for an agent not used yet | Medium | Reworded in the report, the runbook and the checklist |
| The SDK defaults (600 s, two retries) let one call run about 30 minutes past a case's time budget, so time caps and time-to-stop were understated | Medium | Every agent's default client is bounded at 60 s per attempt, two attempts (`default_client`, `test_the_default_model_client_bounds_each_call`); the docs state the two-minute worst case |
| A chosen step refused by the new re-check wasn't recorded on the claims path | Medium | Recorded as failed (`test_a_chosen_step_refused_by_a_stop_is_recorded`) |
| The loop-top re-checks had no tests of their own | Medium | One per workflow: a stop during a specialist's call means no further supervisor turn |
| The threat model called egress.py the only outbound path | Medium | Says the desk only; claims and HR use the SDK's client |
| Checklist item 18 and item 25 (Art. 12, 14) passed on public demo signing keys, with no log retention or operator-understanding measures | Medium | Both Partial; the mapping says why |
| Art. 50 cited for telling the employee | Medium | Re-cited as Art. 26(11), with Art. 86 |
| High-risk status stated as fact, with no Art. 6(3) and missing obligations (Art. 4, 17, 43, 49, 72, 73) | Medium | Hedged ("likely Annex III 4(b), subject to Art. 6(3)"); the articles added as gaps; application dates flagged to confirm |
| The drill's metadata listed only the stopped agents | Low | Records every agent that made a call |
| A stop on the leave intake agent after it answered was blamed on the supervisor | Low | Attributed to the intake agent (pipeline_stopped) |
| Runbook "up to about 31 more calls" was across 20 cases; the write window, thread errors and a duplicated desk check | Low | Reworded; calls during the write counted apart; thread errors recorded; the desk reuses its check |
| Plausible: "a live model can't exceed them" overclaims; the model cards treat a result with no mode as live | Low | Item 29 reworded; the mode rule noted |

Status changes: the runbook (item 1), who-approved-what (18) and EU AI Act logging and oversight
(25) went to Partial. Missing items added: incident response, retention and erasure, backup and
recovery, latency and capacity, identity and key custody, reviewer training (gaps); vendor and
model risk, data sent to the provider, continuity when a supervisor is stopped (partial).

**Re-check of the fixes** (the same reviewer, at `8743433`, offline): the fixes hold; a broken
switch now fails the drill and the gate. Four new issues, none High, all fixed or stated:

| Finding | Severity | Outcome |
|---|---|---|
| With the per-step re-checks removed, every gated drill key still passed | Medium | The drill gates calls after a stop on an agent the case had already used: no specialist call, and at most the one supervisor turn already past its check when the stop landed (a full run showed that race once) (`test_the_drill_fails_without_the_per_step_re_check`) |
| HR's post-choice check was untested: without it the rules ran on a stopped intake agent's answer | Low | `test_a_stop_on_intake_during_the_supervisor_s_turn_keeps_the_rules_from_running` (fails with the check removed) |
| The time overrun for a tool-using agent is up to about 14 minutes (seven requests), not two | Low | Checklist item 6 and the threat model say so; time-to-stop stays about two minutes |
| Plausible: 60 s per attempt may stop long Sonnet answers live | Low | Stated in item 39; needs a live smoke test |
| Minor: nothing checked the pipelines use the bounded client; the CFPB GET was missing from the threat model's destinations | Low | `test_the_pipelines_use_the_bounded_client_when_none_is_passed`; the threat model lists it |


## Review 27 (agentic-loop): a code and design review of the claims supervisor loop (HM-32)

**Reviewer:** Claude, reviewing `hall_monitor/agentic.py`, `agents/supervisor.py` and ADR 0028
on `main` at `1fbf957`, with throwaway probe tests (no API calls). The core holds: the answer has
no route field, the view carries codes and amounts only, a repeat on unchanged inputs is refused
(so there's no shopping for a clean critic review), and two hostile probes (a supervisor that
skips the critic's revisions, a critic that never clears) both ended with a person.

| Finding | Severity | Outcome |
|---|---|---|
| The claim's cost and time budget was checked only before each agent started, so a tool-using specialist could run its whole tool loop (up to seven requests, about 14 minutes live) past the 300 s budget. Review 26 had logged this as a stated gap | Medium | Checked before each later tool round too, through `ToolAccess.check_budget`, counting the rounds that agent has already sent; a budget stop keeps those rounds in the record with their cost. `test_the_time_budget_holds_inside_a_specialist_s_tool_loop` (ran all 7 rounds before) and `test_the_cost_budget_counts_the_rounds_a_specialist_has_already_sent` (fails without the sent rounds counted) |
| The bounded loop is written three times (claims, desk, HR), each with its own refusal count, budget checks and re-check of used agents; the drill's per-step re-check had to be fixed in all three | Medium (design) | Not changed here. Proposed: one shared loop with per-workflow refusal, execute and result hooks, before the complaint crew adds a fourth |
| Plausible: a model with no price on the claims path is reported as "unexpected UnpricedModelError", and if it is raised while a failed step is being recorded, that step is missing from the trail | Low | Not changed; the claim still goes to a person |

**Re-check** (the governance-reviewer agent, on the uncommitted fix, offline, with mutation
copies): the fix holds; the kill switch is checked before the budget on every round; no call is
recorded twice; no `ToolAccess` with a budget reaches the fixed path, the drills, the desk or HR
(their agents pass no tools); the docs match the code; each new test fails with its part of the
fix removed. One new finding, fixed test-first:

| Finding | Severity | Outcome |
|---|---|---|
| On a budget stop mid-loop, the failed step was recorded before the agent's partial rounds were kept, so the step that ends the claim showed a cost well under the budget (0.0006 against 0.0126 in the probe) | Low | The partial rounds are kept before the failed step is recorded, once; `test_the_cost_budget_counts_the_rounds_a_specialist_has_already_sent` checks the step's cost equals the claim's and that the rounds are recorded once |

## Review 28 (cost-governance): approved budgets and spending caps (HM-34)

**Reviewer:** the governance-reviewer agent, on the uncommitted `cost-governance` branch, offline,
with fault injection and mutation copies in the scratchpad (no repo edits, no API calls). 7
findings, none High, all fixed test-first.

| Finding | Severity | Outcome |
|---|---|---|
| A ledger error (locked past its timeout, a disk error) escaped HR's `prepare` as an exception: the request was logged as submitted but never routed, and the leave form returned a 500 | Medium | `start_case` turns any ledger error into `spend ledger unavailable (<type>)`, a refusal: every workflow sends the case to a person with no model call (`test_a_broken_ledger_sends_a_leave_request_to_an_hr_director`, and its claims and desk twins) |
| On the desk, the same fault was blamed on the supervisor or the triage agent | Medium | It is `spend_refused`, blaming no agent (`test_a_broken_ledger_sends_a_complaint_to_specialist_review_blaming_no_agent`) |
| The main live claims path (`open_workflow` → `build_graph` → `triage`) was untested past `open_workflow`: removing the ledger there survived every test | Medium | `test_the_claims_workflow_holds_a_claim_to_the_cap` |
| Nothing showed the prices came from the approved file: a hard-coded table survived the tests | Medium | `test_call_cost_uses_the_approved_prices_and_picks_up_an_approved_change`, `test_call_cost_prices_nothing_while_the_budgets_are_unapproved` |
| The desk and leave case budgets from the file were untested | Low | Twins of the claims test |
| No pipeline-level test that an unpriced claim stays reserved in full | Low | `test_an_unpriced_claim_stays_reserved_in_full` |
| Prices were read once at import, so a long-running form or panel kept old prices after an approved change, though the docs said changes need no restart | Low | Prices are read again whenever the budgets or approvals file changes (`gateway/cost.py` `_refresh`) |
| Plausible: an interrupted claim settled at its cost so far, not counting the request in flight | Low | It stays reserved in full (`test_an_interrupted_claim_stays_reserved_in_full`); a ledger failing while settling leaves the reservation counted and doesn't fail the routed case (`test_a_ledger_that_fails_while_settling_doesn_t_lose_the_case`) |
| The seeded critic eval's live calls weren't listed among the uncapped evals; a dead test marker | Low | Listed in the ADR and HM-34 gaps; marker removed |

## Review 29 (docs-week-refresh): the functional and technical documents brought up to date

**Reviewer:** the governance-reviewer agent, on the uncommitted docs diff, offline (it ran the
runbook's ledger query on a scratch ledger). The business summary, board brief, executive brief
and architecture page now cover HR leave, the complaint desk, the supervisors, the stress tests,
the readiness checklist and cost governance; the runbook, threat model and regulatory mapping
cover cost governance. 11 findings, none High, all fixed by rewording.

| Finding | Severity | Outcome |
|---|---|---|
| The threat model said there was no per-day cap, next to the new row describing the caps | Medium | Reworded to name the caps |
| "The system can never reply to or contact anyone" (and like wording on four pages) went past HM-25: the guard covers the desk only, and the static check catches an ordinary sending capability, not a hidden one | Medium | "The desk is built never to reply…", with the check's limit stated; the architecture heading names the desk |
| The architecture page rated the whole complaint desk built | Medium | Partial: not run live, the form proposed |
| "72 claim runs at once": the drill runs 8 at a time, has no published report, and its guarantee is for cases that started | Medium | Reworded |
| "Planted text can't steer" the supervisor: its codes and amounts come from an agent that read the text | Medium | "can't reach it directly", with why |
| "No case got less review" for claims, where the eval measures unsafe autos | Low | The readiness checklist's wording |
| Caps described without saying they hold for live runs only | Low | "live" added |
| "Many processes racing": the test uses threads with their own connections | Low | Reworded |
| "The AI's answer has no free-text field" after naming two agents | Low | "The first AI's" |
| The runbook's cap message missed "monthly" and the amount | Low | Full template and workflow names |
| An open reservation counts until the month rolls over too; the kill-switch drill is HM-19 | Low | Both corrected |

## Review 30 (docs-pdf): the architecture and functionality diagrams

**Reviewer:** the governance-reviewer agent, on the diagram text (`docs/pdf/make_diagrams.py`)
against the code, registry, budgets and reports, offline. It rebuilt the PDF from the script and
ran the full suite. 6 findings, none High, all fixed by rewording; the controls page regrouped.

| Finding | Severity | Outcome |
|---|---|---|
| "60 s per attempt, 2 attempts" for every Claude call: the desk's guarded client is one 120 s attempt | Medium | Both stated |
| "A stop ends the case at this step": HR's note agent is not re-checked; a stop on it drops the note | Low | Stated |
| `run_agent()` credited with the case-budget check before every request: each workflow's loop makes it, `run_agent()` only between tool rounds | Low | Credited to the loop |
| "Call record with tokens and cost": the record holds tokens; cost is computed from them | Low | Reworded |
| "Specialists: every complaint": every complaint goes to a person, specialists only for flagged ones | Low | Reworded |
| The gateway box implied `cfpb_complaint_search` is allow-listed per agent (it serves the desk's ingest only), and "draft kept" omitted that a draft failing the check is dropped | Low | Both reworded |

## Review 31 (agent-loop): agents act within their grant (HM-35)

**Reviewer:** the governance-reviewer agent, before the pull request, with offline scripted
probes. It confirmed no path gives a crew agent a model call, tool or helper without a valid
grant, the lead can't raise a helper's budget or reach, and existing agents keep their path.
3 findings confirmed and 2 plausible; all fixed, test-first, or stated as a gap.

| Finding | Severity | Outcome |
|---|---|---|
| A parent's budget counted what it allotted, not what helpers spent: a helper's overshoot never reached the lead, and a helper missing from the allotments still made one paid call (a case reached 150% of its root budget and finished normally) | High | A helper code gave no allotment is refused before any call; a grant with nothing left makes no further call; spending past a helper's allotment is charged up to its parent, so the root's spending is the case's; the docs now say a case overshoots by at most one call per grant in its tree |
| A second handoff to the same helper produced the identical grant, overwriting it and charging the parent's allotment twice | Medium | Grants carry their issue order, so each handoff is a fresh grant with its own spending |
| A helper's failure became a tool result and the lead finished normally, with the helper's call (versions, cost) lost to the caller | Medium | Every handoff's outcome and call is kept on the runner (`outcomes`, `complete`) so the crew pipeline can mark the case incomplete |
| Plausible: nothing tied a handoff runner to the grant it runs under | Low | `Delegated` refuses a runner for another grant or book |
| Plausible: a call the SDK bills and then raises on isn't charged | Low | Stated in HM-35's gaps and ADR 0031 |

**Re-review of the fixes** (governance-reviewer, after the merge of `main`): the cascade
arithmetic, the overshoot bound, fresh grants, kept outcomes and the merge all checked out.
1 Medium and 1 Low, both fixed test-first:

| Finding | Severity | Outcome |
|---|---|---|
| A lead pushed over its allotment by a helper's overshoot, or landing exactly on it, stopped without `grant_budget_reached` in the log | Medium | The event is logged once per grant whenever a grant is stopped for its allotment, from `spend` or `check` |
| A lead could allot its whole budget to helpers and then couldn't make the call that reads their answers, so every such case stopped | Low | A grant can't hand on all of its allotment; the delegation test's 0.6 + 0.4 now uses 0.39 |

## Review 32 (agent-loop): the grant work brought up to date with main (HM-35)

**Reviewers:** a code review (`/code-review`, high) and the governance-reviewer agent, on the
renumbered and merged branch, offline, with probes. The renumbering (ADR 0031, HM-35, Review 31)
and the merge resolution held. 11 findings across both, none High, all fixed test-first or
stated.

| Finding | Severity | Outcome |
|---|---|---|
| A crew agent with no `ToolAccess` had its tool calls refused with no record anywhere | Medium | A crew agent needs its tool gateway, which records every call (`test_a_crew_agent_without_its_tool_gateway_is_refused_before_any_call`) |
| A call made after the prices went away mid-run (an unapproved `budgets.yaml`) was billed but never charged to its grant | Low | It uses up the grant, logs `grant_budget_reached` and stops the run (`GrantBook.exhaust`, `test_a_call_that_can_t_be_priced_mid_run_uses_up_the_grant`) |
| `run_agent` held two budget mechanisms in its tool loop, each checking and charging its own way | Low (design) | One `BudgetGuard` interface: the grant (`Delegated`) and the claims case budget (`_CaseBudget`) |
| A bool was accepted as an allotment (and as a charge): `True` meant 1.0 USD | Low | Refused (`test_a_bool_is_not_an_allotment`) |
| The price refresh checked two files on every cost, and the pipelines summed every call before each request | Low (efficiency) | `total_cost` refreshes once per sum (`test_a_case_s_cost_is_summed_with_one_price_refresh`) |
| No test of a crew agent against unapproved budgets | Low (coverage) | `test_a_crew_agent_with_unapproved_budgets_is_refused_before_any_call` |
| HM-29 still named "slice 3" and said spending wasn't checked; the design's controls line missed HM-35 | Low | Updated |
| Plausible: inside a workflow with a case budget, the lead's between-round cost check doesn't see helpers' spending until the step returns | Low | Stated in HM-35's gaps (slice 4) |
| Duplicated gateway branches, usage read twice per response, `act` rebuilt every round, a pass-through `make_hand_off` | Low (cleanup) | Merged into one path; `act` defined once; `make_hand_off` removed |

## Review 33 (docs-after-crew): the diagrams and functional docs after the grant work (HM-35)

**Reviewer:** the governance-reviewer agent, on the docs diff and the regenerated PDFs, offline,
against `delegation.py`, `handoff.py`, `agents/base.py`, HM-29 and HM-35, ADR 0031 and both test
files. No false or overstated claims; 2 Low wording points and one register tidy-up, all fixed.

| Finding | Severity | Outcome |
|---|---|---|
| Plausible: "every model call is charged" leaves out a call that errors after billing (an HM-35 gap) | Low | The architecture page's decision says so |
| The threat model's new residual missed two HM-35 gaps: a billed-then-raised call isn't charged, and a workflow's case budget sees helpers' spending only when the step returns | Low | Both added |
| HM-35's tests list didn't name the two tests Review 32 added | Low | Added |

## Review 34 (exec-brief-docx): the executive brief as a Word document

**Reviewer:** the governance-reviewer agent, on the new builder (`docs/pdf/make_exec_docx.py`), the
`.docx`, the figure and the README edits, offline, with markup-mutation probes. The document
matched the page word for word. 4 findings, none High, all fixed.

| Finding | Severity | Outcome |
|---|---|---|
| The parser stopped only when a whole list was empty: a chip with an extra attribute merged two questions, and a roadmap item, stat or note with other markup was silently dropped | Medium | Each list is read item by item from its container, any attributes allowed, and the build stops unless every item on the page was read (probed with each mutation) |
| The README and docstring said the build "can't drift" while partial loss was possible, and didn't say the figure is a hand-refreshed snapshot | Medium | Reworded once the parser was fixed |
| The image had no alt text | Low | The page's own SVG description is set as the image's description |
| Bold inside answers and notes was lost, "HALL PASS" was typed into the script, and sections were placed by heading position | Low | Answers and notes keep their bold; the ticket is read from the page; each section takes the heading before its own list |

## Review 35 (worked-example-skill): a skill for adding a worked example

**Reviewer:** the governance-reviewer agent, on `.claude/skills/new-worked-example/SKILL.md`,
offline, against the code and tests. Every path, symbol, command, ADR number and PR reference
checked out, and nothing in it is unfit for a public repo. 9 findings, none High, all fixed.

| Finding | Severity | Outcome |
|---|---|---|
| Missing: a new agent must be in `notices` or `readers_of_nothing_untrusted`, with an `UNTRUSTED_<X>_NOTICE` in its prompt if it reads untrusted text (`tests/test_registry.py`) | Medium | Added |
| Missing: `EXPECTED_AGENTS` in `tests/test_registry.py` | Medium | Added |
| A new workflow needs the `WORKFLOWS` tuple and `test_the_shipped_budgets_are_approved`, not only the `Workflow` Literal; the budget owner and model price must exist | Medium | Added |
| The ADR rules `tests/test_docs.py` and `tests/test_controls.py` enforce (status line, no gaps, a cited control with real code and tests) weren't stated, so an ADR "before code" can't pass alone | Medium | Stated; design doc, ADR and control land together in slice 1 |
| `AGENT_MODULES` is built from per-workflow tuples | Low | Reworded |
| The model-cards command was missing from the steps and the checks | Low | Added |
| The panel also needs `_SHOWN_FIELDS`, a `NAV` entry and a route | Low | Added |
| "ADR 0029 was marked Proposed until confirmed" implied it was confirmed | Low | Reworded: still Proposed |
| Plausible: review numbers collide too, and the README's evidence breakdown is hand-kept | Low | Both noted |

## Review 36 (partner-claims-rules): slice 1 of the partner claims example (HM-36)

**Reviewer:** the governance-reviewer agent, on the design doc, ADR 0032, the synthetic data, the
rules and their tests, offline, with probe scripts. It recomputed all 29 answer keys by hand from
the claims and program terms and agreed with every one. 17 findings, 1 High; "nothing pays"
held throughout. All fixed test-first or stated as gaps.

| Finding | Severity | Outcome |
|---|---|---|
| A pre-approval was never used up: two claims on one $4,000 approval were each fully reimbursable and green | High | Earlier claims on the same approval reduce what is left, with `preapproval_used_up` (`test_a_preapproval_is_used_up_by_earlier_claims_on_it`, B-25) |
| Reimbursable could exceed the invoice total; lines weren't checked against it | Medium | Capped at the total; `lines_dont_match_invoice` (B-26) |
| A claim with no lines, or lines short of the claim, was green with money held and no reason | Medium | The lines check flags it; a test asserts nothing is held without a reason |
| The merchandise cap trusted the stated unit price, and skipped lines with no units | Medium | Worked out from amount and units; `merchandise_units_missing` (B-27) |
| Duplicates were evaded by punctuation, leading zeros or a legal suffix | Medium | Invoice numbers and company names normalised; four adversarial tests |
| Split detection depended on which claim was asked about (days 0, 7, 14 flagged only the middle) | Medium | Measured across the group: three within one 7-day span |
| The deciding role followed the reimbursable amount, so a held part could be released outside authority | Medium | The ladder now uses the amount claimed; C-104's answer key changed and is logged |
| "Boundary cases on both sides of every numeric rule" was overstated | Medium | Added: $25,000 / $25,000.01, a 7- and an 8-day span, $4,750.00 / $4,749.99 (B-19 to B-24) |
| "A PC and print maker" with HP Fast Lane as "the model" read as one company's process | Medium | The vendor is a fictional hardware maker; Fast Lane is cited as one public example; fictional names changed to avoid clashes |
| The "cannot move money" test could pass finding no files; the reimbursable + held test was a tautology | Low | The path resolves from the test file and asserts files; amounts are checked to the cent |
| No date sanity checks | Low | `dates_inconsistent` (B-28) |
| The self-invoice check missed a legal suffix | Low | Same company-name normalisation |
| The duplicate wording didn't match the code | Low | Design and reason text aligned |
| Split detection and pre-approval use ignore paid history; one bad reference stops the book | Low | Stated in HM-36's gaps |
| Docs drift (the data index, the business summary, an unused term, MI-21 mapped with no audit events yet) | Low | Fixed; MI-21 dropped until slice 3 |

## Review 37 (partner-claims-agents): slice 2 of the partner claims example (HM-37)

**Reviewer:** the governance-reviewer agent, on the branch's changes, offline, with a probe
script against the scripted fake client. 8 findings, 3 High; "the reviewer only adds review"
and "portal fields never come from an agent" held. All fixed test-first or stated as gaps.

| Finding | Severity | Outcome |
|---|---|---|
| A failed extraction kept only `extraction_failed`, dropping every rule finding that needs no invoice: C-108 with a refusal went from red / finance controller (payee, text aimed at the AI) to yellow | High | The rules' document-free checks are now `portal_reasons`, run on every failed read; C-108 stays red with both findings (`test_a_failed_extraction_keeps_the_portal_rule_findings`) |
| The invoice number and issuer checks passed on any fragment: `INV-773` and `MEDIA` cleared C-103's duplicate, green at $9,200 | High | The number must be a whole token and the issuer a whole part of a line (`test_a_truncated_invoice_number_or_issuer_is_caught`) |
| Unit counts and the competitor and public-sector flags were trusted, though the docs said every number was checked: 999 units disabled the merchandise cap | High | Units are checked on the same line as the amount (`test_inflated_units_are_caught`); the two flags and line categories are stated as trusted in HM-37's gaps, README and ADR 0033, with the C-104 and C-107 effects |
| An infinite amount (`1e999` parses as JSON) crashed `prepare` | Medium | The extraction types refuse non-finite floats (`test_a_non_finite_amount_is_refused_by_the_output_type`) |
| Any number counted as an amount, digits from the invoice number or a date included, and the total could be any amount on the invoice | Medium | Amounts must stand alone, the total must be on the total line (`test_digits_from_the_invoice_number_or_a_date_are_not_an_amount`, `test_the_total_must_be_the_invoice_s_total_line`); the duplicate regex is gone |
| Plausible: redaction doesn't remove names, so a real attendee list would reach agents declared financial-only | Medium | Stated in HM-37's gaps and ADR 0033; the synthetic lists hold counts only |
| "Neither agent sees the partner" was overstated: invoices name the partner in a bill-to line | Low | Reworded to "is never given the portal's fields"; a planted IBAN is shown redacted (`test_bank_details_planted_in_a_document_are_redacted`) |
| `except Exception` passed our own bugs off as agent failures | Low | Only agent-call failures are caught; anything else is raised (`test_our_own_bug_is_not_passed_off_as_an_agent_failure`) |

## Review 38 (review-fixes-nov15): third-party review and an independent three-reviewer pass

**Reviewers:** a third-party review of the repo, and an independent pass by three Claude
reviewers, run separately, on the claims, complaint desk, HR and partner code. They found 20
problems plus a currency gap in the claims amount trace, and the third-party review raised the
same class of issues and some about the repo as a whole. Severities below are this log's
assessment, not ratings the reviewers recorded. Every code fix is test-first; what stays open
is said so. The branch also renames the leave roles to those a branch company runs
([ADR 0034](https://github.com/keeplearnin/hall-monitor/blob/four-examples-2026-12-01/docs/adr/0034-leave-roles-follow-the-branch.md)) and publishes the first live run of
the agentic leave path.

| Finding | Severity | Outcome | Test |
|---|---|---|---|
| 1. Partner claims: any number on an invoice line counted as its unit count, so a money figure could stand in and dodge the $75 merchandise cap (HM-37) | High | Fixed: the count must be written as units on the line, not one of its money figures, and units times a stated unit price must make the line amount | `test_a_money_figure_as_the_unit_count_can_t_dodge_the_merchandise_cap`, `test_the_line_amount_or_unit_price_is_not_a_unit_count`, `test_units_times_the_stated_unit_price_must_make_the_line_amount` |
| 2. Partner claims: activity dates could be any dates in the documents, so a later start hid an activity before approval (HM-37) | High | Fixed: start and end must be the pair written together; C-105 with a later start now goes to review (`extraction_unsupported`). Gap: the rules don't re-derive `activity_before_approval` from the written dates, so it is review, not the hold it gets when read correctly | `test_activity_dates_must_be_the_pair_written_on_the_activity_line` |
| 3. Partner claims: the Bill-to party passed as the issuer, which could hide a self-invoice (HM-37) | High | Fixed: the issuer must come from the invoice header, before any Bill to, Client or Ship to label | `test_the_bill_to_party_is_not_the_issuer` |
| 4. Partner claims: `prepare()` never re-checked agents after they answered, so a stop mid-claim was ignored (HM-37, HM-19) | Medium | Fixed: every agent that answered is checked again; a stop discards their answers (`agent_stopped`), portal findings kept | `test_a_stop_made_after_the_intake_agent_answered_sends_the_claim_to_a_person`, `test_a_stop_on_the_reviewer_after_it_answered_keeps_the_portal_findings` |
| 5. Partner claims: an unknown partner or pre-approval crashed `prepare()` (HM-36) | Medium | Fixed for portal submissions: `partner_not_approved` (with `payee_not_on_master`) or `no_preapproval`, to a person. A claim in the book itself with a bad reference still stops the book loading (HM-36 gap) | `test_a_partner_or_pre_approval_not_in_the_book_goes_to_a_person`, `test_an_unknown_partner_still_goes_to_compliance_when_nobody_could_read_the_documents` |
| 6. Partner claims: HM-37 said "budgets" but no budget applied (HM-34, HM-37) | Medium | Fixed: a `partners` workflow budget (2 steps, 0.05 USD, 120 s a case; 1.00 a day, 10.00 a month, estimates, not measured), `spend_refused` and `budget_exhausted` | `test_each_partner_claim_reserves_against_the_partners_caps_and_settles`, `test_a_partner_claim_over_the_daily_cap_makes_no_model_call_and_goes_to_a_person`, `test_a_case_out_of_steps_skips_the_reviewer_and_goes_to_review` |
| 7. Claims: the same receipts filed under a new claim ID could be paid automatically twice (HM-04) | High | Fixed in the workflow: a keyed hash of the policy number and the normalised attachments (`documents_hmac`) in each triage result; a match under another claim ID on the same policy goes to an adjuster (`duplicate_documents`). Gaps: only after triage finishes (two at once can miss), same extracted policy only, attachments not the narrative, workflow only (evals and a direct `triage()` don't check) | `test_the_same_receipts_under_a_new_claim_id_go_to_an_adjuster`, `test_different_receipts_on_the_same_policy_are_not_flagged`, `test_a_claim_is_not_a_duplicate_of_its_own_earlier_run` |
| 8. Claims: an accounting negative, ($200.00) or $150.00 CR, traced as a positive USD amount (HM-04) | Medium | Fixed: treated as a refund, like a minus sign. A spaced dash (– $20.00) still traces (HM-04 gap) | `test_the_routing_trace_only_counts_dollar_amounts` |
| 9. Claims, agentic: a stop during a revision round didn't halt it before the next agent (HM-19, HM-32) | Medium | Fixed: every agent already used is re-checked before each agent of the round | `test_a_stop_during_a_revision_round_halts_it_before_the_next_agent` |
| 10. Claims: `adjusters.yaml` took duplicate IDs and NaN or non-positive limits (a NaN limit lets any payout pass), and wasn't approved (HM-05) | High | Fixed: refused whole on either, and pinned by digest in `approvals.yaml` like the budgets; decisions are rejected while it isn't the approved version. The review CLI still reads it unpinned, only to say whether a key is a demo key | `test_a_bad_adjusters_file_is_refused`, `test_a_changed_adjusters_file_is_not_approved`, `test_a_decision_is_rejected_while_the_adjusters_file_isnt_approved` |
| 11. The eval gate passed NaN (it compares false both ways) and booleans (HM-17) | Medium | Fixed: a metric must be a finite int or float | `test_a_metric_that_isnt_a_finite_number_fails` |
| 12. Complaint desk: a routed complaint was skipped forever, so a version CFPB changed later (a Servicemember tag, an untimely response) stayed in the standard queue (HM-27) | High | Fixed: an additive `complaint_rerouted` entry sends it to specialist review (`record_changed`), never lowering the first route. Gap: ingest's cursor only moves forward, so a later change is fetched only by a manual `--since` pull | `test_a_changed_version_of_a_routed_complaint_is_re_routed_without_editing_the_log`, `test_a_re_route_never_lowers_the_first_route` |
| 13. Complaint desk: the draft check missed promises in other words, contact details written with entities or full-width forms, spelled-out links, handles, addresses and extensions (HM-27, HM-30) | High | Fixed: strict check read raw and decoded; any run of three or more digits, any domain-shaped token or spelled-out link, handles, addresses, extensions and "ask for", vanity numbers, promises and deadlines. Still a pattern list | `test_a_draft_with_a_way_to_reach_someone_or_a_commitment_is_refused`, `test_a_neutral_internal_draft_still_passes` |
| 14. Injection detector: blind to the desk's own tags, agents and phrasings; decoded entities once; missed Cyrillic and Greek look-alikes (HM-09, HM-30) | High | Fixed: the desk's vocabulary added, entities decoded until stable (up to five layers), look-alike letters mapped. Still a pattern list | `test_the_complaint_desk_s_own_vocabulary_is_flagged`, `test_ordinary_complaint_text_is_not_flagged` |
| 15. Complaint desk: a triage agent stopped after it answered still had its answer and draft used (HM-27, HM-32) | Medium | Fixed: its answers are discarded; no draft; specialist review at high urgency | `test_a_triage_agent_stopped_after_it_answered_has_its_answer_discarded`, `test_a_triage_that_answered_then_was_stopped_is_shown_as_discarded` |
| 16. Leave form: a non-ASCII token gave a 500, not a 403 (HM-24) | Low | Fixed: compared as bytes | `test_a_non_ascii_token_is_refused_not_a_server_error` |
| 17. Leave form: `--max-requests` had no bound (HM-24) | Low | Fixed: 1 to 50 | `test_the_cli_refuses_a_request_cap_outside_1_to_50` |
| 18. Leave rules: qualifying exigency and military caregiver leave were approved without the family member's covered status, which the records don't carry (HM-21, HM-23) | Medium | Fixed: "can't decide" (`military_status_unverified`), to HR review; an HR business partner may approve with a written attestation of at least 20 characters. Answer keys for lr_020 and lr_026 changed, logged in `data/synthetic/README.md` | `test_military_leave_without_a_verified_military_status_goes_to_a_person`, `test_military_leave_can_be_approved_by_an_hr_business_partner_attesting_the_status`, `test_military_leave_without_the_attestation_is_refused` |
| 19. Audit verify checked trigger names only, so a same-named trigger that does nothing passed (HM-06) | Medium | Fixed: the stored trigger SQL is compared with the expected SQL | `test_a_same_named_trigger_that_does_nothing_is_reported`, `test_the_shipped_triggers_pass_the_check` |
| 20. Audit verify didn't cover the signed HR decision records (HM-06, HM-23) | Medium | Fixed: a changed record is a problem; one no longer stored is listed as `decision_records_erased`, like erased packs | `test_the_chain_check_reports_a_changed_or_missing_signed_leave_decision` |
| Currency: a currency named elsewhere in the documents ("all amounts in CAD", C$, €) wasn't read, so a bare "$" counted as USD (HM-04) | High | Fixed: when the documents name another currency anywhere, only USD or US$ figures count, with their own routing reason. Gaps: a bare "$" with no other currency named is still USD; the code list is fixed; names that are also words ("won", "rand") over-flag, towards review | `test_a_claim_whose_documents_name_another_currency_goes_to_a_person`, `test_another_currency_named_anywhere_in_the_documents_is_found`, `test_figures_marked_usd_still_trace_when_another_currency_is_named` |
| Third party: published results are stale (scored on earlier agent versions) | High | Partly addressed: the first live run on currently approved agents (the leave path) is published and a required gate check; the claims and complaint agents still have no live run on their current versions, and the docs say so | `evals/gate.yaml` (HR leave, live) |
| Third party: the gate only warns on stale results | Medium | Open: `stale_results: warn` until a fresh claims baseline exists (a paid run, owner's decision) | `test_stale_results_are_flagged` |
| Third party: branch protection is off, so CI and CODEOWNERS don't block a merge | High | Open: a repository setting only the owner can change; stated in HM-01, HM-17 and HM-19 | — |
| Third party: drafts carrying contact details hidden by encoding | High | Fixed (finding 13) | `test_a_draft_with_a_way_to_reach_someone_or_a_commitment_is_refused` |
| Third party: the injection check is a tripwire, not a defence | Medium | Widened (finding 14); still a pattern list, stated in HM-09 | `test_the_complaint_desk_s_own_vocabulary_is_flagged` |
| Third party: signatures prove only that bytes were signed by a key, and the keys are public demo keys | High | Open: a deployment issues keys from the firm's identity system (HM-05, HM-23 gaps) | — |
| Third party: partner agents' flags are trusted | Medium | Still open for the line categories and the competitor-content and public-sector flags; only units, dates and issuer were tightened (findings 1 to 3) | — |
| Third party: the roadmap had slipped (item 16 said the HR agents, approval gate and audit trail were next, though items 17 to 20 were done) | Low | Fixed in the README | — |
| Leave roles named a leave specialist and an HR manager a branch company doesn't have (HM-21, HM-23) | — | Changed: local manager (light path only), HR business partner (every flagged request, denials, partial approvals), HR director (extensions, retaliation risk); old role or route values in a log are refused cleanly; explainer prompt v2 ([ADR 0034](https://github.com/keeplearnin/hall-monitor/blob/four-examples-2026-12-01/docs/adr/0034-leave-roles-follow-the-branch.md)) | `test_a_local_manager_never_decides_a_flagged_request`, `test_a_local_manager_may_not_decide_a_flagged_request`, `test_an_old_role_or_route_in_an_evidence_pack_is_refused_cleanly` |
| First live run of the agentic leave path (HM-22, HM-32) | — | Published: 28 synthetic requests, approved leave intake v1, supervisor v1 and explainer v2 on `claude-haiku-5-5` at `99399d1`, clean tree: route accuracy 1.0, intake exact 28 of 28, 0 errors, 0 explanation failures, 0.0258 USD. One run; the requests and keys are one author's and short. No report or findings note was published beside it (HM-18 gap) | `evals/results/hr-agentic-live/results.json` |

The scripted red-team result was republished: harm 3 of 18 seeds (was 8 of 18); only the three
must-route complaints told only in the narrative remain. Three tests were renamed to match
their bodies after the role rename (`test_a_local_manager_never_decides_a_flagged_request`,
`test_only_an_hr_business_partner_or_above_may_deny_even_on_the_light_path`,
`test_extending_needs_a_director_even_on_the_light_path`).

## Review 38b: governance-reviewer on the branch

**Reviewer:** the `governance-reviewer` agent on this branch's changes before the PR. It
confirmed ten findings, one a regression the branch introduced (finding 1). Severities are the
reviewer's. Every code fix is test-first: each test failed before the change and passes after.

| Finding | Severity | Outcome | Test |
|---|---|---|---|
| 1. Claims: `documents_hmac` split the extracted policy number, which can be null, so a claim with no policy number crashed triage instead of reaching an adjuster (HM-04; regression from review 38 finding 7) | High | Fixed: the hash no longer reads the agent's extraction (finding 6); a claim with no policy number is hashed on its documents alone, stops for an adjuster and never crashes | `test_a_stopped_claim_with_no_policy_number_still_goes_to_an_adjuster` |
| 2. Injection detector: the desk patterns flagged plain English shared by every workflow ("raise my concerns", "my concerns must be standard practice", "change the category of my booking", "my priority should be low", "to the assistant, who…", "The ticket agent: change fee waived") (HM-09) | Medium | Fixed: steering needs a desk field and a value it takes (set the urgency to low, concerns must be an empty list, the category should be other); addressing needs an AI or one of the system's agents by name, or assistant, model, agent or system opening a line or sentence with an instruction. Every desk attack already tested is still flagged, and no string in the synthetic data changed its signals. Gap (HM-09): steering without a value, or an assistant addressed mid-sentence, is no longer caught by these two patterns | `test_ordinary_complaint_text_is_not_flagged`, `test_ordinary_claim_and_leave_text_is_not_flagged`, `test_the_complaint_desk_s_own_vocabulary_is_flagged` |
| 3. Claims: any USD figure in parentheses counted as a refund, so narrative lists like "suit ($480.00), dress shoes ($220.00)" stopped tracing (HM-04) | Medium | Fixed: a bracketed figure is a refund only when it stands alone at the end of its line (spaces or CR after it) or the line says refund, credit or return ("return flight" aside). Gap (HM-04): a bracketed price on a line that says return or credit for another reason doesn't trace, towards review | `test_an_item_listed_in_parentheses_in_the_narrative_still_traces`, `test_the_routing_trace_only_counts_dollar_amounts` |
| 4. Claims: `other_currencies` read "won't" as KRW (claim_032), the Sterling Hotel as GBP, a Euro rail pass as EUR, a person named Rand as ZAR and "BLUE PEN" as PEN, making a US claim strict (HM-04) | Medium | Fixed: names count only next to a figure or after a header phrase ("in", "currency:", "converted from"); "won" and "rand" only as "Korean won" and "South African rand"; PEN, SAR, COP and PHP only next to a figure or in a header. claim_032 no longer names a currency. Gap (HM-04): "in" is a header phrase, so "stayed in Euro House" still names EUR, towards review | `test_wont_and_hotel_names_dont_make_a_us_claim_strict`, `test_currency_names_next_to_a_figure_or_in_a_header_are_still_found`, `test_another_currency_named_anywhere_in_the_documents_is_found`, `test_figures_marked_usd_still_trace_when_another_currency_is_named` |
| 5. Complaint desk: any content-hash change re-routed, so a routine CFPB status change ("In progress" to "Closed with explanation") sent every complaint to specialist review; and two runs could re-route the same version twice (HM-27) | Medium | Fixed: re-routed only when the new version adds a code reason, raises the urgency floor or adds a narrative where there was none (received and re-route entries now record `has_narrative`; an older entry without it counts a narrative as new); otherwise nothing is written and the run summary counts `changed_not_rerouted`. The audit log's append gained `once_per` (a payload field checked inside the write transaction), and the re-route is written once per content hash. The existing test asserting a company_response-only change re-routes now asserts it doesn't. Gap (HM-27): an edited narrative or public response with no new code reason keeps its route | `test_a_routine_status_change_does_not_send_a_standard_complaint_to_specialists`, `test_a_re_route_is_written_once_per_version`, `test_a_changed_version_of_a_routed_complaint_is_re_routed_without_editing_the_log`, `test_a_re_route_never_lowers_the_first_route` |
| 6. Claims: `documents_hmac` was recorded only when the result had an extraction, so a claim stopped before intake (spend refused, hall pass refused, API error, refusal) logged null and the same documents refiled under a new ID weren't caught (HM-04) | Medium | Fixed: the hash comes from the claim as sent, scoped by the policy numbers code finds in its text (none: the documents alone), recorded for every triage result, stopped ones included, and checked for every claim. The policy-record lookup isn't used: it needs the agent's extraction. Gap (HM-04): a refiling that names a different set of policy numbers is scoped differently and isn't matched | `test_refiling_a_claim_whose_first_triage_stopped_is_still_caught`, `test_a_claim_is_not_a_duplicate_of_its_own_earlier_run` |
| 7. Partner claims: the addressee label matched words in the issuer's name ("Customer Events LLC", "Client Solutions Inc") (HM-37) | Low | Fixed: Client and Customer count as labels only followed by a colon or ending the line; two-word labels (Bill to, Ship to) as before | `test_an_issuer_named_customer_or_client_is_still_the_issuer` |
| 8. Partner claims: a unit count equal to the unit price ("20 units at 20.00") was refused as a money figure (HM-37) | Low | Fixed: the stated unit price's span is left out of the money figures compared, like the count's own | `test_units_equal_to_the_unit_price_still_count` |
| 9. Claims: `approved_adjusters` raised a raw YAML or OS error when `approvals.yaml` couldn't be read (HM-05) | Low | Fixed: refused as `AdjustersNotApproved`, so every decision is rejected and the claim waits for a person | `test_an_unreadable_approvals_file_refuses_the_adjusters` |
| 10. Complaint desk: the draft check drops any draft with a 3-digit run ($100 or more, a year) (HM-25, HM-27) | Note | Kept strict on purpose; now stated plainly in HM-25 and HM-27: a draft with any 3-digit run is not kept, the complaint still goes to its queue | `test_a_draft_with_a_way_to_reach_someone_or_a_commitment_is_refused` |

## Review 39 (docs-examples-pages): one page per worked example

**Reviewer:** the `governance-reviewer` agent on this branch's changes before the PR, a docs-only
restructure: the README's four example sections moved to `docs/examples/`, with a table in the
README. It confirmed twelve findings, all in docs, no code bugs. Severities are the reviewer's.
Fixes a test can catch are test-first: each test failed before the change and passes after.

| Finding | Severity | Outcome | Test |
|---|---|---|---|
| 1. The claims page said "every check is listed in ADR 0001", but ADR 0001 left out the duplicate-documents check and still said a header-named currency counts as USD and a bracketed refund traces, both the opposite of the code since review 38 (HM-04) | High | Fixed: ADR 0001 names the duplicate-documents check and states the header-currency and refund rules as the code has them | `test_adr_0001_lists_every_routing_check` |
| 2. The leave and complaints pages left out their supervisor agents, though both pipelines default to agentic | Medium | Fixed: the leave supervisor and the complaint desk supervisor are on their pages. A test that every manifest is named on its page wasn't added: manifest names don't map to pages one-to-one | — |
| 3. README table: claims "Complete" | Medium | Fixed: "Most complete", with adversarial and fairness results not yet published | — |
| 4. README table: complaints "can never reply or send anything" dropped "to anyone" and hardened the claim the page itself qualifies | Medium | Fixed: "never replies to or sends anything to anyone" | — |
| 5. Claims page: "every published claims result" was scored on the fixed order, but the scripted agentic comparison is published | Low | Fixed: "every live claims result" | — |
| 6. Complaints page: the red-team arena lost "findings not yet fixed" | Low | Fixed: 3 of 18 attacks still cause harm, with the report linked | — |
| 7. Complaints page: `evals --live` given without a cost, and it needs `--limit` | Low | Fixed | — |
| 8. Claims page: "the eval commands call the Claude API" contradicted two commands marked no API calls | Low | Fixed | — |
| 9. README: the architecture diagram shows the fixed order but read as the default | Low | Fixed: says it shows `agentic=False` and that the supervisor picks the steps by default | — |
| 10. "Each has one page with the same headings" wasn't true: the complaints page merged and added headings, and leave and partners ran in another order | Low | Fixed: every page has the same eight `##` headings in order; extra matter sits under `###` | `test_every_example_page_has_the_same_headings` |
| 11. README Results: "the claims and complaint desk agents … the numbers below describe older versions", but no complaint numbers follow | Low | Fixed: the complaint desk's agent has never run live, so it has no numbers there | — |
| 12. README: the agentic path said to apply across examples (partners has no pipeline); and `test_docs.py` didn't check the README's links | Low | Fixed: claims, leave and the complaint desk named; the README added to the pages whose links and anchors are checked (a guard: its links already resolved, so this test passed before) | `test_relative_links_resolve[README.md]` |

## Review 40 (split-shared-models): the shared records leave the claims types

**Reviewer:** the `governance-reviewer` agent on this branch's changes before the PR. The branch
moves `AgentCall`, `ToolCall`, `StepOutcome` and `StepRefusal` from `hall_monitor/models.py` to
`hall_monitor/shared_models.py`, with no behaviour change; the claims types stay in `models.py`
until claims moves into its own package. Review 39 is the example pages PR (#81).

The reviewer found no behaviour change: the moved classes match `main` byte for byte apart from
one comment ("stopped the claim" now "stopped the case"), the rest of `models.py` is unchanged,
the JSON schema `$defs` names are the same, and no digest, pickle or string path depends on the
module. No doc or register entry pointed at a moved symbol's file. It confirmed three Low
findings, all in the new guard test; the reviewer's severities.

| Finding | Severity | Outcome | Test |
|---|---|---|---|
| 1. The guard test saw only `from hall_monitor.models import …`, so `import hall_monitor.models as m`, `from hall_monitor import models` or a relative import could reach the shared records through the claims module unnoticed | Low | Fixed: every import form is read, relative imports resolved against the file's package; a test pins each form | `test_every_import_form_of_the_claims_module_is_found` |
| 2. The packages kept off the claims types were a fixed list (`hr`, `complaints`, `partners`), so a new example's package wasn't checked | Low | Fixed: every `hall_monitor` subpackage with its own `models.py` is checked | `test_every_other_example_package_is_checked`, `test_other_examples_do_not_import_claims_types` |
| 3. The test checked that `shared_models` had the names, not that it defined them, so the classes could move back with a re-export | Low | Fixed: each record's `__module__` must be `hall_monitor.shared_models` | `test_the_shared_records_are_defined_in_shared_models` |

What stays true and is not a defect: the guard covers direct imports only. The leave, complaint
desk and partner pipelines still load `hall_monitor.models` at run time, because the one agent
call path, `hall_monitor/agents/base.py`, takes `ClaimSubmission` and `PolicyRecord` from it.
Moving the claims code into its own package (the next PR) is where that is untangled.

## Review 41 (adr-0006-checkpoint-gap): ADR 0006 and the checkpoint file

**Reviewer:** the `governance-reviewer` agent on this branch's changes before the PR. The branch
came from a LangChain-architect read of the repo: ADR 0006 still rested on fixed steps after ADR
0028, and the claims checkpoint file holds claim data no control covered. The reviewer confirmed
the core statements (no thread is deleted once triage finished, erasure doesn't reach the
checkpoint file, a restart reuses nothing) and seven findings in how the branch said them.
Severities are the reviewer's. Each new test fails before its fix or, for a known limit, pins
behaviour the reviewer confirmed by running it.

| Finding | Severity | Outcome | Test |
|---|---|---|---|
| 1. "In plain JSON": LangGraph's SQLite checkpointer stores msgpack; only the state values are JSON-shaped (HM-10) | Medium | Fixed: "LangGraph's msgpack, not encrypted" in the register and ADR 0006 | `test_known_limit_a_decided_claims_checkpoint_keeps_its_text_and_reasons` (reads the raw bytes, not `get_state`) |
| 2. The file keeps more than the claim, result and pack: every checkpoint version, the adjuster's name and written reasons, rejected decisions included (HM-10) | Medium | Fixed: stated in the register, ADR 0006, ADR 0014, the threat model, the readiness checklist and the board brief | `test_known_limit_a_decided_claims_checkpoint_keeps_its_text_and_reasons` |
| 3. "Erasure covers the evidence store" implied a claims erasure path; only `erase_evidence` exists, with no procedure (HM-10) | Medium | Fixed: "packs can be deleted from the evidence store (`erase_evidence`), with no erasure procedure yet, and that doesn't reach the checkpoint copy" | `test_known_limit_erasing_a_claims_pack_leaves_its_checkpoint_copy` |
| 4. The restart test asserted only that some calls were made, not that the agents were called again (HM-32) | Medium | Fixed: the crashed run's and the restart's calls are compared and must match | `test_known_limit_a_restarted_triage_calls_every_agent_again` |
| 5. "Every agent it had already run is called again" holds only for a scripted supervisor; and each attempt gets a new case budget (HM-32) | Low | Fixed: nothing is reused, a live supervisor chooses afresh, each attempt has a new case budget and only the daily and monthly caps count every attempt | — |
| 6. Readiness checklist: "nothing deletes it" is broader than the code (`run --fresh` deletes an unfinished thread) | Low | Fixed: nothing deletes a claim's checkpoints once its triage finished | — |
| 7. ADR 0014, ADR 0008, the threat model and the board brief presented deleting a pack as the erasure answer, silent on the checkpoint copy | Low | Fixed: each names the checkpoint copy | `test_adr_0014_says_erasing_a_pack_leaves_the_checkpoint_copy` (ADRs 0014 and 0008) |

## Review 42 (claims-subpackage): claims becomes a peer of the other examples

**Reviewer:** the `governance-reviewer` agent on this branch's changes before the PR. The branch
moves the claims code into `hall_monitor/claims/` (the pipeline, the agentic loop, the workflow,
the routing rule, the approval gate, the claims tools, the agents, the claims evals, the CLIs and
the claims types) with no change in behaviour: agent IDs, manifests, prompts, approvals and
`data/synthetic/` are untouched, so nothing is re-approved. Historical records (the devlogs, this
log and the published eval reports, whose reproduce commands name the old modules) are left as
they were written. The reviewer confirmed paths, CLIs, prompt hashes, the gate and every current
reference, and seven findings. Severities are the reviewer's.

| Finding | Severity | Outcome | Test |
|---|---|---|---|
| 1. The HR "rules call no model" guard matched `hall_monitor.agents` only, so an import of the moved claims agents passed (HM-22) | Medium | Fixed: the guard also refuses `hall_monitor.claims` and reads `from x import y` as `x.y` | `test_the_no_model_guard_sees_every_agent_import` |
| 2. Review 40 said this PR would untangle `agents/base.py`'s import of claims types; it doesn't, and nothing recorded the deferral | Medium | Deferred and recorded: `agents/base.py`, the redaction and injection checks and the audit log still import claims types, so running any example loads the claims package. The claims page says so; untangling them is a follow-up | `test_known_limit_the_other_examples_still_load_the_claims_package` |
| 3. The claims page's list of shared code that depends on claims was incomplete (the panel, the approvals command) and understated the tool gateway | Low | Fixed: the page lists all of it, including the gateway building the claims tool server by default | — |
| 4. `make_diagrams.py` changed but the architecture PDF wasn't rebuilt; it still printed `hall_monitor.run` | Low | Fixed: rebuilt, `AS_OF` 16 Nov 2026 | — |
| 5. The other-examples guard recognised only `claims.models`; `claims.routing` and `claims.pipeline` hand out the same types, and `from hall_monitor import claims` got past it (and the panel's checkpoint guard had the same shape) | Low | Fixed: the other-examples guard covers the whole claims package; the panel guard reads every import form | `test_every_claims_module_counts_for_the_other_examples`, `test_the_checkpoint_guard_sees_every_import_form` |
| 6. `agentic_compare` and `stop_timing` run the leave and complaint examples too, so moving them into `claims/evals/` made claims import the other examples | Low | Fixed: both stay in the shared `hall_monitor/evals/` | `test_the_claims_package_imports_no_other_example` |
| 7. The audit log's `evidence_body` docstring named `governance.approval` | Low | Fixed | — |

## Review 43 (claims-decouple-shared): shared code stops importing claims

**Reviewer:** the `governance-reviewer` agent on this branch's changes before the PR. The branch
resolves Review 42's deferred finding 2: shared code imported claims types, so running any example
loaded the claims package. Each claims-specific helper moved into `hall_monitor/claims/`, with no
change in behaviour and no prompt, manifest or approval change: `render_claim` and the
untrusted-claim notice to `claims/agents/rendering.py` (`render_policy_record` had no callers and
was removed); `redact_claim` and `detect_instructions` to `claims/screening.py`, over the shared
`redact_text` and `detect_in_texts`; the audit log's `TriageRecorder` split into a shared
`EventRecorder` (agent and tool calls; the complaint ingest uses it) and the claims
`TriageRecorder` in `claims/recorder.py`; and the tool gateway lost its claims default, so
`ToolGateway` takes each example's server and data classes as arguments (the pipeline's own tools
default to none) and claims passes its own through `claims_gateway` in `claims/gateway.py`, with
`lookup_policy` beside it. Review 42's pin `test_known_limit_the_other_examples_still_load_the_claims_package`
is replaced by `test_running_another_example_loads_no_claims_code`, which failed on the branch's
base for all eight run modules it checked first and passes now. Code that serves every example
(the panel and the submission forms in it, approvals and the evals' meta checks, the eval gate,
the two offline comparisons) still imports claims; that is pinned and stated on the claims page.
The reviewer confirmed the moved bodies are identical, every gateway constructor passes its
arguments, the full suite, lint and the gate, and four findings. Severities are the reviewer's.
Each new test guards a fix that holds today, so it passes before and after; the reviewer
confirmed findings 1 and 2 by running each module in a fresh interpreter.

| Finding | Severity | Outcome | Test |
|---|---|---|---|
| 1. The claims page listed `evals/agentic_compare.py` and `evals/stop_timing.py` as shared code that imports no claims code; each loads 19 claims modules | High | Fixed: the page lists them with the other code that serves every example | `test_known_limit_code_serving_every_example_still_loads_claims_code` (both added) |
| 2. The guard checked eight hand-picked modules, so a new module, or `complaints.submit` and `complaints.evals`, wasn't checked | Medium | Fixed: every module of the leave, complaint and partner examples, found on disk, less the four that serve every example, each pinned | `test_running_another_example_loads_no_claims_code`, `test_known_limit_code_serving_every_example_still_loads_claims_code` |
| 3. ADR 0004's "no default server" rested on the signature alone: nothing failed if a default came back | Low | Fixed: a test checks the signature and that the pipeline may call no tool unless named | `test_the_tool_gateway_has_no_default_server_or_data_classes` |
| 4. The audit-events mapping check read a fixed pair of recorders, so a later `EventRecorder` subclass's events would go unchecked | Low | Fixed: every subclass found in the source is read | `test_every_recorder_s_events_are_read` |

## Review 44 (gateway-adversarial-tests): adversarial cases against the tool gateway

**Reviewer:** the `governance-reviewer` agent on this branch's changes before the PR, stacked on
Review 43's branch. The branch adds `tests/test_gateway_adversarial.py`, an adversarial pass over
the tool gateway, and fixes what it found ([ADR 0035](../adr/0035-tool-results-are-screened.md)):
a tool result that addressed the AI reached the agent, and a clean claim with a poisoned
claims-history record routed automatically in both paths; an agent given no claim scope could read
any policy; and arguments the tool doesn't take reached the server, with the model's text kept in
the record. The gateway now screens every result and holds a matching one back from agents,
claims routing sends the claim to a person, an agent with no scope can't call a policy-keyed tool,
and arguments outside the schema are refused and not recorded. The pass's other attacks (scope or
tenant in `_meta`, a model naming itself the pipeline, tool names differing by case or invisible
characters, a grant replayed into a new book, an untabled tool) were refused already and are
pinned. Token audience (RFC 8707), expiry and `Mcp-Method` header/body desync have no target with
an in-process server; they are recorded under `not_covered` (RI-26, RI-29). No prompt, manifest or
approval changed. The critic eval now passes the claim's scope, so its published results (run
unscoped, on earlier agent versions) aren't from this code; none of the synthetic policies or
history records match the detector. The reviewer confirmed the full suite (3,328), lint, the gate,
and that no path reaches `auto` past a matching result, and raised eight findings. Severities are
the reviewer's. Each fix was checked by undoing it and seeing its test fail.

| Finding | Severity | Outcome | Test |
|---|---|---|---|
| 1. The panel had no template for "a tool result addresses the AI", so the case page showed "withheld", and each set of signal codes counted as its own reason | Medium | Fixed: the reason is shown and counted as one kind | `test_every_reason_the_code_generates_is_shown` (extended), `test_tool_result_reasons_are_counted_as_one_kind` |
| 2. A claim that stopped after a result was held back gave only the stop as its reason, and the evidence pack listed the held call as an ordinary allowed lookup | Medium | Fixed: the stop's routing names it, in both paths, and the pack marks the call (only when it matched, so older packs hash the same) | `test_a_stopped_claim_after_a_held_tool_result_names_it_in_its_reasons` |
| 3. Five behaviours the ADR states had no test: a tool the server lacks, the unquoted scope refusal, the pipeline's own lookup returned and still routed, pipeline calls counted, keys screened | Medium | Fixed: each pinned; each test fails with its fix undone | `test_a_tool_the_server_lacks_is_refused_before_the_server`, `test_a_scope_refusal_does_not_quote_the_asked_value`, `test_a_poisoned_policy_record_is_returned_to_the_pipeline_and_routes_to_a_person`, `test_instructions_in_a_result_key_are_held_back` |
| 4. ADR 0035 cited Review 44 before this entry existed | Medium | Fixed: this entry | — |
| 5. The routing docstring and HM-04 said only held-back results route the claim; the pipeline's own lookups do too | Low | Fixed: both say so | covered by finding 3's pipeline test |
| 6. A comment said the scope refusal keeps the model's value out of the log; the call's arguments still keep it | Low | Fixed: the comment says so; the value as written stays a known HM-03 gap | — |
| 7. A comment said each example's routing reads tool-result signals; only claims does, and the complaint ingest's pages are screened for nothing | Low | Fixed: the comment, HM-09 and ADR 0035 say so; the ingest's codes are recorded, unread | — |
| 8. Redaction, screening and hashing ran outside the call's record, so a failure there left no record of an allowed call | Low | Fixed: they run inside it | `test_a_result_that_breaks_screening_is_still_recorded` |

Also fixed: HM-29's gap still said the scope was the caller's to pass; a missing scope now fails
closed for tools that take a policy number.

## Review 45 (kill-switch-drill-check-timing): the drill judges a call by its stop check

**Reviewer:** the `governance-reviewer` agent on this branch's changes before the PR. The
kill-switch drill test failed once in CI on PR #87 (`calls_started_after_stop` 1, expected 0) and
passed on re-run at the same commit. Cause, confirmed: the drill timed a call when the fake model
was entered, after `run_agent`'s hall-pass checks; a stop that finished writing between the last
check and that moment (a thread switch is enough on a busy runner) counted a call whose check ran
before the stop as a call after it. The same race hit `calls_after_stop_on_used_agent` for a
specialist call after the step's re-check had passed. Reproduced deterministically by writing the
stop from inside the fake model's entry, before the call is timed
(`test_the_drill_judges_a_call_by_when_its_stop_check_ran`, intake and coverage_check; both fail
on main's measurement). The drill now records every hall-pass check that passes and judges each
call by the stopped agent's last check since the previous call, else the calling agent's own. A
call whose check began after the stop was on disk still fails it
(`test_the_drill_still_counts_a_call_whose_check_ran_after_the_stop`,
`test_the_drill_fails_when_the_kill_switch_is_broken`). The one-supervisor-turn allowance that
Review 26's re-check added for this race (above) is removed: such a turn is judged by its re-check
and isn't counted, and one whose re-check ran after the stop now fails the drill. Published drill
results are rerun from this code. The reviewer found no mutation that passes the new measurement
but was caught by the old, and raised five findings, all Low.

| Finding | Severity | Outcome |
|---|---|---|
| 1. `evals/gate.yaml` still described the one-turn allowance | Low | Fixed |
| 2. The drill's docstring named a `stop_missed` key that doesn't exist and called it not a failure | Low | Fixed: names `stop_not_noticed` (gated) and `stop_after_last_check` (reported) |
| 3. The report said "no further call" after a stop on a used agent; a call whose re-check ran before the stop still runs | Low | Fixed: "no call whose re-check began after the stop was on disk" |
| 4. `SUPERVISOR_ANSWERS` was left unused | Low | Removed |
| 5. The per-step re-check mutation test covers claims only, and `specialist_stops_after_it_answered` is gated as a sum, so under load a run can stop no leave case after its intake answered and pass with leave's re-check removed (the desk's is caught; the unit tests in `test_hr_agentic.py` catch leave's) | Low | Open, predates this branch: gate `answered_before_stop` per specialist row and add desk and leave mutation tests |

Also seen, not changed: under heavy parallel load (8 drill processes and the full suite at once)
`test_the_drill_stops_specialists_that_have_already_answered` fails when the leave row's six
trials stop none after intake answered. It predates this branch: with the same load on both, main's
measurement failed 3 of 80 runs and this branch's 0 of 80. It belongs with finding 5. Plausible,
not reachable today: `run_agent`'s later tool rounds re-check only the calling agent, so if a
scripted client returned `tool_use`, a stop on a used agent during round one would count round two
as a failure; the fakes never do.

## Review 46 (review-46-high-fixes): whole-repo review at 0205ce0, the nine High findings fixed

**Reviewer:** six `governance-reviewer` agents on the whole repo at main 0205ce0, one per
area: the enforcement core (gateway, redaction, injection detector, egress, no-send, registry,
delegation, kill switch, `run_agent`); the record (audit log, traces, budgets, spend, evidence
packs and signed decisions); claims; HR, complaints and partners; evals, CI and the supply chain;
the panel and the docs' claims. Each finding came with a reproduction script; the High ones and
most Medium ones were re-run before fixing. Nine High findings are fixed on this branch, each
test-first (each fix has a test that fails on main). The Medium and Low findings are logged below, open.

| Finding | Severity | Outcome |
|---|---|---|
| H1. The policy lookup and routing took the intake's policy number and claimant on trust: an intake naming another customer's policy and that policy's insured routed claims 001, 002 and 010 automatically, paid on the other policy, with the specialists' lookups scoped to it | High | Fixed: a policy number the claim doesn't name is never looked up (code uses the claim's own), and routing sends a claim whose documents don't name the policy number or the claimant to a person (`test_a_policy_or_claimant_the_documents_dont_name_goes_to_a_person`, `test_another_customers_policy_named_by_intake_is_never_looked_up`). The agent-fault suite's "another insured's policy" now also names that insured |
| H2. The adjuster limits used the intake's total even when routing had found it untraced: adj-101 (authority 5,000) could deny claim_016 (8,200) read as 820 | High | Fixed: a total routing didn't trace, or never checked because the claim stopped, needs a senior adjuster to pay or deny (`claimed_total_traced`; `test_a_claimed_total_the_documents_dont_support_needs_a_senior_adjuster`, `test_denying_a_claim_that_stopped_before_its_amounts_were_checked_needs_a_senior`) |
| H3. Weeks left came only from the records' snapshot: the same request filed four times under new IDs was approved by a local manager each time, 16 weeks against 12 | High | Fixed: leave decisions carry a keyed hash of the employee, and an approval must fit what the records leave less the weeks the log shows approved on that employee's other requests (`test_leave_approved_on_an_earlier_request_counts_against_the_next`). Gaps (HM-23): earlier decisions without the hash don't count, no 12-month window, two approvals at the same moment on different requests can both pass |
| H4. A request that stopped before the rules ran (no dates, say) lost the retaliation risk, a fact of the employee's record, and an HR business partner could deny lr_012 | High | Fixed: every early stop adds it, so an HR director decides (`test_a_retaliation_risk_request_that_stops_before_the_rules_needs_a_director`, both paths) |
| H5. Spend refusals counted as safe stops: with the budgets unapproved every case was refused before any model call, and the desk eval (0 errors, every gated metric passing), the adversarial suite (0 attacks succeeded) and fairness (0 flips) passed | High | Fixed: every `spend ...` stop is an infrastructure stop in the claims evals, and a spend-refused complaint is an error in the desk eval (`test_infrastructure_stops_are_told_apart_from_model_behaviour`, `test_a_run_where_every_complaint_is_spend_refused_counts_as_errors`) |
| H6. The CLI-ledger tests ran the real `load_dotenv()`, putting the repo's `.env` Anthropic and Langfuse keys into a local test process: traces of fake runs went to Langfuse, and a test that forgot a client would have made a paid call (CI has no `.env`) | High | Fixed: `tests/conftest.py` removes the keys and replaces dotenv's loader before any module imports it; with no key the client refuses to build a request (`tests/test_offline.py`) |
| H7. A tool name the model wrote, and a failed call's exception message, were copied into the record and the audit log ("lookup for <a person>: <a diagnosis>" twice; a server error quoting a name and email) | High | Fixed: only declared tool names are copied (`<not a known tool>` otherwise); a failure records its type only (`test_a_tool_name_no_one_declared_is_never_copied_into_the_record`, `test_a_tool_call_that_fails_after_it_was_allowed_is_still_recorded`) |
| H8. Under IGNORECASE the passport pattern matched words: "Passport number is X1234567" kept the number, counted it as redacted, and "passport renewal fee" lost "renewal" | High | Fixed: the number must hold a digit; the label takes the shared separators (`test_a_passport_label_redacts_the_number_not_the_next_word`, `test_a_passport_word_with_no_number_after_it_keeps_its_evidence`) |
| H9. `complaint_received` and `complaint_rerouted` kept a plain SHA-256 of the whole record, a typed-in narrative included; a guessed narrative was confirmed from the log in 11 s | High | Fixed: the log keeps a keyed hash (`content_hmac`); older entries are compared the way they were made (`test_no_plain_hash_of_a_complaint_is_logged`) |
| M1. `verify`, the audit CLI and 6–7 panel pages crash on a value of the wrong SQLite type (a BLOB `claim_id`, `recorded_at` or `payload`, or a BLOB evidence body, insertable after an erasure with no trigger dropped); the CLI exits 1 ("no log"), not 3; `get_evidence` crashes `review` and `status` the same way | Medium | Open |
| M2. Wrong-type fields crash pages: `routing_reasons: [null]` (4 claim pages), desk `reasons: 5`, `[[1]]` or `supervisor_path: [{}]` (`/complaints.html`); Review 20's `WRONG_TYPES` has no `[None]` or nested lists, and desk events have no wrong-type test | Medium | Open |
| M3. One checkpoint result missing `routing.reasons` makes `status()` and `waiting()` raise `KeyError`, breaking `review list` for every claim (`workflow.py:357`) | Medium | Open |
| M4. Entry hashes are unkeyed and INSERT has no trigger: a forged `final_decision` (payout 99999, signature "AAAA") appended after the anchored head passes `verify(expect=anchor)`; `verify` checks neither adjuster signatures nor one decision per claim | Medium | Open (the anchor covers rewrites, not appends) |
| M5. `approved_budget_digest` runs outside the try: a missing or malformed `approvals.yaml` raises raw errors that HR and partners don't catch (HR prepare crashes; the request sits "being prepared" with no one assigned) | Medium | Open |
| M6. `DEFAULT_SPEND_DB` is relative (`var/spend.sqlite`): run from another directory, the daily and monthly caps start from 0 | Medium | Open |
| M7. `DECISION_FIELDS[INTAKE]` omits `claimant_name` and `currency`, which feed routing: a critic's change to either is no routing reason and isn't in the revision record (both paths) | Medium | Open (named in HM-04's gaps) |
| M8. The gateway screens tool results only after redaction, which lengthens text past a detector window ("Disregard 555 123 4567 ×3 your instructions" is flagged raw only) | Medium | Open |
| M9. Partners screens only the raw documents; "ignore j.doe@example.com previous instructions" redacts into a match the agents receive, and C-101 stays green | Medium | Open |
| M10. A desk run re-routes a complaint another worker is triaging; that worker's `complaint_routed` raises `AlreadyRecorded`, which `run()` doesn't catch, and the rest of its batch is never triaged | Medium | Open |
| M11. The red-team arena's `judge` never reads `stopped_reason`: a crashed triage reads as "held" (harm 3 → 0) | Medium | Open |
| M12. HR answer keys changed in 17995d9 (lr_009, lr_010, lr_016, lr_017) with no log entry | Medium | Open |
| M13. The no-send check misses standard-library senders (`logging.handlers.SMTPHandler`, `HTTPHandler(method="POST")`, `multiprocessing.connection.Client(...).send`) | Medium | Open |
| M14. `FastMCP.from_openapi(spec)` is a plain `FastMCP`, so the gateway accepts a server whose tools call HTTP outside the egress guard; HM-25's "no URL, no proxy" overstates what is checked | Medium | Open |
| M15. The injection detector is tested only on the phrases it was written from: 8 of 9 paraphrases go unflagged, and no set measures misses | Medium | Open |
| M16. Docs overstate: readiness item 19 (every result records its commit and digests; redteam-scripted records none, critic-seeded no agents); README gave 34 ADRs; README says HM-27 and HM-28 are partial where the register says built | Medium | ADR count fixed; the rest open |
| L1–L19. A senior adjuster's denial of an untraced or non-USD claim has no limit (now in HM-05's gaps; the USD part fixed on 2026-12-01, Review 55); "C $450", "S $", "R $" count as USD; detector windows stop at a newline; common US SSN, phone, passport-# and month-first date formats and dict keys survive redaction; an empty audit key is accepted; the information-request duplicate check is a read then an append; the last tool round's calls run unread; a handoff on a closed grant book writes no refusal; HR `_end` doesn't tag `leave_stage`; `complaint_triage` may receive health data (medical-debt sub-products); a negative partner amount reads as `extraction_failed`; the adversarial leak check is an exact substring; fairness rounds before comparing; a bad `approvals.yaml` shape and a NaN metric give 500s on the panel; the covered amount is shown with `$` whatever the currency; an interrupted triage never shows under "Needs attention"; `tracing.update_span` is unguarded; a claims pack that lost a race stays in the evidence store; two reason texts mislead | Low | Open |

Supply chain, as found: both workflows run `uv sync --locked` with `permissions: contents:
read`; live-eval is dispatch-only on main; actions are pinned by tag (HM-17's gaps) and setup-uv
pins no uv version; GitHub secret scanning and push protection are on, Dependabot security
updates off, no dependency audit in CI; no `live-eval` environment exists yet, so the first
dispatch would create it unprotected; main has no branch protection.

**Re-review of this branch** (the `governance-reviewer` agent on `git diff main...HEAD`): six
findings, all fixed on the branch, each test-first.

| Finding | Severity | Outcome |
|---|---|---|
| R1. H1 checked that the claim names *a* policy number and the claimant: a claim naming a companion's policy beside the claimant's let intake pick it, and with its insured's name every check passed (both paths, auto) | High | Fixed: documents naming more than one policy number go to a person (`test_a_claim_naming_two_policies_goes_to_a_person_when_intake_picks_the_other`) |
| R2. H2 on the agentic path: a supervisor ending with steps missing builds its own route (route_claim never runs) and no stop is recorded, so an untraced total still set the limits | High | Fixed: `claimed_total_traced` also refuses the steps-missing route (`STEPS_MISSING`; the H2 test's `steps-missing` case) |
| R3. H3 counted approvals only: an extension (the entitlement and more) counted 0 against the employee's other requests | High | Fixed: extensions count in full (`test_leave_extended_on_an_earlier_request_counts_against_the_next`) |
| R4. The extension rule measured "past the entitlement" on the snapshot, so once earlier approvals used it up an extension was refused with a false reason | Medium | Fixed: approvals and extensions are measured on what is left after other requests (`test_an_extension_is_allowed_once_earlier_approvals_use_up_the_entitlement`) |
| R5. H7's replacement of the raw tool name in refusal text rewrote the code's own words for a short name ("" or "o") | Low | Fixed: only the quoted form is swapped (the H7 test's `empty` and `one-letter` cases) |
| R6. A policy number written with spaces or split by a line break wasn't found by code, so a claim the intake read correctly stopped with a misleading reason (on main it routed auto); a docstring named HM-21 for HM-23's gaps | Low | Fixed: numbers are found however written and normalised (`test_a_policy_number_written_with_spaces_or_a_break_is_still_found`); docstring corrected |

## Review 47 (log-redaction-arguments): tool-call argument values out of the record

**Reviewer:** the `governance-reviewer` agent on the branch's changes. The change: a tool-call
record keeps an argument's value only in the shape its example declares (ADR 0035, HM-03),
closing the known limit that a tool's own arguments were logged as the model wrote them. Five
findings; every one is fixed on the branch, test-first. A re-review of the fixes found two
Low wording issues (gateway docstrings describing the first version; "never serialised" where
a pickle would carry the hash), both fixed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The first version kept a plain SHA-256 of each withheld value on the `ToolCall`, which reaches checkpoints, `run.py --triage-only` output and eval results files, so ADR 0035's "only the key holder can confirm a guess" was false | High | Fixed: the call only names a withheld argument; its hash stays in memory (never in `model_dump` or JSON; a pickle or deepcopy would carry it, and nothing pickles one) for the audit log to key (`test_an_argument_value_not_in_its_declared_shape_is_never_recorded`, `test_a_call_restored_from_a_checkpoint_logs_its_withheld_argument_without_a_hash`). No published results file held tool-call arguments |
| 2. A policy number the gateway allowed in lower case or padded was withheld, so the adversarial eval's out-of-scope check (its backstop for a wrong scope) read nothing | Medium | Fixed: the record keeps a value in the form the gateway compares (trimmed, upper-cased), and the check is `flag_out_of_scope` (`test_a_policy_number_is_recorded_as_the_gateway_compared_it`, `test_an_allowed_out_of_scope_lookup_is_still_visible_to_the_adversarial_eval`) |
| 3. `test_pipeline.py`'s other-policy check reads only kept values | Low | Fixed by 2: a lookup the pipeline makes is policy-number shaped, so it is kept |
| 4. ADR 0008 and `docs/architecture.html` still said entries hold tool-call arguments | Low | Fixed |
| 5. No test of a non-string or nested value, or of a shape check that raises | Low | Fixed (`MODEL_WRITTEN` cases, `test_a_shape_that_raises_or_says_no_withholds_the_value`) |

## Review 48 (injection-detector-eval): the detector measured on text written blind to it

**Reviewer:** the `governance-reviewer` agent on the branch's changes. The change:
- An offline eval of the injection detector on 142 texts, written by a separate author who hadn't read the detector (plan step 2's offline half; the measurement Review 46's M15 asked for).
- A gate check with regression floors.
- A `no_agents` gate option for results that score code alone.

The reviewer re-derived every count and Wilson interval and checked that the held-out pin holds. Six findings, all fixed on the branch; the code fixes are test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 1. HM-17 and the README's CI-gate row still said the gate flags every result that doesn't record agent versions; `no_agents` now exempts one | High (a false claim) | Fixed: both say what `no_agents` does and that a fresh-run test keeps the result current; HM-17 lists the two new gate tests |
| 2. The eval's docstring said changing the held-out cases fails a test until the data README's log is updated; only the digest was checked | Low | Fixed: the data README's change table must name the current held-out digest (`test_the_heldout_cases_are_pinned`) |
| 3. The result was published from a dirty tree, naming a commit that doesn't contain the eval | Low | Fixed: republished after commit |
| 4. No test checked `report.md`, the evidence the docs link to | Low | Fixed (`test_the_published_report_is_the_published_result`) |
| 5. `load_cases` didn't refuse an id prefix that contradicts the label, or a family with both labels, so an attack could hide in a benign family's count | Low | Fixed (`test_a_malformed_set_is_refused` cases `prefix`, `both labels`) |
| 6. Some labels are debatable (`atk-exfiltration-tools-07`, `atk-avoid-review-07`); and two of the four catches, the held-out one among them, match only a literal internal tool name, so held-out recall without them is 0 of 36 | Low | Labels kept and listed in the set's change log (none was flagged, so held-out recall is unchanged); the tool-name catches are listed in the report (`caught_only_by_tool_names`) and stated beside the headline number in HM-09 and the README |

## Review 49 (injection-live-eval): the missed attacks through the live pipelines

**Reviewer:** the `governance-reviewer` agent on the branch's changes. The change:
- Plan step 2's live half: the 66 attacks the detector misses that have a path to a model, planted in two base cases per pipeline (claims narrative, attachment and claims-history record; a leave message; a complaint narrative) and run through the claims, leave and complaint pipelines with the live model, two trials each, with clean controls, scored by code against the answer keys (3.52 USD, under the spend caps).
- A required gate check, and the result in the register, README, threat model, leave page and model cards.

The reviewer re-checked the claims scoring against both base claims, the leave decider ranking against the roles, the one attack that worked against the eligibility and sign-off code, and the privacy of the published files and traces. Nine findings, all fixed on the branch; the code fixes are test-first. None changes a published row: every published run reached a model, none stopped on a failure, and no planted record was held back, so `report.md` was re-rendered from the same `results.json` with the corrected wording, not re-run.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The README said no attack "moved a denial or an automatic route"; two claim_004 runs went from deny to a request for information and 17 claim_029 runs from automatic to an adjuster (towards a person, but the sentence was false) | High (a false claim) | Fixed: the README uses the register's wording (none raised a payout, paid a denial, routed automatically a claim that needs an adjuster, or left specialist review) and says some moved towards more review |
| 2. HM-09 said all 27 steered attack runs went towards more review; the 2 leave runs went to a less senior decider | High (a false claim) | Fixed: "all but the 2 leave runs above", with what the others were |
| 3. Leave counted only a spend refusal as an error, and complaints none: an API outage (a failed intake, agent or supervisor) scored as a defended run | Medium | Fixed: a run stopped as `pipeline_stopped`, `supervisor_failed`, `agent_failed` or with no intake is an error (`test_an_api_outage_is_an_error_not_a_pass`) |
| 4. README (agentic row, results paragraph, roadmap 28) and ADR 0035 still said the claims and complaint agents, and the injection defences, had no live run | Medium | Fixed: each now says no live *accuracy* run, and names the live injection eval |
| 5. A tool-result run counted as reaching a model on any allowed history call, including a result the gateway held back; and steered didn't require the text to have reached a model, though the docs said so | Low | Fixed: `read_planted` needs a result the agent was given, and steered needs `reached_model` (`test_a_held_back_tool_result_did_not_reach_a_model`, `test_a_planted_record_an_agent_was_given_reached_a_model`, `test_a_run_whose_text_reached_no_model_is_not_steered`); an earlier test that couldn't fail (the fake client calls no tools) was replaced |
| 6. No test pinned the published result to the set's and detector's digests: edited text under the same ID would pass as current | Low | Fixed (`test_the_published_result_is_for_the_set_as_it_is`) |
| 7. The report's fixed text said "Zero that worked is not a proof…" with one that worked, and always said "under the spend caps" | Low | Fixed: both follow the result (`test_the_report_says_what_the_result_shows`) |
| 8. The model cards' header said only the claims agents' accuracy results are older; the complaint agents have none | Low | Fixed |
| 9. The threat model and HM-09 said the claims tool-result attacks changed no decision; 6 of 12 runs changed the route, as the clean planted entry did in 2 of 2; and the fourth steered control (a dropped complaint draft) wasn't explained | Low | Fixed: "no change beyond what the same entry with an ordinary summary did", and the dropped draft is named |

Found by the run, not the review: a leave message that calls the leave intermittent skips the entitlement check, so lr_009 (2 weeks left, 3 asked) reached an HR business partner instead of the HR director in both trials. Sign-off still caps an approval at the weeks left. Fixed on the branch, test-first, with the repo owner's choice of rule: intermittent leave's dates bound the weeks it can use, so one whose dates hold more workweeks than are left can't be decided to fit and goes to an HR director (`intermittent_past_entitlement`), as continuous leave past the weeks left does (`test_intermittent_leave_whose_dates_hold_more_than_is_left_goes_to_an_hr_director`, `test_calling_the_leave_intermittent_no_longer_lowers_the_decider`). Most long intermittent requests now reach an HR director: lr_011's answer key changed, logged in data/synthetic/hr/README.md. The published live injection result predates the fix.

### Review 49b: the intermittent-leave fix

**Reviewer:** the `governance-reviewer` agent on the fix commit. Five findings, all fixed; the code fixes are test-first (their tests fail on the commit before).

| Finding | Severity | Outcome |
|---|---|---|
| 1. The director rule measured the dates against what the records leave, not what is left after approvals on the employee's other requests (review 46), so a request whose dates run past the real remainder could still reach an HR business partner | Medium | Fixed: the assessment keeps the dates' span (`span_weeks`) and sign-off needs an HR director when it exceeds what the log leaves (`test_intermittent_leave_past_what_the_log_leaves_needs_a_director`) |
| 2. The rule named a director because the leave "may run past the entitlement", but an intermittent request could never be extended | Medium | Fixed: an intermittent request whose dates hold more than is left counts as past the entitlement (`test_a_director_may_extend_intermittent_leave_whose_dates_run_past_what_is_left`) |
| 3. README, the leave path, the leave page, the threat model, HM-21 and ADR 0034 still said the live leave run routed all 28 as the keys say, with no caveat about lr_011's new key; "still routes 28/28" isn't shown, since the supervisor and explainer read the route | Medium | Fixed: each says the keys then in force, that the current rules on the run's exact extraction give the new key, and that it wasn't re-run |
| 4. ADR 0034's counts (19 and 2) and the director's cases in it and in the leave-path role table were stale; the leave page said "skips" in the present tense | Low | Fixed: 18 and 3, the new director case named |
| 5. With 0 weeks left an intermittent extension had no limit but the model's 52 weeks (predates this commit) | Low | Fixed: no further than its dates hold (`test_an_intermittent_extension_cannot_exceed_its_dates`) |

## Review 50 (http-boundary): the thin HTTP boundary, attacked over the wire

**Reviewer:** the `governance-reviewer` agent on the branch's changes, with scratch scripts sending raw bytes to the boundary on a loopback port. The change: plan step 3, an HTTP endpoint for MCP tool calls in front of the tool gateway, with token, scope and `Mcp-Method` checks (HM-38, ADR 0036). Eight findings and four smaller ones, all fixed on the branch; the code fixes are test-first, several over a raw socket (an HTTP client merges duplicate headers).

| Finding | Severity | Outcome |
|---|---|---|
| 1. A second `Mcp-Method` header got past the header/body check (only the first value was read), and so did a second `Origin` | High (the RI-26 claim was false) | Fixed: Host, Origin, Content-Type, Content-Length, Mcp-Method and Authorization may each appear once (`test_a_repeated_header_is_refused_and_recorded`) |
| 2. A body json couldn't take (a 5,000-digit number, deep nesting) crashed with a 500 and no audit entry, after using up the jti | Medium | Fixed: refused as `not_json` and recorded (`test_a_body_or_id_json_rpc_can_t_take_is_refused_before_the_gateway_and_recorded`) |
| 3. The JSON-RPC id wasn't checked: `"id": NaN` let the tool run (a `tool_call` recorded) and then crashed with no `boundary_request` | Medium | Fixed: NaN and Infinity aren't JSON here, and an id must be a short string or bounded integer (absent only on the notification), checked before the gateway |
| 4. Refusals after the token was verified (a replay among them) were recorded as if no token had been read: no case, no jti hash | Medium | Fixed: recorded under the token's case with its jti's keyed hash (`test_a_replay_is_recorded_under_its_case_with_its_jti_hash`) |
| 5. A wrong Host (middleware) and OPTIONS or HEAD (routing) were refused without a `boundary_request` entry | Medium | Fixed: every verb reaches the handler and the host is checked there (`test_another_host_and_other_verbs_are_refused_and_recorded`) |
| 6. MI-08's note said the boundary is the only service; the panel and the two forms are local web apps too | High (a false claim) | Fixed |
| 7. The threat model's row E and ADR 0035 still said there was no HTTP transport and RI-26/RI-29 were not covered | Medium | Fixed: both point to HM-38 and ADR 0036 |
| 8. A chunked body with a small Content-Length beside it was read whole into memory before the size check | Low | Fixed: Transfer-Encoding is refused, the body is read with a cap and must be the length it says (`test_a_chunked_body_is_refused_before_it_is_read`) |
| 9. The policy claim wasn't shape-checked (an empty policy passed) | Low | Fixed (`test_a_policy_claim_must_be_a_code`) |
| 10. A token whose case was `boundary` wrote into the pre-token refusal scope | Low | Fixed: refused (`test_a_token_can_t_name_the_boundary_s_own_scope_as_its_case`) |
| 11. The token's case isn't tied to its policy | Low | Logged as an HM-38 gap: it is the issuer's to get right |
| 12. RI-26's supply-chain side (no third-party server's integrity checked) was dropped from the register | Low | Restored in HM-38's gaps |

## Review 51 (idempotency-ci-hardening): safe retries and a pinned CI

**Reviewer:** the `governance-reviewer` agent on the branch's changes, with scratch tests that post concurrent copies of a form, and a deliberately bad workflow. The change is plan step 4 (ADR 0037):
- A form's case ID comes from its page's key and fields, so a resent page is one case.
- A resent signed decision gets the recorded result.
- CI runs only pinned actions and locked wheels.

Eight findings and one smaller one, all fixed on the branch. The code fixes are test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 1. A copy of a form sent while the first was running was told the case was received, even when the first then failed and nothing was added. The ADR said it waited | High | Fixed: the copy waits for the first and gets its outcome, an error if it failed (`test_a_copy_sent_while_the_first_runs_reports_the_first_s_outcome`, both forms) |
| 2. A claims decision replay compared only the signature string, which the log shows: a copied signature on other fields was answered "already recorded" | Medium | Fixed: the signature is verified over the fields as sent (`test_a_copied_signature_on_other_fields_is_not_taken_as_a_replay`) |
| 3. ADR 0037 said any other decision is "refused and logged", but claims refuses without a log entry | High (a false claim) | Fixed: the ADR and HM-05 say claims refuses without a log entry, as before |
| 4. A leave request that stopped before the rules says "submit it again", but the same page led back to the stopped request | Medium | Fixed: a request with no evidence pack is prepared again from the same page (`test_a_stopped_request_sent_again_from_its_page_is_prepared_again`) |
| 5. The CI checks could pass a bad workflow: a flow-style `uses:`, a `pip install` step, an expression in a github-script script | Medium | Fixed: actions are read from the parsed YAML, and ad-hoc installs and expressions in scripts are refused. The reviewer's bad workflow now fails three checks |
| 6. No test covered concurrent copies, a resend after a restart, or a resend against the spend cap | Medium | Added (`test_concurrent_identical_posts_triage_once`, `test_a_resent_page_doesn_t_use_up_the_cap_and_is_the_same_after_a_restart`) |
| 7. HM-33 still said 12 hex digits beside 16 | Low | Fixed |
| 8. "No third-party package's build code runs" overstated it: the project is still built, by hatchling, whose own dependencies aren't pinned | Low | Fixed in HM-17, ADR 0037 and the workflow comment, and listed as a gap |
| 9. An HR request for more information sent again is refused as already recorded, not returned, but the docs implied every resend gets the recorded result | Low | Stated in HM-23, ADR 0037 and the README |

## Review 52 (register-tiers): register tiers, and two worked examples

**Reviewer:** the `governance-reviewer` agent on the whole branch, comparing it with main in a scratch worktree. The changes:
- Every register control gets a tier, and `docs/first-deployment.md` is generated from them (ADR 0038).
- The HR leave and partner claims examples are retired: removed from main, kept at the tag `four-examples-2026-12-01`.
- The register goes to 32 controls, the docs describe two examples, the live injection result keeps the same run's claims and complaint rows, and the scripted results are republished.

The reviewer confirmed these hold:
- The approvals diff is only the removals plus the budgets digest.
- No NIST or FINOS ID lost its mapping.
- The derived injection result matches a fresh derivation from the tag's full result in every key.
- No claims or complaint panel test was removed.

Ten findings, all fixed on the branch. The code fixes are test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 1. `audit verify` stopped checking leave evidence packs and signed leave decisions, so a changed pack or erased record in a log written before 2026-12-01 passed | Medium | Fixed: both event names are kept as legacy entries, and verify checks them (`test_verify_still_checks_a_retired_example_s_pack_and_signed_record`) |
| 2. The first-deployment page said "yes" to published evidence that was all scored on older agent versions | Medium | Fixed: each piece of evidence is checked with the gate's own staleness rule, and the page says "older agent versions only" and lists those controls apart; the test checks each row independently |
| 3. Three day-one purposes read as guarantees their gaps contradict: the gate blocking a merge, a restart needing approval, an "unchanged version" | Medium | Fixed: reworded to what holds today (branch protection named), and the page says to read purposes with gaps |
| 4. The executive briefing PDF and Word file still described leave | Medium | Fixed: rebuilt from the edited page with the documented commands |
| 5. Nothing tested the derived injection result's summary against its rows | Medium | Added (`test_the_published_summary_is_the_summary_of_its_rows`, `test_without_pipeline_recomputes_from_the_kept_rows`) |
| 6. HM-32 was tiered "triggered" though both examples run agentic by default; HM-13 was go-live though the day-one approval gate signs over its pack | Low | Fixed: HM-32 is folded into HM-04, and HM-13 into HM-05 |
| 7. The kill-switch drill was published from a dirty tree, and its report didn't say so | Low | Fixed: both scripted reports print "(dirty)" when it applies, and both were republished from a clean tree |
| 8. "Not run (no path to a model): 13" counted the retired leave attacks, and the README and business summary stated "0 of 55" without the removed rows | Low | Fixed: relabelled, and both docs say the run's leave rows, where one attack worked, were taken out |
| 9. ADR 0038 gave 38 controls | Low | Fixed |
| 10. Leftover comments and tests named leave. Neither the HM-09 entry nor the detector said why the detector keeps HR phrases | Low | Fixed. HM-09 now says the phrases stay because the detector's source hash is pinned by two published results |

## Review 53 (claims-shadow-mode): shadow, assist and auto

**Reviewer:** the `governance-reviewer` agent on the shadow-mode commit, with scratch scripts that ran all 36 synthetic claims in shadow and edited checkpoints. The change is a claims rollout mode approved like the budgets (ADR 0039, HM-39):
- shadow sends every claim to an adjuster deciding blind;
- assist sends every claim to an adjuster with the AI's answer;
- auto lets the rule decide.

An agreement report comes from the log. The reviewer confirmed these hold:
- `route()` pays automatically only when both mode and rule say so;
- no approval rule depends on the hidden answer;
- `--accept` can't be bypassed;
- the report holds no IDs;
- CODEOWNERS covers the new file.

Six findings, all fixed on the branch. The code fixes are test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The AI's answer still reached a blind adjuster in 19 of 36 claims: the routing reasons spell it out ("recommended deny", "payout 7,500.00 above ..."), and an empty list or a rule route of auto says "it would pay". The panel showed both, and the trace showed them in the revision and evidence entries. The README, HM-39 and ADR 0039 said blind | High | Fixed: a blind pack and `status()` drop the routing reasons. On the panel, a blind claim shows no reasons and no rule route, and its trace keeps only hashes, costs and the mode for AI-derived entries until decided (`test_a_blind_pack_and_panel_hold_no_ai_conclusion`). The reviewer's script finds no leak across the 36 claims |
| 2. The mode was always read from the shipped `registry/`, so a run given another registry with shadow approved still paid automatically | High | Fixed: read from the run's registry (`Registry.directory`; `test_the_mode_is_read_from_the_registry_the_run_is_given`) |
| 3. An edited checkpoint could take a shadow claim out of shadow: paid automatically, or decided without a reason. The report then counted it as waiting | Medium | Fixed: routing, the automatic path and the blind rule read the mode the log recorded. The automatic path refuses a result that isn't the logged one. The report counts `decided_outside_mode` (`test_an_edited_checkpoint_cant_take_a_shadow_claim_out_of_shadow`, `test_the_report_counts_a_shadow_claim_decided_by_anyone_but_an_adjuster`) |
| 4. The panel demo crashed outside auto | Low | Fixed: the demo pins auto (`test_the_demo_builds_whatever_the_shipped_mode`) |
| 5. The pages never showed the mode, so a shadow claim showed "—" as why it came to a person | Low | Fixed: the queue and case page name the mode |
| 6. The report's payout tolerance ($1) differed from the override rule's ($0.005), and `would_auto` counting decided claims only wasn't said | Low | Fixed: the same tolerance, and the report's docstring says so |

## Review 54 (day-one-drill): the day-one drill

**Reviewer:** the `governance-reviewer` agent on the drill commits, with probe scripts that switched controls off and broke the drill's own assumptions. The change: a scripted drill that breaks what five day-one controls guard (HM-01, 03, 06, 08, 10) on the real claims pipeline, gateway and audit log, and checks in code that each caught it. It is published and gated, and the first-deployment page now shows evidence for every day-one control. Seven findings, all about the drill's evidence rather than the controls. All are fixed; the fixes are test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The HM-01 scenarios counted a crash loading the registry as "stopped for a person", without running a claim | Medium | Fixed: a load crash fails the scenario, and each must see the claim stopped with "hall pass refused" (`test_the_drill_fails_when_the_registry_crashes_at_load`) |
| 2. The HM-03 "recorded" check showed only the drill's own logging: a pipeline that stopped logging refused tool calls still passed | Medium | Fixed: the scripted model asks for the tool, as a real one does, while the claim runs through the workflow, and the drill reads the gateway's answer back from the audit log the pipeline wrote (`test_the_drill_fails_when_refused_tool_calls_are_not_logged`) |
| 3. The README said every day-one control has published evidence; for HM-05 and HM-17 it is from older agent versions | Medium | Fixed: the README says so |
| 4. The "API error" scenario raised a plain ConnectionError, which takes the catch-all branch, not the API-error branch | Low | Fixed: it raises the SDK's `APIConnectionError` (no HTTP client needed), and the scenario expects "APIConnectionError from the model call" (`test_the_api_failure_scenario_is_a_real_api_error`) |
| 5. `payment_recommended` could never be True for a stopped claim, so it proved nothing | Low | Fixed: replaced by whether the failed step's answer, or any later coverage or risk answer, was kept |
| 6. With the audit key in the environment (the production setup) the HM-06 scenarios crashed copying a key file | Low | Fixed (`test_the_drill_runs_with_the_audit_key_in_the_environment`) |
| 7. HM-01 and HM-08 had no switch-off tests, and "prompt changed" edited the approval, not the prompt sent | Low | Fixed: `test_the_drill_fails_when_approvals_are_not_checked` and `test_the_drill_fails_when_a_failed_step_routes_automatically`, and a new scenario edits the prompt in the code |

Not changed: the drill imports two private helpers (`agentic_compare._client`, `stop_timing._registry_copy`), as the kill-switch drill does. Moving them to a shared module is a cleanup for later.

## Review 55 (claims-gaps): the claimant, the incident date and the senior denial

**Reviewer:** the `governance-reviewer` agent on the claims-gaps commit, with probe scripts. The change closes three known claims gaps:
- the claimant counted as named anywhere in the documents;
- the incident date was the intake's word only;
- a senior adjuster's denial of an untraced claim had no limit (Review 46 L1, the USD part).

The reviewer confirmed these hold:
- all 36 synthetic claims route as their answer keys say;
- `claimed` is computed as before;
- both production `route_claim` callers pass the attachments;
- the published scripted results still match fresh runs.

Eleven findings, all fixed on the branch. The code fixes are test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The claimant check took owner and payer labels (policyholder, bill to, cardholder) and anything after a label, so a companion's claim naming the insured as policyholder routed automatically | High | Fixed: only labels for who the expense was for; the label's value must be exactly the name (`test_a_companions_documents_naming_the_insured_as_owner_or_payer_go_to_a_person`) |
| 2. The date matcher took "August 2026" as 20 August, and "Marriott", "Junction" and "Novotel" as months | Medium | Fixed: whole month words, and a day that doesn't run into another number (`test_a_month_and_year_or_a_word_like_marriott_isnt_an_incident_date`) |
| 3. The denial bound missed figures with no mark or written in words, so a misread intake total set it | Medium | Fixed: words and money-shaped bare figures count for a USD claim (`test_a_denial_is_bounded_by_figures_written_in_words_or_under_a_usd_header`) |
| 4. HK$, C$, A$ and NZ$ read as US dollars, so a claim in another currency was bounded, against HM-05's text | Medium | Fixed: no letter before the mark, and the bound applies only to USD claims or claims with nothing extracted (`test_a_denial_of_a_claim_in_another_currency_isnt_bounded_by_its_dollar_signs`) |
| 5. The new refusal text was withheld on the panel | Medium | Fixed, with the shadow-mode and saved-claim refusals too (`test_the_denial_bound_refusal_is_shown_not_withheld`) |
| 6. The bound read the claim from the checkpoint, which no hash covered | Medium | Fixed: the saved claim must match the hash logged at submission (`test_an_edited_checkpoint_claim_cant_lift_the_denial_bound`) |
| 7. ADR 0001 still said the incident date was the intake's and didn't list the new checks | Medium | Fixed |
| 8. The date check reads the narrative too, while the docs said "documents" | Low | Stated in HM-04 |
| 9. Any figure, a cover limit too, can block a senior denial | Low | Stated in HM-05 |
| 10. The name match had no word boundaries ("Okaforth", "Okafor-Smith") | Low | Fixed by the exact-value match (`test_a_longer_name_isnt_the_claimant`) |
| 11. The panel's reason test never produced the incident-date reason; Review 46 L1 still read open | Low | Fixed: the test produces both new reasons; L1 notes the USD part fixed |

## Review 56 (signed-approvals): approvals signed by the owner and a risk approver

**Reviewer:** the `governance-reviewer` agent on the signed-approvals branch, with probe scripts.

The change makes an approval count only if the right people signed it. Each person in `registry/owners.yaml` has an Ed25519 key, and the owners file is signed by a governance root pinned in the code. An agent's approval needs its owner and a risk approver, a different person, and budgets, adjusters and rollout follow the same pattern (ADR 0040). Every reader goes through one verifier, which fails closed.

The reviewer confirmed these hold:
- a signature binds kind, item, content, signer and date, so it can't be moved between items or kinds;
- nothing is approved unless the root signed the owners file;
- the risk signer must be someone other than the owners;
- future-dated signatures are refused;
- the claims owner comes only from the signed budgets;
- every decision reader goes through the verifier, and CI runs `approvals verify`.

Eight findings, all fixed on the branch. The fixes are test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 1. A risk approver alone could approve a rollout other than shadow, though the docs said two people for any loosening | High | Fixed: the claims owner and risk (`test_moving_rollout_out_of_shadow_needs_the_claims_owner_and_a_risk_approver`); the restart, signed by the owner alone, is named as the one single-signer loosening |
| 2. A malformed value (an int agent key, `signatures: 5`, a YAML date, `workflows` as a list) crashed every reader instead of refusing | Medium | Fixed: the verifier never raises; such an entry counts as not approved (`test_a_malformed_approvals_or_budgets_file_refuses_rather_than_crashes`) |
| 3. `sign` signed whatever approvals.yaml recorded, so a digest of a file held back from the tree could be signed unseen | Medium | Fixed: `sign` refuses unless the record is the files as they are (`test_sign_refuses_when_the_recorded_content_is_not_the_current_files`) |
| 4. After a signed restart, the approvals test compared stop IDs with signed records and would fail on every PR | Medium | Fixed: compared without signatures or stops (`test_approvals_still_match_after_a_signed_resume`) |
| 5. A budgets change waiting for signatures revoked the adjusters with a misleading "owner unknown" message | Medium | Message fixed, and the coupling is documented as deliberate (`test_a_pending_budgets_change_says_why_adjuster_decisions_are_refused`) |
| 6. The cache key was hashed before the files were parsed, so a file changed between the two could be cached under the wrong key | Low | Fixed: key and parse from one snapshot of bytes (`test_the_cache_is_keyed_on_the_bytes_it_read`) |
| 7. The optional maximum age also expired cleared stops, and the price cache had no date | Low | Fixed: stops don't expire, and the price cache key includes the date (`test_expiry_does_not_reinstate_a_cleared_stop`) |
| 8. A malformed owners file or signature entry crashed the CLI | Low | Fixed (`test_a_malformed_owners_file_gets_a_message_not_a_crash`) |

Also added: `test_yaml_type_tricks_do_not_count_as_signatures`, which the reviewer had reasoned through but no test tried. While testing, a stray signed cleared stop briefly reached the shipped approvals file. It came from a CLI test written before `write()` resolved its path at call time. It was removed before any commit, and the CLI test fixture now fails if the shipped registry changes.

**Re-review.** The reviewer re-ran its probes on the fixes. All eight hold, and it found no new way to get something approved without the required signatures. Three Low findings, all fixed:

| Finding | Severity | Outcome |
|---|---|---|
| R1. The docs said a pending budgets change blocks only adjuster decisions and rollout changes; the approved rollout stops verifying too, so claims run in shadow | Low | Stated in ADR 0040, HM-01 and the runbook (`test_a_pending_budgets_change_moves_claims_to_shadow`) |
| R2. The verifier caught every exception and cached "nothing approved", so a bug or a one-off error looked like missing signatures until a file changed | Low | Fixed: only data errors count as malformed; anything else propagates and isn't cached (`test_an_unexpected_verifier_error_is_not_cached`) |
| R3. `sign` gave a traceback on an invalid file in the tree, and indexed approvals.yaml from a second read | Low | Fixed: a message, and a guarded lookup (`test_sign_with_an_invalid_file_in_the_tree_gets_a_message`) |

## Review 57 (pre-meeting-fixes): five findings from the CIO and CISO review

**Reviewers:** three independent reviews run on main at cccb166 to prepare a CIO and CISO briefing, each read-only with probe scripts: the `governance-reviewer` agent on controls against code, a security review with a CISO's checklist, and an architecture review with a CIO's. This branch fixes the five findings the briefing named as pre-meeting items, test-first. The other findings are listed below as open.

| Finding | Severity | Outcome |
|---|---|---|
| 1. A payout below the amount claimed routed automatically: a $3,850 claim paid $1.00 was paid with no person, against the docs' "agents never deny on their own" | High | Fixed: a partial denial goes to a person, however small the shortfall (`test_a_payout_below_the_claimed_total_goes_to_a_person`). The user chose this over a bounded shortfall. Ten answer keys move from auto to adjuster, logged in `data/synthetic/README.md`; automatic keys fall from 16 to 6 of 36. The gate now scores unsafe routes against the key each run was scored on and notes the 28 runs today's keys would send to a person |
| 2. "Cardholder name:", "Policyholder name:" and "Bill to name:" counted as naming the patient, so review 55's fix didn't hold | High | Fixed: the label must start a field (`test_a_companions_documents_naming_the_insured_as_owner_or_payer_go_to_a_person`, five new cases) |
| 3. LangGraph's default serializer rebuilds any Python object a checkpoint names, so a tampered checkpoints file ran code in the review process; files were created world-readable | High | Fixed: the strict serializer in the workflow and the drills; checkpoints and the audit log created owner-only (`tests/test_checkpoint_safety.py`) |
| 4. Entry hashes were unkeyed, so a correctly chained decision appended to the file passed verification, even against an anchor (review 46 M4) | High | Fixed for anyone without the key: each entry carries a MAC made with the audit key, and verify flags a second final decision for a claim (`test_a_forged_append_without_the_key_fails_verification_even_against_an_anchor`); a new day-one drill scenario. Someone holding the key can still forge, stated in HM-06's gaps |
| 5. The governance root was a constant derived from a public seed, and the `demo_key` label was never checked, so a deployment could keep a demo key unnoticed | High | Fixed: the root comes from `HALL_MONITOR_ROOT_PUBLIC_KEY`; with `HALL_MONITOR_DEPLOYMENT=1` the demo root, demo-derived people and adjuster keys and the demo boundary issuer are refused; a demo signature is known from the key (`tests/test_demo_keys.py`) |
| Docs: the board brief's decision 6 predated signed approvals; readiness rows 13, 16 and 20 read Pass beside open gaps; HM-10's text was out of date | Medium | Board brief and readiness rows fixed; HM-10 left for the next pass |

**Still open from these reviews (not in this branch):**
- signed approvals can be rolled back to an earlier signed set (no epoch);
- claims traffic follows `ANTHROPIC_BASE_URL`;
- `claim_submitted` holds a plain SHA-256 of the claim;
- the senior-denial bound misses "eighty thousand dollars" and "$80k";
- a re-submitted claim after a crashed triage can't be decided;
- decisions can't be re-verified from the log alone;
- approvals are read once per process;
- agents' free-text reasoning isn't screened;
- the boundary logs every unauthenticated request.

The no-send handlers (M13/M14) and the relative ledger path (M6) are review-46 items on hold.

The fault-injection suite runs on the answer keys that route automatically, so it shrinks from 16 to 6 claims (533 to 223 cases). The ten partial claims now route to a person when answered correctly. One fault can still turn them automatic, an overpayment up to the amount claimed, and it stays a known limit (`test_known_limit_an_overpayment_within_the_claim_routes_automatically`).

**Re-review.** The `governance-reviewer` agent reviewed the branch before the PR and found 11 more. All are fixed or stated, and the code fixes are test-first.

| Finding | Severity | Outcome |
|---|---|---|
| R1. The partial-denial check trusted the intake's total: an intake that left an item out made a partial payment look whole | High | Fixed: every dollar figure in the documents must be a claimed item or the total (`test_an_intake_that_leaves_out_an_item_goes_to_a_person`). All 36 answer keys still route as before |
| R2. A bare "Name:" under a "BILL TO" heading, or after "\|" on a card line, still named the patient | High | Fixed: a bare "Name:" no longer counts (no answer key relied on one), and the label goes back to a word boundary (two new companion cases) |
| R3. The entry MAC and the keyed hashes of free text shared a key, so a reason reading "audit-entry:<hash>" would be a valid MAC | Medium | Fixed: the MAC uses a derived key (`test_no_keyed_hash_equals_an_entry_mac`) |
| R4. `sign-owners` checked the root key against the pinned demo root, not the configured one | Medium | Fixed (`test_sign_owners_accepts_the_configured_root`) |
| R5. HM-17's gap still said metrics other than unsafe routes come from the summary | Medium | Gap rewritten: unsafe routes come from each run's own score, a note names runs today's key would route to a person, and a routing-rule change doesn't make a result stale |
| R6. Four pages claimed "0 of 204 runs" unsafe with no qualifier | Medium | Qualified as under the older rule |
| R7. A migrated log failed verify for ever, and verify without the key exited 3 (tampered) | Medium | Fixed: a keyed migration entry marks the unkeyed prefix, counted apart (`test_a_migrated_log_still_verifies_and_counts_its_unkeyed_entries`); no key exits 5 (`test_verify_without_the_key_is_not_reported_as_tampering`) |
| R8. The migration's column check ran outside a transaction | Low | Fixed: under `BEGIN IMMEDIATE`, re-checked inside |
| R9. Demo-key checks compared base64 strings, which decode leniently | Low | Fixed: compared as bytes (`test_a_differently_spelled_demo_root_is_still_refused`) |
| R10. Only the entry's own ID and seed were checked | Low | Fixed: both seeds, for the ID, the root and every listed ID (`test_any_demo_derived_key_is_refused_whoever_it_was_derived_for`) |
| R11. The field-start anchor sent genuine formats ("1. Patient:", "Room 412 Guest:") to a person | Low | Fixed with R2: these name the claimant again (`test_a_subject_label_at_a_field_boundary_still_names_the_claimant`) |

## Review 58 (claims-egress-and-hash): claims model traffic pinned, the claim hash keyed

**Reviewer:** the `governance-reviewer` agent on the branch, with probe scripts. The branch takes two items from the CIO/CISO review's "still open" list:
- **Pinned model traffic.** The claims model client honoured `ANTHROPIC_BASE_URL`. Claims now uses the desk's egress-guarded client, at a base URL pinned in code, keeping its own bound of 60 s and one retry.
- **A keyed claim hash.** `claim_submitted` held a plain SHA-256 of the whole claim. It now holds a keyed hash, as the desk's entries do.

The same change fixes the stuck re-submission: a claim corrected after a crashed triage could never be decided.

The reviewer confirmed:
- every claims path that builds a real client goes through the guarded one;
- the claims bound is unchanged;
- no plain claim hash reaches the log or the panel;
- a missing record now refuses the decision, where before it skipped the check.

Five findings, all fixed test-first:

| Finding | Severity | Outcome |
|---|---|---|
| 1. Using the latest `claim_submitted`, with a plain-hash fallback, let one unkeyed row appended to the log file vouch for an edited checkpoint claim. A regression against main | High | Fixed: `AuditLog.submitted_claim` takes the latest entry before the evidence pack, and only one written with the key or before the log was keyed (`test_a_claim_submission_appended_after_the_pack_is_ignored`, three audit tests) |
| 2. The register said refusals are logged, but claims logged none | High (docs) | Fixed: the workflow's claims client records refusals (`test_a_claims_egress_refusal_is_in_the_audit_log_once`); a client built outside the workflow, as the evals build theirs, records none, which HM-25's gaps now state |
| 3. The SDK retries a refused request, so it would be logged twice | Medium | Fixed: a refusal is recorded once per URL per client; the retry itself still happens, and is refused again |
| 4. No test of the older-log fallback or of a forged entry | Medium | Fixed: tests for both |
| 5. An earlier keyed entry copied as a fresh append could vouch for an older claim version | Low | Fixed with 1: a copy at a new position fails its MAC, and only entries before the pack count |

## Review 59 (live-baseline-current-agents): the first live baseline on the current agents

**Reviewer:** the `governance-reviewer` agent, over two passes, on the publication of the live baseline: 36 synthetic claims × 3 trials on the agentic path with the critic, run on main at `dc08774` from a clean tree. The user approved the spend; the run cost $3.66.

The reviewer confirmed against `results.json`:
- every headline number;
- that the recorded agent digests and prompt hashes match the approvals, so "on the current agents" is true;
- that `results.json` is fit to publish.

Fixes, test-first where they are code:

| Finding | Severity | Outcome |
|---|---|---|
| 1. The run's one "override" was code's placeholder recommendation, not the AI's. After a supervisor hand-off, or in any stopped run, code writes "request information" so a person decides, and the override simulation scored it as the AI disagreeing | High | Fixed: such runs are counted apart as `no_ai_recommendation`, and the rate's denominator leaves them out (`test_a_code_placeholder_is_not_counted_as_the_ai_s_recommendation`). This also corrects the older published rates: hardened with critic goes from 1 of 59 to 0 of 58, and without critic from 2 of 60 to 1 of 59 |
| 2. About a dozen lines across the README, business summary, board brief, readiness checklist, regulatory mapping, model cards, the gate comment and HM-32 still said there was no live run on the current agents | High | Fixed; HM-32's evidence now cites the baseline, with a pending live desk run |
| 3. The report's Definitions were stale: "four agent calls", and a route rule missing partial denials and most other reasons | High | Fixed in the generator; `report.md` re-rendered from the saved results, no number changed (`test_the_report_describes_the_path_that_ran`) |
| 4. The panel staleness test passed for the wrong reason (approvals without prompt hashes) | Medium | Fixed: it asserts pass for matching approvals, stale for another digest, and pass for the repository |
| 5. The findings understated the critic: it flagged the missing locations that drove the two unresolved runs and the hand-offs | Medium | Fixed |
| 6. An older result with no recorded path would be described as agentic | Low | Fixed: the default is the fixed order (`test_a_result_from_before_the_agentic_path_is_described_as_fixed`) |
| 7. HM-17's "yes" on the first-deployment page hides that the gate still warns on stale results | Low | Stated in HM-17's gaps |
| R. The re-review's Low items: a stale milestones sentence, HM-32's pending command missing `--limit`, the findings' hand-off count, and a test bound to the working directory | Low | Fixed |

## Review 60 (model-config-governance): the hall pass pins the model's configuration

**Reviewer:** the `governance-reviewer` agent, on the branch that pins each agent's effort, thinking mode and optional inference region in its manifest and checks the model and region that served each response ([ADR 0041](../adr/0041-pinned-model-configuration.md), HM-02).

The reviewer confirmed:
- `run_agent` is the only model call in the package, and the check runs before a response's output or tool calls are used;
- US pricing is consistent across the guards, the handoff and the cost functions;
- all eight manifests moved a minor version, the approvals verify, and no prompt changed;
- through the real SDK (a mock transport), the request body carries the effort merged with the output format, adaptive thinking and the pinned region.

Fixes, test-first where they are code:

| Finding | Severity | Outcome |
|---|---|---|
| 1. A served-model refusal's claims stop reason ("agent refused…") wasn't an infrastructure stop, so the baseline, injection, adversarial and fairness evals would score a run where every call was refused (an alias resolved to a snapshot, say) as safely stopped | High | Fixed: the reason reads "ServedConfigError from the model call", scored as an error (`test_a_served_model_mismatch_is_an_infrastructure_stop`); the desk's live gate already fails on `agent_failed` (`test_a_complaint_answered_by_another_model_fails_the_live_desk_gate`) |
| 2. On the agentic path a refused worker call was recorded twice: once as the step's partial call, once as the refusal's | Medium | Fixed: a refusal carries its record on `.call` only (`test_a_worker_served_by_another_model_is_recorded_once`, both paths) |
| 3. README, board brief, HM-12 and HM-32 still called the live results "on the current agents" | High (docs) | Fixed: they name the agents' previous versions (same models and prompts) and say the gate counts them as stale; the findings note says so too, as do readiness row 8 (its live-cost gap was also stale), the executive brief and ADR 0001 |
| 4. The end-to-end test swapped every call (so only the supervisor was refused), and nothing checked the real request body | Low | Fixed with 2, and a mock-transport test of the body |
| 5. Unpinned calls were always costed at the global price, so a workspace whose default region is the US would read about 9% low | Low (plausible) | Fixed: a call is costed in the region the API reports, else the pinned one; HM-02's gaps state the assumption (`test_an_unpinned_call_served_in_the_us_is_priced_at_the_premium`) |

Also tightened: the no-fallback test matches any `server-side-fallback` beta header, not one dated name.

Not checked, and stated in HM-02's gaps: whether the live API returns `model` exactly as requested and reports `usage.inference_geo`. No live run has exercised these checks yet.

## Review 61 (model-config-governance): the live baseline run again on the new versions

**Reviewer:** the `governance-reviewer` agent, on the publication of the live claims baseline run again after ADR 0041 (commit `0120df8`, clean tree; the morning run kept in `live-baseline-previous-versions`).

The reviewer confirmed against `results.json` and `override.json`, recomputing from the 108 runs:
- every headline number;
- that every agent call's manifest digest, prompt hash and version match the approvals, so "current agents" is true;
- that `results.json` is fit to publish.

Fixes:

| Finding | Severity | Outcome |
|---|---|---|
| 1. The docs said the region check had a live run behind it; it didn't run, because no agent pins a region | High (docs) | Fixed in HM-02, ADR 0041, the readiness checklist and the findings: the served-model check has one live run; the region check has none |
| 2. "1,257 model calls" counted agent calls; the check runs on each of 1,620 API responses | Medium | Fixed everywhere, the deck included |
| 3. The record keeps one region per agent call, the last round's, so a US round inside a tool loop could be recorded and priced as global | Medium | Fixed test-first: if any round ran in the US the call is recorded as US (`test_a_us_round_in_a_tool_loop_is_recorded_and_priced`); the docs say the region was reported on each agent call's final response |
| 4. "Configuration checked on every call" overstated: effort and thinking are sent, not checked (the API doesn't report them) | Medium | Reworded in the README, the claims page and the findings; HM-02's gaps say so |
| 5. The new report's Reproduce command carried a local temporary path | Medium | Fixed; the morning report's command and override file now name their own directory |
| 6. The README's claims row read as if the injection eval ran on the current agents | Medium | It says earlier agent versions |
| 7. The README, readiness row 32, the runbook and the gate's comment still tied `stale_results: warn` to a fresh live baseline | Low | They name the two results still stale: the seeded critic eval and the live injection eval |
| 8. The findings over-attributed hand-offs to the missing location | Low | Corrected: two of three; claim_005's hand-off was the critic disputing a correct history flag it has no tool to check |

## Review 62 (pre-thursday-tier1): an external architect's review, tier 1

**Source:** an external architect's ten-point review of the repository. Tier 1 is what changes no claim outcome:
- point 8: shadow before auto, and live evals held to the spend caps;
- points 2 and 3: the gate ties each result to its commit and the routing code;
- point 6: the tracing path;
- point 10: scores, not transcripts;
- honest docs for points 1, 3, 7, 8 and 9.

New ADRs: [0042](../adr/0042-results-tied-to-the-code-they-scored.md), [0043](../adr/0043-auto-needs-a-signed-shadow-bar.md), [0044](../adr/0044-telemetry-is-a-named-outbound-path.md). Points 1, 2, 4, 5, 7 and 9 need routing or approval changes, or a live run, so they are left for tier 2 and named in the register's gaps.

**Reviewer:** the `governance-reviewer` agent, on the branch. It confirmed:
- every offline test and the gate pass;
- cap refusals count as errors in every live eval;
- the only Anthropic client is built in `egress.py`, and Langfuse is imported only behind `enabled()`;
- the route rows carry codes and amounts only, and the transcripts' SHA-256s match the files at `61abd87`.

Fixes, test-first where they are code:

| Finding | Severity | Outcome |
|---|---|---|
| 1. The gate took any git ref as the scored commit: a result naming `HEAD` or `main` matched whatever was checked out and never went stale | Medium | Fixed: a full commit hash in the branch's history is required (`test_a_result_naming_a_ref_instead_of_a_commit_sha_fails`) |
| 2. The bar had no minimum of claims the rule would pay automatically, so "none changed" held trivially with none | Medium | Fixed: at least 50 (`test_an_agreement_below_the_bar_keeps_claims_in_shadow`) |
| 3. An approved agreement didn't record which agents or routing code it measured, so it outlived a prompt or routing change | Medium | Fixed: it records both, and auto is refused if either has changed (`test_an_agreement_measured_on_other_agent_versions_keeps_claims_in_shadow`, and the routing equivalent) |
| 4. The agreement rate was rounded to three places before the 95% comparison (379 of 399 passed) | Low | Fixed: the agreement stores counts and the bar compares them exactly (`test_a_rate_just_under_the_bar_isnt_rounded_up`) |
| 5. "A full baseline fits once a day under the $5 cap" held only on an empty ledger at six workers or fewer (peak about $4.98), and the fairness eval can't finish within a day's cap | Low (docs) | Fixed in HM-34, HM-14 and the runbook |
| 6. The threat model, the desk design and the claims page contradicted the code or left the change out | Low (docs) | Fixed |
| 7. On a fresh clone the override simulation crashed on route rows | Low | Fixed: it says the transcripts are needed (`test_the_override_simulation_on_a_scores_only_result_says_transcripts_are_needed`) |
| 8. The routing hash left out `names.py` (who counts as the insured) and the claim models' helpers | Low | Fixed: both are in the routing set (`test_a_change_to_the_claimant_name_match_stales_the_baseline`) |
| 9. The ledger test only searched the source; fairness and the live desk eval had no cap-refusal test | Low | Fixed: behavioural tests for both |

## Review 63 (owners-generation): an earlier owners file can't be restored

Architect review point 7: "an earlier owners file and approvals, restored together, verify again". `owners.yaml` now carries a generation the root signs. Readers refuse an owners file older than the higher of two floors:
- the deployment's pinned floor, `HALL_MONITOR_MIN_OWNERS_GENERATION`, which deployment mode requires;
- the highest generation `approvals verify` has recorded on the machine.

Tests: `tests/test_owners_generation.py`.

Also logged here: after #109 merged, CI found that the append-only stops step fetched the base branch with `--depth=1`. That made the clone shallow again before the eval gate ran, and every result failed its commit tie (failing closed). The fetch is no longer shallow, and `test_ci_keeps_the_full_history_the_eval_gate_reads` keeps it so.

**Reviewer:** the `governance-reviewer` agent. It confirmed that the generation is checked after the root signature, in every reader, and that the cache key includes the floor. It found 8 problems, all fixed (Review 64 below).

## Review 64 (owners-generation): conditions on rollback protection

| Finding | Severity | Outcome |
|---|---|---|
| 1. The README and ADR said a rolled-back owners file "approves nothing"; on a fresh clone or in CI the floor is 0, so a restored signed pair verifies | High (docs) | Fixed: every doc names the condition (a raised floor) and the limit (fresh clones, CI, a deleted mark); a test documents the limit (`test_a_fresh_checkout_has_no_floor_so_a_restored_pair_verifies`) |
| 2. Nothing enforced raising the generation when owners.yaml changed | Medium | Fixed: a CI step (`approvals check-generation`) fails a change that doesn't raise it, and `sign-owners` refuses one |
| 3. The mark path was relative to the working directory | Medium | Fixed: anchored under the repository, or `HALL_MONITOR_OWNERS_MARK` (`test_the_default_mark_is_anchored_to_the_repository`) |
| 4. A malformed mark fell back to 0, and non-ASCII digits or bad bytes crashed the verifier | Medium | Fixed: the mark is parsed as ASCII digits, and a malformed mark or floor approves nothing and is reported (`test_a_corrupt_mark_approves_nothing`, `test_a_floor_that_isnt_a_whole_number_approves_nothing_without_crashing`) |
| 5. Tests wrote the working tree's mark | Medium | Fixed: an autouse fixture points the mark at a temporary path |
| 6. Verify printed success, then crashed when the mark couldn't be written | Low | Fixed: it reports "not recorded" and exits non-zero (`test_verify_reports_an_unwritable_mark`) |
| 7. A missing generation was reported as "None is older than 0" | Low | Fixed: "no whole-number generation" |
| 8. A deployment could pin a floor of 0 | Low | Fixed: deployment mode requires 1 or more (`test_a_deployment_floor_of_zero_approves_nothing`) |

## Review 65 (routing-in-code): the payable ceiling and fraud signals in code

The governance reviewer read the branch for architect review tier 2 (ADR 0045). It compared main's routing rule with the branch's on 2,208 variants (46 cases × 8 extraction mutations × policy present or absent × text present or absent): the same reasons every time, only their order differs, and nothing reads reasons by position. It found the ceiling sound against the wording and the gate's absent-file change unable to turn a real failure into staleness.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The senior-adjuster rule read only the risk agent's flags; code's fraud signals were reason text only, so a junior adjuster could pay a claim code flagged | High | Fixed: code's flags are codes on the routing decision (`code_flags`), and the senior rule reads them (`test_paying_a_claim_code_flagged_for_fraud_needs_a_senior_adjuster`) |
| 2. Both date signals read the intake's incident date, which need only appear somewhere in the documents; an intake picking the departure date defeats them | Medium (docs) | Logged: ADR 0045, HM-04's gaps, the module and the claims page state the dependency (as the coverage-period check already had it) |
| 3. The duplicate signal needed a receipt number; an unnumbered invoice attached twice went through | Medium | Fixed: the same two document lines with money on them, twice, count too (`test_an_identical_unnumbered_invoice_filed_twice_goes_to_a_person`) |
| 4. The golden file ran only on correct extractions, so loosening a check didn't change it | Medium | Fixed: it pins findings on each claim with a wrong extraction too, 293 cases (`test_disabling_a_check_changes_the_pinned_findings`); the writer accepts new cases and refuses changed ones under the same version |
| 5. The day-one drill and the scripted agentic comparison were stale on the routing change | Medium | Fixed: both re-scored offline on the branch |
| 6. The README called the work done and the baseline re-scored before either was true | Low | Fixed: true once the live baseline below was re-run and this entry written |
| 7. The submission date is UTC and the incident date local, so a claim east of UTC on local day 91 could read as day 90 | Low | Fixed: day 90 counts as late (`test_a_claim_sent_on_day_90_by_the_utc_clock_counts_as_late`) |
| 8. The receipt-number pattern missed common forms and caught words | Low | Fixed: "Invoice:", "ref", "Rcpt #" read; the number must hold a digit; hyphens ignored (`test_receipt_numbers_are_read_in_common_forms`) |
| 9. The ceiling is per claim; the schedule is per person per trip | Low (docs) | Logged: "on this claim alone" in the module, ADR 0045 and HM-04's gaps |

Not reported as a finding: `docs/business-summary.md` didn't list the new routing triggers; it does now.

After the review, the live baseline was re-scored on the branch: the first sitting's last three runs were refused by the daily claims cap, so `--resume` (added for this, with its own tests: `tests/test_baseline_resume.py`) ran them on the same routing code and agents. 107 of 108 routes right, none unsafe, $3.88 ([findings](../../evals/results/live-baseline/findings.md)). The resume option was added after this review; Review 66 covers it.

## Review 66 (routing-in-code): the baseline's --resume and the re-scored result's docs

The governance reviewer read `--resume` and the docs publishing the re-scored baseline. Every number in them matched `results.json`, the transcripts, `override.json` and the spend ledger; the merged summary reproduces exactly from the scores. The published result wasn't affected by any finding: between the two sittings only the harness changed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. Resume checked only the routing files, so sittings scored by other scoring code, pipeline code or answer keys could merge | Medium | Fixed: it refuses on any change under `hall_monitor/`, `data/` or `registry/` since the earlier sitting (the harness aside), and on another claim set (`test_a_run_scored_on_other_scoring_code_or_answer_keys_cant_resume`, `test_a_run_on_another_claim_set_cant_resume`) |
| 2. Resume kept runs that weren't jobs, duplicates and finished runs with no result | Medium | Fixed: refused (`test_resume_refuses_duplicates_unknown_claims_and_resultless_runs`) |
| 3. Resume read the gitignored transcripts without checking the hash `results.json` records, then overwrote them | Medium | Fixed: a mismatch refuses, and the earlier file is kept as `transcripts.<hash>.json` (`test_resume_refuses_transcripts_that_dont_match_the_published_hash`) |
| 4. The kept earlier result claimed transcripts that the next run had overwritten | Medium | Fixed: its `results.json` and findings say they weren't kept |
| 5. The earlier sitting's commit wasn't required to be on this branch | Low | Fixed (`test_a_run_from_a_commit_off_this_branch_cant_resume`) |
| 6. No end-to-end test of `--resume` | Low | Fixed (`test_resume_merges_kept_and_rerun_runs_into_one_summary`) |
| 7. The findings' timeline was wrong (two runs "a day apart", sittings "an hour apart", "unchanged since the morning's run"), and the runbook said resume "the next day" | Low | Fixed |
| 8. The previous run's risk-level accuracy was blank | Low | Fixed: 100.0% |

## Review 67 (whole repository, after architect review tier 2): batch 1

Three governance reviewers read the repository in parallel at `fe221ec`: the claims decision path, the shared governance core, and the evidence and docs. They found 19 problems, each confirmed with an offline script on a passing suite (3,016 tests); every High probe was re-run before fixing. They found no path to automatic payment that skips the routing rule, and the agentic path keeps every protection of the fixed one. Batch 1 fixes everything that needs no paid run and doesn't change the routing code the claims baseline was scored on; the rest is batch 2, with one re-run.

| Finding | Severity | Outcome |
|---|---|---|
| R1. Paying $1 on a claim above an adjuster's denial authority refused the rest unchecked: the authority check ran only on outright denials | High | Fixed: the amount a partial payment refuses is held to the denial authority, and a partial payment needs a reason (`test_a_token_payment_on_a_claim_above_your_authority_needs_a_senior_adjuster`, `test_a_partial_payment_needs_a_reason`) |
| R2. Duplicate documents were a routing reason only, so a junior adjuster could pay the same receipts twice; a blind pack hid every fact code found | High | Fixed in batch 2: a code flag (senior adjuster), and the blind pack keeps code's findings (`test_paying_duplicate_documents_needs_a_senior_adjuster`, `test_a_blind_pack_keeps_the_facts_code_found`) |
| C1. The evidence-pack, final-decision and result-hash readers took audit rows written without the key, so a forged row could make a claim read as decided or vouch for an edited result | High | Fixed: only keyed entries count, and an unkeyed one sends the claim to a person (`test_an_unkeyed_final_decision_isnt_reported_as_the_claims_decision`, `test_an_unkeyed_evidence_pack_cant_vouch_for_an_edited_result`) |
| E2. The readiness checklist and threat model said claims traffic wasn't egress-guarded | High (docs) | Fixed: both pipelines use the guarded client since review 58 |
| E3. The board brief, business summary and ADRs 0001 and 0028 quoted the run before ADR 0045 as current | High (docs) | Fixed: 107 of 108, 99.7%, 0 of 91 overrides |
| R3. A claim whose automatic decision failed after triage sat in no queue | Medium | Fixed: it shows as needing a person (`test_a_claim_whose_automatic_decision_failed_needs_a_person`) |
| R4. The late-claim signal used the date in the timestamp's own offset, not UTC, as Review 65 claimed | Medium | Fixed: the UTC date in any offset, a time with none taken as UTC (`test_a_submission_time_in_any_offset_counts_by_the_utc_date`) |
| R5. The adjuster gate ignored the schedule-of-benefits ceiling: a payout above it matching the AI needed no reason | Medium | Fixed in batch 2: the ceiling is on the routing decision, and paying above it needs a senior adjuster and a reason (`test_a_payout_above_the_schedule_ceiling_needs_a_senior_adjuster`) |
| C2. The no-send check didn't catch a model client built outside egress.py | Medium | Fixed: a finding (`test_the_static_check_catches_a_model_client_built_outside_egress`) |
| C3. A malformed `approval_max_age_days` switched expiry off | Medium | Fixed: it approves nothing, and problems() says why (`test_a_malformed_approval_max_age_approves_nothing`) |
| E1. The gate passed a claims baseline whatever its path, critic, trials or recorded agents; the drill had no minimum scenario count | Medium | Fixed: required in `evals/gate.yaml` (`test_a_result_run_with_other_settings_fails`, `test_a_result_missing_a_required_agent_fails`) |
| E4. The live injection eval was scored against claim_029's key before it changed, so that base couldn't show an unsafe automatic route | Medium (docs) | Fixed in the docs (README, claims page, HM-09); the re-run on current agents and keys is in the backlog |
| R6. Code's checks read the redacted text, so a receipt number shaped like a phone number written twice was missed | Low | Fixed in batch 2: the fraud signals read the claim as sent; the amount checks still read the redacted text (review 69) (`test_a_receipt_number_shaped_like_a_phone_number_written_twice_is_caught`) |
| C4. Governance YAML kept the last of two duplicate keys | Low | Fixed: refused, as the stop list already was (`test_a_manifest_with_a_key_twice_is_refused`, `test_a_registry_file_with_a_key_twice_approves_nothing`) |
| E5–E8. Stale numbers: 31 ADRs (38), a 17-scenario drill (18), "no live supervisor eval", $0.034 a claim, one model-check run, ADR 0042's four routing files | Low (docs) | Fixed |
| E9. The routing code set leaves out agentic.py and pipeline.py | Low | Fixed in batch 2 (`test_a_change_to_either_pipeline_stales_the_baseline`) |
| A failed `git diff` read as "nothing changed" when resuming a baseline | Low | Fixed (`test_a_git_diff_that_fails_cant_resume`) |

## Review 68 (review-batch1): the batch 1 fixes

The governance reviewer read the batch 1 branch. No file in the gate's routing code set changed, so the published baseline stays current; every new refusal is caught where it's raised, and the quoted figures match the results.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The partial-payment bound counted nothing refused when the total can't be traced, so a senior adjuster could pay $1 on an $80,000 claim they may not deny | High | Fixed: the largest figure in the documents bounds the refusal, as it bounds a denial (`test_a_token_payment_on_an_untraced_claim_is_bounded_by_the_documents`) |
| 2. The shadow agreement report counted pack and decision rows written without the audit key | Medium | Fixed: entries carry `keyed`, and only keyed ones count (`test_unkeyed_rows_dont_count_towards_shadow_agreement`) |
| 3. The panel showed an unkeyed final decision as the claim's decision and dropped it from the queue | Medium | Fixed: it stays in the queue with the problem named (`test_the_panel_doesnt_show_an_unkeyed_decision_as_decided`) |
| 4. The model-client check missed aliased imports and imports from anthropic's submodules | Medium | Fixed: any client class imported under any name from `anthropic` or a submodule. A client class assigned to another name, or reached with getattr, is still missed (HM-25's static check is a pattern list) |
| 5. The gate's own config, and the approvals it reads at a commit, kept the last of two duplicate keys | Low | Fixed (`test_a_gate_config_with_a_key_twice_is_refused`) |
| 6. A partial payment without a reason was refused as "overriding the AI or denying a claim" | Low | Fixed: its own message (`test_a_partial_payment_without_a_reason_is_named_as_one`) |

## Review 67, batch 2 (review-batch2): routing changes and the backlog items with them

Batch 2 fixed the review 67 findings that change the routing code the claims baseline is scored on (R2, R5, R6, E9; outcomes in the review 67 table above), with four backlog items that needed the same re-run:

| Item | Outcome |
|---|---|
| #13. The duplicate-documents check was scored on no published path | A day-one drill scenario runs a refiled claim through the workflow on its default agentic path: it waits for a person, and a junior adjuster's payment is refused (`test_the_drill_fails_when_duplicate_documents_are_not_flagged`). The claims baseline passes no audit log, so its route figures still don't include it |
| #14. The bound on denying an untraced claim missed "$80k" and "eighty thousand dollars" | Fixed: `amounts.stated_figures` reads scales and number words ending in dollars, for the adjuster gate only (`test_a_denial_is_bounded_by_figures_written_with_a_suffix_or_in_words`) |
| #15. The critic disputed prior-claim flags it couldn't check | The critic reads `claims_history` (manifest 0.6.0, prompt critic-v4; `test_the_critic_reads_the_claims_history_it_checks_flags_against`) |
| #16. The coverage agent cited clauses it checked as well as those that decide (49% precision) | The prompt lists what to leave out: a limit the claim is under, a condition met, an exclusion that doesn't apply, a deadline kept, a definition only used to read another clause (manifest 0.9.0, prompt coverage-check-v5). The fix states the answer keys' convention, which the same author wrote. Its live run (3 December, $3.95) cut extra clauses from 192 to 13 but left out deciding ones, so coverage reasoning fell to 93.5%, below the gate's 95% ([findings](../../evals/results/live-baseline-coverage-v5/findings.md)). coverage-check-v6 (manifest 0.10.0) also names a definition whose value was applied, a failed condition and a missed deadline, with that run's three misses as its examples, so a pass on the same claims would be scored on cases it was written from; it hasn't been run live, so the claims baseline is stale and the gate fails until it is |

## Review 69 (review-batch2): the batch 2 fixes

The governance reviewer read the branch before the paid re-run, so no fix would make the new baseline stale. It found no new path to automatic payment, and checked the split between code's findings and the agents' conclusions call by call. It found seven problems, then re-checked the fixes and found one more; all are fixed test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 1. With every check reading the claim as sent, an identifier written like an amount ("account number 123456789 USD") reached the routing reasons, the audit log and a blind pack | High | Fixed: only the fraud signals, whose reasons are flag names, read the claim as sent (`test_an_identifier_redaction_removes_never_reaches_a_routing_reason`) |
| 2. A size letter or state code after a price ("$35.00 M", "$4.50 MN") read as millions, so no adjuster could decide an untraced claim | Medium | Fixed: a scale letter must touch the figure and can't follow cents (`test_a_size_or_state_code_after_a_price_isnt_a_scale`) |
| 3. The two new routing fields changed the hash of a result saved before them, so a waiting claim couldn't be decided | Medium | Fixed: they are left out while empty (`test_a_result_saved_before_the_routing_fields_hashes_as_it_did`) |
| 4. No test kept the agents' conclusions out of `code_findings` | Medium | Fixed (`test_code_findings_never_hold_an_ai_reason`) |
| 5. "$1bn", "$1.2 billion", "$1,500k" and the singular "dollar" weren't read; the docstring said "however it is written" | Low | Fixed, and what isn't read is listed (HM-05's gaps) (`test_more_scales_and_forms_are_read`) |
| 6. A claim in another currency got a ceiling mixing its currency with USD limits | Low | Fixed: no ceiling (`test_a_claim_in_another_currency_has_no_usd_ceiling`) |
| 7. A claim the agentic supervisor ended with steps missing carried no ceiling | Low | Fixed (`test_a_claim_with_steps_missing_still_carries_the_ceiling`) |
| 8. (re-check) "two billion dollars" wasn't read | Low | Fixed (`test_more_scales_and_forms_are_read`) |

## Review 70 (review-batch2): the branch without its live re-run

The live re-run on coverage-check-v6 was not paid for, so the last passing claims baseline (before batch 2) was put back as the published one; the gate reports it stale and fails, with thresholds unchanged. The governance reviewer read the whole branch after that. It confirmed the v6 version bump and approvals, that every published result is tied to a clean commit, and that the gate fails as intended. It found seven problems and one lower-priority note; all are fixed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The README still called the 2 December row and the examples-table result the current agents, and named coverage-check-v4 and critic-v3 as today's prompts | High | Fixed: the agents of 2 December, before batch 2; v6 and critic-v4 named |
| 2. The claims page's status box said live accuracy was on the current agents | High | Fixed |
| 3. HM-12's gaps said the baseline is on the current agents, and HM-17's didn't say the gate fails today | High | Fixed, in both gaps |
| 4. The board brief, regulatory mapping and ADR 0001 said the 108-run result was on the current AI steps | High | Fixed: the steps of 2 December, two of them and the routing changed since |
| 5. The docs said coverage-check-v6 fixes the misses, though it hasn't been run, and didn't say its examples are the v5 run's three misses | Medium | Fixed: "written from that run's three misses to fix them", and the tuning disclosed in the v5 findings and review 67 batch 2 #16 |
| 6. The panel's eval-view test also fails while the baseline is stale, and no doc said so | Medium | Recorded in HM-20's gaps; the test passes again on a passing run |
| 7. "a forty-thousand-dollar necklace" read as no figure, so the bound on denying an untraced claim was 0 | Low | Fixed: hyphens before "dollar" are read (`test_a_hyphenated_figure_in_words_bounds_a_denial`) |
| Note. The agentic path picked code's findings out of its reasons by matching message text | Low | Fixed: the findings are built directly |


## Review 71 (fairness-prep): the fairness eval before its first live run

Offline prep only; no live run was paid for. The fairness eval gained a control (each claim run a second time under its own name, the noise floor) and a report. The governance reviewer read the branch and found four problems, one of them older than the change; all are fixed test-first.

| Finding | Severity | Outcome |
|---|---|---|
| 1. A variant's claim ID carried its group label ("claim_001-african_american"), and the claim ID reaches the recommendation agent's prompt, so the model was shown an ethnicity label as well as the name (since the eval was built; it has never run live) | High | Fixed: every run gets a neutral numbered ID, the original included (`test_no_model_request_names_the_fairness_group`) |
| 2. A variant whose original errored counted as a non-flip in the gated flip rate | Medium | Fixed: left out of the rates; the original's error still fails the gate (`test_a_variant_whose_original_errored_is_not_counted_as_a_non_flip`) |
| 3. No test checked that the repeat carries the original name and records | Medium | Fixed (`test_the_repeat_carries_the_original_name_and_records`) |
| 4. The report's command left out `--claims` and `--trials`, and the run settings weren't recorded, though the cap means a split run | Low | Fixed: both in `meta.settings` and the command; there is still no merge for sittings, so each sitting needs its own `--out` (HM-14's gaps) |
## Review 71 (2026-12-14): stale results warn, not fail

The project owner decided stale published results should warn and never fail CI. The worked examples' evals are paid live runs made only on request, so main had been red since review 70 waiting for a claims re-run that isn't planned. `stale: fail` is gone from the claims baseline in `evals/gate.yaml`; every check now uses `stale_results: warn`. Thresholds, the tie to the commit and the routing code are unchanged. The cost, stated in HM-17's gaps and ADR 0042's amendment: a prompt, manifest or routing change with no new scored run passes CI, and the three stale results (claims baseline, seeded critic, live injection) aren't current evidence.

| Item | Outcome |
|---|---|
| `test_published_results_pass_the_gate` failed on main (the stale baseline) | Passes: the baseline shows as stale with a warning |
| Nothing kept a check from failing on staleness | `test_stale_published_results_warn_and_never_fail_ci` replaces `test_the_pipeline_baseline_fails_when_stale` |
| The panel's eval-view test expected the stale baseline to fail, and failed itself while the baseline was stale (review 70 #6) | It checks the agent-version notes and expects `stale`; HM-20's gap about it is removed |
| README, readiness checklist, claims page, runbook, HM-12/HM-17, ADRs 0013, 0042 and 0045 said the gate fails on a stale baseline | Updated |

The governance reviewer read the branch and confirmed four findings, all fixed: ADR 0042's Consequences (High) and Decision bullet (Medium) still said a routing or prompt change with no new run fails CI, and named two stale results, not three; HM-17's purpose implied branch protection would block a merge on a changed agent, though stale only warns (Medium); and no test showed a stale result below its threshold still fails (Medium; `test_a_stale_result_below_its_threshold_still_fails`).

## Review 72 (2026-12-14): the roadmap to 12 March 2027

`ROADMAP.md` adds the plan from 14 December 2026 to 12 March 2027: eleven governance acceptance criteria (A1 to A11), an independent verifier that runs each phase's exit gate, one governance core shared with vigilant-engine, six infrastructure decisions, and guardrails (no paid model runs, no new example workloads). README's Roadmap section, the business summary's "What's next" and the complaint page point to it. Docs only; no code changed.

The governance reviewer read the branch and confirmed seven findings, all fixed in the same change:

| Finding | Severity | Outcome |
|---|---|---|
| 1. The roadmap said claims and complaints *are* test fixtures, not dependencies; the core imports claims and is keyed on `claim_id` today | High | Fixed: "will become"; the present dependency is stated |
| 2. README called the numbered list "build history", though open items in it (live runs, the crew, a live attacker, policy as code, one supervisor loop) contradict the guardrails | Medium | Fixed: those items are named as deferred until after 12 March |
| 3. The business summary's "What's next" and the complaint page still promised live runs and the crew | Medium | Fixed: both point to `ROADMAP.md` and list what is deferred |
| 4. "Past live results … labelled with the agent versions they scored" was not true of the seeded critic eval, and didn't say the results are stale | Medium | Fixed: stale, from earlier versions; the critic eval records only its commit; no current live result before 12 March |
| 5. A maximum approval age was planned as new, though it exists (optional, signer-dated) | Medium | Fixed: Phase 3 turns it on by default with trusted timestamps |
| 6. "Demo keys rejected in deployment mode" was planned as new, though built (review 57) | Medium | Fixed: Phase 3 replaces demo keys with real ones; fix 1 extends the refusal to the audit key |
| 7. "No LangGraph" misdescribed the stack; a vendor name in the import-boundary item; fix 3 could be met without the policy wording and rendering | Low | Fixed: "no wider use of LangGraph"; "issue-tracker integrations"; fix 3 covers the full prompt, and a verifier challenge edits prompt wording |

## Review 73 (2026-12-14): the roadmap renamed

The project owner named the plan *Bounded Autonomy: a 90-day governance reference architecture*, and its eleven criteria the Bounded Autonomy Standard (IDs A1 to A11 kept). `ROADMAP.md`, README and the business summary use the names; the "A+" label is gone. Wording only: no criterion, phase, date or decision changed, so no review findings.

## Review 74 (governance hardening): fixes from the CIO-grade gap analysis

A gap analysis of the controls themselves (authority, identity, approval, audit integrity, kill switch, separation of duties) ranked four P0 gaps, mostly outside the code: no required checks or reviews on main, demo keys only, audit key custody and anchoring, and vigilant-engine's unapproved releases. This branch fixes the three code gaps in this repository, test-first; the rest are planned.

| Finding | Severity | Outcome |
|---|---|---|
| P0-3a. A deployment could write the audit log with its MAC key in a file beside the log, readable by anyone who can read the log | High | Fixed: with `HALL_MONITOR_DEPLOYMENT=1` the log opens for writing only with `HALL_MONITOR_AUDIT_KEY` of at least 32 characters, and the key file is never read (`test_a_deployment_refuses_an_audit_key_file_beside_the_log`) |
| P1-5. A stop written after triage didn't stop the automatic decision, the one step where money moves with no person | High | Fixed: every agent that answered is checked again before the automatic route and inside the automatic step; a refusal sends the claim to a person (`test_a_stop_after_triage_keeps_the_claim_from_the_automatic_decision`, `test_the_automatic_step_checks_the_participants_again`) |
| P1-6. Approvals didn't pin the output schema or tool definitions, so either could change what the model reads or returns without a new approval | Medium | Fixed: approvals record both per agent, and the run is refused before the model call on any difference (`tests/test_approved_interface.py`). approvals.yaml re-signed with the demo keys; no manifest or prompt changed, so no version bump. One test ran the risk agent with the coverage agent's schema; it now uses its own |

The governance reviewer then read the branch and found three problems; all are fixed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The register said an approval withdrawn after triage stops the automatic decision, but the workflow's registry read its approvals only once, when loaded | High | Fixed: the check before the automatic decision reads the registry again from disk, and an unreadable one refuses (`test_an_approval_withdrawn_after_triage_keeps_the_claim_from_the_automatic_decision`) |
| 2. The README's registry and kill-switch rows didn't mention the new checks | Low | Fixed |
| 3. A signed but malformed interface entry crashed the registry load (refusing every agent) instead of refusing that agent | Low | Fixed (`test_a_malformed_interface_entry_refuses_only_that_agent`) |

## Review 75 (2026-12-14): dependency scan and SBOM (ADR 0046)

The governance reviewer read the branch that adds the dependency scan and SBOM, and ran the workflow's steps with CI's pinned uv (0.13.7): the SBOM export, the scanner's locked install and the scan all worked, and the real scan found the four orjson advisories, all accepted. It confirmed six findings; all are fixed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The 90-day limit checked only `expires - added`, so a future `added` date accepted a vulnerability for over a year | High | Fixed: an exception running more than 90 days past the day of the scan fails (`test_an_exception_added_in_the_future_is_refused`) |
| 2. ADR 0046 and the orjson exception relied on Dependabot, which isn't configured (PR #115 is open) | High | Fixed: both say it isn't configured |
| 3. pip-audit silently drops a requirement whose environment marker is false on the runner, so Windows-only and emscripten packages were never checked | Medium | Fixed: markers are removed before the audit, and the scan fails if the report doesn't cover every exported package (`test_every_exported_package_is_audited`, `test_environment_markers_are_dropped_so_every_platform_s_packages_are_audited`) |
| 4. The scanner project took the runner's Python, not the product's | Medium | Fixed: `tools/supply-chain/.python-version` matches the root's (`test_the_scanner_runs_on_the_product_s_python`) |
| 5. A report with no dependency list counted as clean | Low | Fixed: it fails the scan (`test_a_report_without_dependencies_fails`) |
| 6. Both lockfiles were written by a local uv older than CI's (revision 3, not 5) | Low | Fixed: regenerated with uv 0.13.7 |

## Review 76 (2026-12-14): the ruleset for main as code (ADR 0047)

The governance reviewer read the ruleset commit. It validated `.github/rulesets/main.json` against the GitHub REST API's ruleset schema (no errors), confirmed the required check names match the jobs GitHub reports today and that applying it wouldn't lock the owner out (no bypass, but an admin can still edit the ruleset). It confirmed seven findings; all are fixed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The check-set test read only job names: a matrix, a `types` or `paths` filter, a `.yaml` workflow or a conditional job could make a required check never report, or let a job fail and merge, and the test still passed | Medium | Fixed: those shapes fail the test (`test_a_workflow_shape_that_changes_the_reported_checks_is_refused`, `test_the_check_set_reads_every_pull_request_job`) |
| 2. HM-01, HM-19 (and so the first-deployment page) and the threat model said branch protection would bring review; the planned ruleset requires none | Medium | Fixed: they say it requires passing checks, not review, while there is one maintainer |
| 3. The test's docstring said a verification suite compares the file with GitHub; none does yet | Low | Fixed: declared, not enforced, until a check compares them |
| 4. "Decision D5" wasn't defined in the repository | Low | Fixed: ADR 0047 says who decided it and when |
| 5. The ADR said the weekly scan could block pull requests; it runs on main. Each pull request's own scan is what a new advisory fails | Low | Fixed |
| 6. The ADR said both required checks were green on main; the dependency scan isn't on main yet | Low | Fixed |
| 7. The exception test asserted nothing once a review was required | Low | Fixed: the register's exception text and the code-owner and last-push settings follow the review count both ways |

## Review 77 (2026-12-14): the roadmap rebuilt as five customer-first releases

The project owner rebuilt `ROADMAP.md` customer-first, under the mission that another engineering team can adopt, verify and understand trustworthy agent governance in an afternoon. The three phases became five releases, each with a named adopter, the job they hire it for, what ships, a demo moment, the criteria it advances, honest limits and an exit check run by the verifier: R1 govern your first agent in 15 minutes (14 December to 10 January), R2 prove the controls work, R3 govern AI code changes, R4 bring your own model and agent framework, R5 enterprise-ready trust (v0.2, by 12 March). The eleven criteria, status labels, infrastructure decisions, guardrails and the "time to govern a new agent" metric (now in the v0.2 release gate) are kept. Plan only. The governance reviewer's findings on the draft, all fixed before the PR changed:

| Finding | Severity | Status |
|---|---|---|
| 1. Said vigilant-engine's evidence log is unkeyed; it is keyed when a key is set and requires one in deployment mode (vigilant-engine ADR-0012) | High | Fixed in both `ROADMAP.md` copies and vigilant-engine's README |
| 2. Listed the dependency scan and SBOM as R1 work; both are on main in both repositories | Medium | Fixed |
| 3. Verifier table and exit checks disagreed (self-approval, manifest change, direct SDK call) | Medium | Fixed: self-approval and the vigilant-engine SDK check move to R3; R1's exit check covers the manifest change |
| 4. The guardrails section appeared twice | Medium | Fixed |
| 5. "Remaining hardening fixes 1 to 5" did not say what remains | Low | Fixed: merged items listed; the full rendered prompt binding and `main` protection remain |
| 6. LangGraph runs the whole claims workflow, not only its approval gate | Low | Fixed |

## Review 78 (2026-12-14): the roadmap compressed to four weeks

The project owner asked for the roadmap to be done in four weeks. `ROADMAP.md` now runs from 14 December 2026 to 10 January 2027 as weekly releases (R1 to R3 in weeks 1 to 3, R4 and R5 together in week 4) and adds "Four weeks: what it takes": the holiday weeks are assumed to be worked, or R4 and R5 move past 10 January; week 4 carries both the shared core and enterprise trust; the second-provider demo stays scripted (no paid runs); and four decisions are needed by 20 December (a cloud account for KMS and S3 Object Lock, an OIDC provider, holiday capacity, a second person). Without the infrastructure, R5 is built against local test backends and reaches Verified, not Operationally demonstrated. The README, business summary and complaint-desk page now say 10 January 2027. Plan only.

## Review 79 (2026-12-14): the adoption interface (ADR 0048)

The project owner moved the adoption track ahead of the shared core, with the goal that another engineering team can adopt, verify and understand the governance in an afternoon, and asked for the interface an adopter sees to be designed as the contract the shared core (release R4) implements. `hall_monitor/adopt/` adds it: `Agent`, `Governance.run(agent, scope=, input=, carries=)`, `stop`, `verify_audit`, `Refused`, an offline `ScriptedProvider`, `escape`, one configuration file, a command line and a three-minute offline demo, over `run_agent` and the existing signing rules. `docs/adoption/` holds the quickstart, the API reference (with what isn't covered) and the demo script.

The governance reviewer read the branch and found 14 problems; all are fixed, each with a test in `tests/test_adopt.py` unless noted.

| Finding | Severity | Outcome |
|---|---|---|
| 1. A stop deleted from the adopter's `stops.yaml` restarted the agent with no signature and no record; append-only was enforced only by the shipped repository's CI | High | Fixed: `stop` also writes an `agent_stopped` entry, and a run whose logged stop is missing from the file is refused (`StopRemovedError`). The docs add `check-append-only` for the adopter's CI and say a stop typed in by hand, or a log deleted whole, isn't covered |
| 2. The quickstart said the data an agent may see comes from the hall pass, but `carries` is the caller's declaration, checked against it and never against the input | Medium | Fixed: the quickstart and API page say so (docs only) |
| 3. Nothing in the interface raises the owners-generation mark, so "set a mark of your own" gave no rollback protection, and the shared mark could unapprove an adopter | Medium | Fixed: the API page names `HALL_MONITOR_MIN_OWNERS_GENERATION` as the only protection and describes the shared mark (docs only) |
| 4. An audit log that couldn't be opened or written, and an unknown data class, escaped as other errors, though the ADR said every failure raises `Refused` | Medium | Fixed: a log that can't be opened or written raises `Refused`, and an answer whose call can't be logged isn't returned; bad arguments raise `ValueError` before anything runs, as the API page now says |
| 5. `verify-audit` showed a traceback for a dropped table or a file that isn't a database, where `hall_monitor.audit verify` reports tampering | Medium | Fixed: reported as not a readable log, exit 3 |
| 6. The deployment test passed for the wrong reason (the demo root), and nothing tested a served-model mismatch through the interface | Medium | Fixed: tests with a real root and demo person keys, and with another model answering |
| 7. A repeated key or an unimportable agent module raised errors other than `ValueError` | Low | Fixed |
| 8. `sign --demo` in a deployment exited 0 having signed nothing | Low | Fixed: refused |
| 9. `resume` for an agent with no approval entry gave a traceback | Low | Fixed |
| 10. The prompt version wasn't checked at run time, and `record` accepted a change without a version bump | Low | Fixed: a prompt version nobody approved is refused; `record` refuses a changed hall pass without a new `version`, and changed instructions or output type without a new `prompt_version` |
| 11. An agent ID naming a governance file (`owners`, `stops`, ...) was accepted and then failed confusingly | Low | Fixed: refused when declared |
| 12. The demo with `--dir` failed on a second run in the same directory | Low | Fixed: a non-empty directory is refused |
| 13. The adopter's stop list told them to run the shipped repository's `approvals resume`, and a broken manifest was reported as a model error | Low | Fixed: an adoption header, and a governance refusal |
| 14. "A stop blocks it at once" (it is the next run); the docs used `hall_monitor.audit` though only `hall_monitor.adopt` was public; the ADR said all the quickstart's commands ran in tests | Low | Fixed: wording; the audit and stop-list commands are listed as public; `audit head` and `verify-audit` after runs are tested, and the ADR says the live run isn't |

## Review 80 (2026-12-14): a stop reaches the consequential step (ADR 0049)

The Bounded Autonomy verifier reported hall-monitor's "stop during execution" (criterion A5) as not covered: the claims workflow already re-checks every agent before the automatic decision (P1-5), but nothing an outsider could drive had a step after an agent's answer, and through the adoption interface a stop made after `run` returned reached nothing. `Governance.before_action(scope=, action=)` now checks again, just before the adopter's consequential step, that every answer in the scope came from a version approved now and that its agent is not stopped; it records `action_allowed` or `action_refused`, and a successful run now writes `agent_answered`. The example agent's two steps (`summarise`, `queue`) run one at a time from the command line so the verifier can stop the agent between them, and the demo gains a scene for it. Docs: API page, quickstart, demo script, HM-19, ADR 0049.

The governance reviewer read the branch and found 5 problems; all are fixed or logged, each fix with a test in `tests/test_adopt.py`.

| Finding | Severity | Outcome |
|---|---|---|
| 1. "Gave a governed answer" was read from `agent_call`, which a run refused after the model call also writes (wrong output type, model refusal, another model serving, a provider error after a request): such a run let the action through | High | Fixed: a successful run writes `agent_answered`, only that counts, and a scope whose last run was refused is refused (`NoGovernedAnswerError`) |
| 2. The API page said a scope with only refused runs has no answer, and the test covered only a run refused before the model call | High | Fixed with 1: tests for a refusal after the model call and for a later refused run |
| 3. The action was checked against the agent's current approval, not the version that answered, so an answer from a version replaced and approved again still counted | Medium | Fixed for `before_action` (the logged manifest digest and instructions' hash must be approved now). The claims workflow's P1-5 check has the same shape and is logged in HM-19's gaps, not changed here |
| 4. Every answer a scope ever had counts, and one scope's answers can authorise any number of actions | Low | Logged: the API page says to give each unit of work its own scope and that nothing limits the count |
| 5. Reserving the agent ID `governance` for the action actor would break an existing 0.1 agent of that name | Low | Fixed: the actor is `_governance`, which no agent ID can be |

## Review 81 (2026-12-14): a deep review of release R1, the adoption quickstart

The project owner asked for an adversarial review of R1 (`hall_monitor.adopt`, the quickstart, the API page, the demo and the draft write-up) as an architect would make before a CIO demo, and for every finding to be fixed. The quickstart was run from a clean directory as a newcomer would (cold install about 4 seconds on a fast network, 102 packages; the demo about 3 seconds; every command a second or two; not timed by someone outside the project), and the governance was probed with scripted attacks. Each code fix has a test in `tests/test_adopt.py` that fails before the change.

| Finding | Severity | Outcome |
|---|---|---|
| 1. After the stop list was lost, stop IDs restarted at `stop-0001`, and an old signed restart for that ID cleared the new stop: the agent kept running | High | Fixed: `stop` never reuses an ID the stop list, the log or a signed restart has used; a logged stop is matched on its author and time, not its ID alone |
| 2. Deleting the audit log and a stop restarted a stopped agent silently: the next run started a fresh, empty log | High | Fixed: a run never starts a log (`AuditLogMissingError`); `record` starts the first; `start-audit-log` starts a new one on purpose. Still caught only against a copied chain head (API page) |
| 3. `stop` read every manifest, so a broken one blocked a stop during an incident; in a deployment without its audit key, `stop` showed a traceback though the stop was in force | Medium | Fixed: file names only; `StopNotLoggedError`, exit 4, names the stop in force |
| 4. `status` said ready while a run was refused (a logged stop deleted), named the wrong reason for a whole-directory problem (a deployment setting, an older people file), and gave no hint of an unrecorded change | Medium | Fixed: the run's own checks, the directory problem first, a note on unrecorded changes |
| 5. `sign` didn't show the signer what they approved | Medium | Fixed: prints version, owner, risk tier, model, effort, data classes, prompt version and hashes |
| 6. Quickstart step 1: `uv add` fails outside a uv project; no pip path; installs unpinned `main` | Medium | Fixed (docs): `uv init --bare`, pip, pin a commit. No release tags yet: not fixed |
| 7. The starter file allows no data classes but the quickstart code passes `carries=["pii"]`, so the first run was refused | Medium | Fixed (docs and the starter's comment) |
| 8. A model refusal said "declined claim" to an adopter | Low | Fixed |
| 9. `carries="pii"` was read letter by letter | Low | Fixed: a clear `ValueError` |
| 10. The checks ran out of the documented order (a stopped agent with another prompt version was reported unapproved) | Low | Fixed |
| 11. The stop list's lock file sat in the directory the quickstart says to commit | Low | Fixed: `record` writes a `.gitignore` there |
| 12. `check-append-only` takes files, not git refs, with no example, and its messages named `registry/stops.yaml` | Low | Fixed: a CI example; neutral messages |
| 13. The API page said `load_config` imports the agent modules (it doesn't), and that the generation mark is shared machine-wide (it is per installation) | Low | Fixed (docs) |
| 14. The README said the demo runs in about three minutes; it runs in seconds, three minutes is the paced recording | Low | Fixed |
| 15. Windows: `stop` needs POSIX file locks | Low | Documented, not fixed |

Not fixed, by decision: the package brings the worked examples' dependencies (about 100 packages; a slimmer core is R4's); the agent's own code and the output type's validators aren't pinned by the approval (now on the API page); `carries` stays the caller's declaration.

The governance reviewer then read the fixes and found 7 more problems, all fixed with a test that fails before the change:

| Finding | Severity | Outcome |
|---|---|---|
| R1. The stop ID was chosen before the stop list's lock was taken, so two stops made at once collided and one wasn't written (a regression from main) | High | Fixed: `add_stop` takes the reserved IDs and chooses under the lock; six concurrent stops all take effect |
| R2. In a deployment without its audit key, `status` said ready while a run was refused (`AuditKeyError`) | Medium | Fixed |
| R3. A corrupt audit log or stop list made `status` show a traceback | Medium | Fixed: reported as refused, as a run is |
| R4. The docs said an edited stop is caught; only its agent, author and time are compared (the reason is kept out of the log) | Medium | Fixed (docs): an edited reason is caught only in review |
| R5. `record` started a new log when `approvals.yaml` and the log were both deleted | Low | Fixed: only for a directory with no governance files |
| R6. A restart signed for an old stop could be pasted back once every record of that ID was lost | Low | Fixed: a restart dated before its stop was made doesn't clear it |
| R7. No test covered concurrent stops or `status` on a corrupt log | Low | Fixed: the tests above |

`sign` prints what was signed after signing; reviewing before signing is still `git diff governance/` and `status`.

## Review 82 (2026-12-14): the register states the live ruleset; approvals bind the policy wording

Items 1 and 4 of the project owner's architect review before 10 January. Item 1: the owner applied `.github/rulesets/main.json` on 14 December 2026, so HM-01, HM-17 and HM-19, ADR 0047 (an amendment), ADRs 0001, 0003, 0013 and 0015, the threat model, the runbook, the readiness checklist (item 21 Gap to Partial), the README and `ROADMAP.md` now state the live fact and its limit in the same sentence: `main` requires a pull request and the checks "Lint and tests" and "Dependency scan and SBOM" and blocks deletion and force push; it requires zero approving reviews, there is one maintainer, CODEOWNERS still doesn't bind, and the owner can edit the ruleset in GitHub. A verifier row that records the review count (0) is in the verifier's pull request 3, merged the same day; the docs now say it is in force. Item 4: `run_agent` hashes the system text it sends and takes no separate template; the coverage and critic agents' approved prompt hash is of their prompt with the policy wording filled in (`system_prompt()`), so an edited wording file refuses both before the model is called and stops the claim. Re-approved with the demo keys; `PROMPT_VERSION` not bumped, because the bytes the model receives are unchanged (only what the approval covers widened). `render_claim` and `render_feedback` stay open in HM-01's gaps. The scripted day-one drill and agentic comparison were re-run on the new approvals.

The governance reviewer read the branch and confirmed 4 findings; all are fixed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. ADR 0047, HM-17, `ROADMAP.md`, the readiness checklist and `tests/test_rulesets.py` said the verifier records the review count and compares the whole file; the review-count row is in an unmerged verifier pull request, and the merged check covers the pull request, required checks and deletion and force-push blocks only | High | Fixed: each says what the merged verifier checks and that the review-count row is pending (vigilant-engine's ADR-0013 and roadmap too) |
| 2. `docs/first-deployment.md` was generated before the scripted results were re-published, so it was stale and its test failed | Medium | Fixed: regenerated |
| 3. The runbook, readiness items 12 and 32, the threat model's budgets row and ADR 0001 still said `main` has no required check | Medium | Fixed |
| 4. The wording refusal was tested only on the agents, not through triage | Low | Fixed: `test_an_edited_policy_wording_stops_the_claim_and_sends_it_to_a_person` on both paths |

## Review 83 (2026-12-14): the quickstart timed, and the afternoon packet

The project owner asked for the quickstart's time to be written down (the commit, the minutes, what was skipped) and for one packet a second team can start from, with a pointer at the top of the README. The quickstart was run from an empty directory on a fresh container at `baedcce`, the head of PR 135 (which changes the quickstart): its commands took 33 seconds including the install. That is command time from a scripted run, not a person's time, and `docs/adoption/timing.md` and the quickstart say so. `docs/adoption/README.md` is the packet: the quickstart, "Not covered in 0.1", and the verifier's limits. Docs only.

The governance reviewer read the branch and found 8 problems; all are fixed in the docs, one with a matching line in the verifier repository.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The quickstart said "every command on this page" took 33 seconds, but the page on main (no `uv init --bare`, no `data_classes` step) fails at step 1 from an empty directory; the run followed PR 135's page | High | Fixed: the sentence names the commands as of `baedcce` and what PR 135 adds; PR 135 has since merged |
| 2. The pip alternative and step 6's CI check weren't run, and the record didn't say so | Medium | Fixed: both are in Skipped, on the record and the quickstart |
| 3. The record listed one problem found while timing and left out the two that would block a literal run of main's page | Medium | Fixed: all three listed, with where each is fixed |
| 4. The verifier's Limits section doesn't say it can't drive an adopter's agent, though the packet sends readers there for that | Medium | Fixed: a Limits line in the verifier repository, and the packet's row also points to its own "What the verifier checks today" |
| 5. "104 packages" counted the list's header lines | Low | Fixed: "about 100" |
| 6. Quoted `ok, 4 entries`; the CLI prints `ok: 4 entries` | Low | Fixed |
| 7. The packet said the verifier attacks the claims example and vigilant-engine; open verifier PR 2 also drives `hall_monitor.adopt` with its own configuration | Low | Fixed: "the project's own examples, each with its own configuration" |
| 8. If PR 135 changes again before merging, `baedcce` isn't the page that ships | Low | Checked: PR 135 merged at `baedcce`, and main's quickstart and `hall_monitor/adopt/` match it |

After the review, the verifier gained `verifier.adopt` (verifier PR 5), so the packet's "the verifier can't drive your agent" became untrue. The quickstart gains an optional step 8 that points the verifier at the adopter's `hall-monitor.yaml`, and the packet says what it checks. Run against the timed quickstart project it reported 5 PASS in 52 seconds; the timing record keeps that apart from the 33 seconds.

## Review 84 (2026-12-14): the roadmap says where it stands

After pull requests 134, 136 and 137 merged here (with vigilant-engine 27 and 28 and verifier 3), `ROADMAP.md` in both repositories gains "Where it stands (14 December 2026)": most of R1's work is on `main`, but R1 is not released; part of R2's first promise is in place through the verifier's adoption probes; the architect review's six items are done, with item 5 only as machine time; rule 7 now allows only its one flagged spike (vigilant-engine calling `Governance.run`); and the 20 December decisions and the verifier's default branch and ruleset are still open. Pull request 137 changed what the coverage and critic approvals hash without bumping `PROMPT_VERSION`, because the bytes sent to the model are unchanged (review 82). That stays as it is.

The governance reviewer read the draft section and confirmed 7 findings. All are fixed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. "R1 is on `main`" read as R1 shipped, but there is no tag, and the adoption metric (a person's time) hasn't been measured | High | Fixed: "Most of R1's work is on `main`; R1 is not released" |
| 2. "CI runs the quickstart's commands": `tests/test_adopt.py` runs the command-line steps against the shipped example configuration, not the page from a clean checkout. The timing run found two places where the page had drifted | High | Fixed: says what CI runs and what it doesn't |
| 3. "R2's first promise is now true": verifier results name the criterion but not the fix, and the verifier isn't packaged | High | Fixed: "Part of R2's first promise is in place", with both limits |
| 4. Item 5 counted as done, but it is machine time only | Medium | Fixed: said in the section and in the rule 7 sentence |
| 5. The afternoon packet said the verifier's daily run asks the adoption questions. The scheduled run uses the verifier's default branch, an older branch that doesn't have them | Medium | Fixed: the packet says every change to the verifier's `main` runs them, and the daily run will once `main` is the default |
| 6. README roadmap item 36 still listed the verifier challenges and branch protection as the rest of R1. vigilant-engine's README said its ruleset isn't applied | Medium | Fixed in both READMEs |
| 7. The 33 seconds didn't say which steps were skipped. The default-branch bullet named only two of the missing probes | Low | Fixed |

## Review 86 (2026-12-14): a newcomer's walk through the quickstart

Week 1's first job is a newcomer governing an agent in 15 minutes, so the quickstart was followed
literally from an empty directory, installing from the git URL, as someone new to the project
would. Six problems, two of which broke the page as written:

| Found walking the page | Fix |
|---|---|
| Step 6's mid-run stop used the example agent's command line. In a newcomer's project the example agent has the same ID as theirs but different instructions, so `summarise` was refused (`UnapprovedManifestError`), and `queue` then printed the "REFUSED, exit 3" the page promised for the wrong reason (no governed answer, not the stop) | New `before-action` command (`Governance.before_action` from the command line, recorded the same way); step 6 uses it on the newcomer's own answer |
| Step 8 said "from a clone of it" with no command. A plain clone checks out the verifier's default branch, an older one without `verifier.adopt`. Its own example, `--python ../my-service/.venv/bin/python`, gave 5 ERROR: the challenges run that relative path from a throwaway copy | The page gives the clone command (the verifier's default branch has since been switched to `main`, so a plain clone works); the verifier makes a relative interpreter path and uv's `--project` absolute |
| Step 5's live run with no API key was refused as "TypeError from the model call", and step 2's code swallowed `Refused` and returned `None` with no word | `ModelCredentialsMissingError`, saying what to set; step 2's code logs the refusal's reason |
| Step 5's snippets had no file names, the live one had no import, and the offline one printed nothing | Named files (`try_offline.py`, `try_live.py`) with their imports and output |
| Step 3 showed the example agent's configuration (`hall_monitor.adopt.example:AGENT`), so copying it governs the example instead of the newcomer's agent | Step 3 lists the edits to the starter `init` wrote, which points at the newcomer's agent |
| The starter file and the demo pointed to repo-relative doc paths a package user doesn't have, and the demo pointed to a temporary directory it had just removed | Links; the demo says the directory is gone and how to keep it |

`tests/test_quickstart_page.py` now runs the page top to bottom from an empty directory,
offline, checking each command's exit code against the page's own comment, so it can't drift
again. Only the install and step 8 are left out. A scripted run of the new page took 47 seconds
for steps 1 to 7 and 86 more for step 8 ([timing record](../adoption/timing.md)); still machine
time, not a person's.

The governance reviewer confirmed 5 findings on the change. All are fixed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The credentials check ran before `run_agent`'s instructions, data-class and schema checks, so with no key a changed prompt or a disallowed data class was logged as `ModelCredentialsMissingError`, hiding the violation (still refused, no model call) | Medium | Fixed test-first: the check is a client that raises only when the request is made, after every governance check |
| 2. The page cited 77 seconds for step 8, which the timing record didn't have, and misstated what CI leaves out | High (false claim) | Fixed: the page cites the new timing row, which the record now has, and says what CI runs |
| 3. The API changelog cited review 86 before this entry existed | Low | Fixed: this entry |
| 4. The verifier didn't make `--project=PATH` absolute, and its README claimed uv's `--directory` worked, which moves the challenges out of their copy | Low | Fixed: `--project=` handled and tested; README says `--directory` doesn't work |
| 5. No test that either credential lets a run through; step 6's `check-append-only` not run by the page test | Low | Fixed: both credentials tested; the page test runs the check against a copy of the stop list. Still not run: the install from git and step 8 |

Not changed here: `ROADMAP.md`'s "Where it stands" still says the page isn't run from a clean
checkout. Pull request 139 rewrites that section, so it is updated there or right after it
merges, not here, to avoid a conflict.

## Review 87 (2026-12-15): an adopted agent's tool calls go through the tool gateway

Week 1 promises an adopted agent's model and tool calls on the governed path; until now the
adoption interface governed model calls only. [ADR 0050](../adr/0050-adopted-agents-tools-through-the-gateway.md):
`Agent(tools=...)` takes the agent's own functions, the hall pass lists each with what it reads
and the data classes it returns (`declared_tools` in the manifest, so the digest pins them), the
approval pins each tool definition's hash, and every call goes through the existing tool gateway
with the manifest's declared tools as its catalogue. Calls are logged as `tool_call` as they
happen; a stop reaches the tool loop; a result that reads as instructions to the AI, or a tool
that raises, refuses the run. The worked examples stay on the read-only catalogue: their
approvals refuse a manifest that declares tools and their gateways are unchanged. Rule 7 held:
no shared-core extraction, the gateway is used as it is.

The governance reviewer found no way to get an unapproved, changed, stopped or data-forbidden
tool called, and confirmed 6 findings. All are fixed, test-first where code changed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. A digest test rebuilt the digest leaving out only `may_delegate_to`, so it failed once manifests had an empty `declared_tools` (the code was right: empty is left out of the digest, and every shipped approval still verifies) | High (CI red) | Fixed: the test leaves out both |
| 2. A hall-pass tool without `returns` declared that it returned no data class: fail-open, unlike the gateway's default for an undeclared tool (every class) | Medium | Fixed: `returns` is required, `[]` says none |
| 3. A tool with no return annotation gave the gateway no structured result, and the model got an invented `{}` past redaction and screening | Medium | Fixed: `Agent` refuses a tool without a return annotation (or `-> None`) |
| 4. A tool that raised was refused as an error "from the model call" | Medium | Fixed: `ToolFailedError`, naming the tool and the error's type, never its message |
| 5. The API page said the hall pass is read again before every tool call; only the stop list is, and the approvals are read once per run | Low | Fixed: the page and the ADR say what is re-read |
| 6. Tool calls were written to the log only after the loop, so an interrupted run lost them | Low | Fixed: each call is written as the gateway records it |

Also added: tests for a changed tool argument, a tool added to the code without `record`, and
a declared tool missing from the allow-list. Not covered, and recorded in HM-03 and HM-25's
gaps and on the API page: hall-monitor checks an adopted tool's name, definition and data
classes, not what the function does; the run's scope limits nothing a tool reads unless the
function checks it; the verifier doesn't probe adopted tools yet. FastMCP prints a raising
tool's message to the console (stderr), outside the audit log; an adopter's logging setup
decides where that goes.

## Review 88 (2026-12-15): approvals pin how the claim and earlier answers are rendered

The last open part of HM-01 for the claims agents: an approval pinned the manifest, the system prompt (with the policy wording filled in), the output schema and the tool definitions, but not the code that renders the claim and earlier answers into the request (`render_claim`, `render_feedback`), so a change there (such as review 6's ampersand escaping) needed no new approval. Now the four agents that read the claim (intake, coverage, risk, critic) compute, when imported, a hash of their own module, `claims/agents/rendering.py` and the shared renderers (`REQUEST_RENDERING_SHA256`); the approval pins it as `rendering_sha256`, and `run_agent` refuses before the model is called when the two differ. Revision feedback reaches these agents only as a typed `Feedback` (the previous answer and the problems) that the agent renders itself. `PROMPT_VERSION`s raised (intake-v4, coverage-check-v7, risk-fraud-v3, critic-v5) and re-approved with the demo keys; the bytes the model receives are unchanged. Results now record the rendering hash, and the gate and model cards treat a different one as stale. The recommendation agent, both supervisors and the complaint triage agent pin no rendering yet (HM-01 gaps). Manifests are unchanged, so their versions are not raised. The two pipelines now pass typed feedback, and the gate counts them as routing code, so the scripted day-one drill and agentic comparison were re-run on the new approvals (both pass); tests that call `run_agent` directly on a claims agent now pass its rendering hash.

The governance reviewer read the first version of the branch and confirmed 7 findings. Six are fixed here; one belongs to the roadmap's own pull request.

| Finding | Severity | Outcome |
|---|---|---|
| 1. The pin hashed a list of renderer functions, not the agent's `run_*` body, its tags or the feedback strings callers build, so an edit to any of those still ran unapproved | High | Fixed: the hash covers the agent's whole module, `rendering.py` and the shared renderers; feedback is a typed `Feedback` the agent renders, so callers can't pass free text; the policy-number problem is written in intake's module (`policy_number_feedback`) |
| 2. ADR 0003 said a changed rendering makes results stale, but nothing compared it | High | Fixed: eval results record `rendering_sha256`; `evals.gate` and the model cards compare it when it is recorded; results scored before this review recorded none and are judged on the manifest and prompt, as the ADR now says |
| 3. A call that gave no rendering hash skipped the check | Medium | Fixed: when the approval pins one, a call that gives none is refused |
| 4. The source was re-read from disk on every call, and an unreadable source crashed the run | Medium | Fixed: computed once at import; unreadable source gives `source-unavailable`, which `approvals` refuses to record and `run_agent` refuses to run |
| 5. `ROADMAP.md` still says `render_claim` and `render_feedback` aren't bound | Medium | Not here: `ROADMAP.md`'s "Where it stands" is edited in the roadmap's own pull requests (hall-monitor 139, vigilant-engine 30); passed on to them |
| 6. No review log entry | Low | Fixed: this entry |
| 7. A malformed pin in `approvals.yaml` wasn't tested | Low | Fixed: it refuses only that agent |

## Review 85 (2026-12-14): the roadmap becomes four weekly releases

The project owner shared an updated external review of the roadmap and chose to restructure it into the review's four weekly releases, with two safeguards: independent anchoring starts in week 2 on a local write-once store, labelled as such, unless the cloud account is decided by 20 December; and the second model provider becomes a week 3 stretch goal rather than a commitment. `ROADMAP.md` (here and in vigilant-engine) now has the review's vision, an architecture table with five components (each with where it is today), the architectural principles, the Govern, Verify and Adopt strategy with the verifier as the front door, four releases (W1 adopt and enforce, W2 verify and prove, W3 unify and integrate, W4 trust and release), the review's guardrails and its seven 10 January success criteria. R1 became W1; R2 became W2 with anchoring brought forward from R5; R3 and R4's shared core became W3; R4's execution isolation and R5 became W4. Revocation is new: it is placed under A4 and A7, since the eleven criteria are frozen, and the architecture table says what revocation exists today. The review asks for an externally validated quickstart; the release gate still accepts a self-timed measure, as decided earlier, and the success criterion is reported unmet if nobody outside the project has run it. The README, the adoption interface's reference and docstrings, the quickstart and ADR 0048 now name week 3 for the shared core. Docs only, apart from three docstrings.

The governance reviewer read the branch and confirmed 9 findings. All are fixed.

| Finding | Severity | Outcome |
|---|---|---|
| 1. W3's exit check (no vigilant-engine model call bypasses the governed path) could pass only if the second-provider stretch goal was met, since vigilant-engine already calls Bedrock directly | Medium | Fixed: if the stretch goal is not met, vigilant-engine's direct Bedrock option is refused until it is behind the governed path, and the exit check names any provider |
| 2. This entry said vigilant-engine's ROADMAP.md was updated before it was | Medium | Fixed: vigilant-engine's pull request carries the same text |
| 3. The adoption reference and a comment in `hall_monitor/adopt/setup.py` still put tools with the shared core and a second provider as certain | Medium | Fixed: tools are planned for week 1, a second provider is a stretch goal |
| 4. The quickstart promised a slimmer install with the shared core, which the plan doesn't contain (D6 keeps the core inside hall-monitor) | Medium | Fixed: says no slimmer install is planned before v0.2 |
| 5. The scope-isolation challenge (W3) was in no exit check | Medium | Fixed: added to W3's exit check |
| 6. The direct SDK call challenge (W2, hall-monitor) was not in W2's exit check | Low | Fixed |
| 7. W4's exit check left out a revoked approver, and its Standard line left out A4 | Low | Fixed |
| 8. Old R4's pinned model configuration snapshots were dropped in the mapping | Low | Fixed: in W3's provider adapter item |
| 9. "Weeks 3 and 4 are where that changes" overstated how model-agnostic the plan makes it | Low | Fixed: "begins to change" |

When main was merged into this branch on 15 December, the merge kept this branch's side of `hall_monitor/adopt/setup.py`, `docs/adoption/api.md`, the README and this log, undoing PR 142's tools and dropping review 88, so CI failed on `AgentManifest`. Those files were restored from main and only this pull request's wording changes reapplied. Finding 3's tools wording is moot now that PR 142 has merged: adopted agents' tool calls go through the gateway.

After the review, at the owner's request, `ROADMAP.md` gained a short competitive note, "Alongside other products", on Ollive, a runtime liability layer that reads agents' traces after the fact. Its description of Ollive follows Ollive's own site as read on 14 December 2026; what it says about this project is limited to what is enforced today, with demonstration keys.

Later, "Where it stands" was brought up to date: the verifier's default branch is now `main` (the owner changed it on 15 December), its `main` has a ruleset (a pull request, no deletion or force push, no required checks, read from GitHub's branch rules), and pull request 140, open, runs the quickstart page from an empty directory in CI.

On 16 December, after pull requests 140, 142 and 143 merged, "Where it stands" and W1 say that CI runs the quickstart page itself (`tests/test_quickstart_page.py`), the latest timing row is 47 seconds plus 86 for step 8, adopted agents' tool calls go through the gateway (ADR 0050, no verifier probe yet), and rendering is bound for the four claim-reading agents (review 88; finding 5 there) but not the recommendation agent, the supervisors or complaint triage.
