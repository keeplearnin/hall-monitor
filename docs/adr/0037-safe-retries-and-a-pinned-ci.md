# ADR 0037: Retries are safe, and CI runs only what is pinned

- **Status:** Accepted (hardening plan step 4)
- **Control:** [HM-05](../controls.md#hm-05), [HM-17](../controls.md#hm-17), [HM-23](../controls.md#hm-23), [HM-24](../controls.md#hm-24), [HM-33](../controls.md#hm-33)

## Context

**Idempotency.** The audit log already records each case once (`once=True`): a claim, a leave
request or a complaint can't be triaged or decided twice. Two gaps were in how IDs were made and
how retries were answered:
- The two submission forms gave each POST a new random ID. A double click, a browser resubmit
  or a network retry made a second complaint or leave request, with a second model run when
  live.
- A decision sent again after it was recorded, for example after a timeout, came back as
  "already decided" and logged a refusal, even when it was the very decision recorded. The
  caller couldn't tell whether their decision stood.

**CI supply chain.** The workflows ran third-party actions by moving tags (`@v4`), left the
checkout token on disk, used whichever uv the action fetched, could build packages from source,
pasted the live eval's input into a shell command, and had no time limit on CI. The job running
the live eval holds the API key.

## Decision

- **A form's ID comes from its page.** Each form page carries a fresh random key. The case's ID
  is a keyed hash, with the audit log's key, of that key and the submitted fields: `syn-` and 16
  hex digits for a complaint, `lr_web_` and 16 for a leave request.
  - The same page sent again with the same fields is the same case. It is triaged once, and the
    submitter is sent to it. This holds after a restart too, since the key lives with the log.
  - Edited fields make a new case.
  - A copy that arrives while the first is still running waits for the first and gets its
    outcome, an error if it failed, instead of starting a second run (review 51).
  - A leave request that stopped before the rules ran has no evidence pack, so the same page sent
    again prepares it again, as its page says to.
  - A post without a well-formed key is refused.
- **The same signed decision gets the recorded result.** For an adjuster's claim decision and an
  HR sign-off, a decision identical to the recorded one (the same signature, so the same record)
  returns the recorded outcome, marked `already_recorded`, and logs no refusal. That includes a
  copy that lost the once-only race to itself. Any other decision for a decided case is still
  refused: HR logs the refusal, and claims refuses without a log entry, as before. A claims
  decision's signature is checked over the fields as sent, since the log shows the signature. An
  HR request for more information sent again is refused as already recorded: it isn't a
  decision.
- **CI runs only what is pinned.**
  - Actions are pinned to full commit SHAs, with the version in a comment.
  - Checkout keeps no credentials on disk.
  - uv is an exact version and installs exactly the lockfile, hashes checked, with `--no-build`,
    so no locked dependency is built from source. The project itself is still built, by
    hatchling. No run step installs anything outside the lockfile.
  - The project's build backend is an exact version.
  - Every job has a time limit.
  - Inputs reach the shell through the environment, and the live eval's input must be one of
    the listed evals.
  - The job that holds the API key restores no shared cache.
  - `tests/test_ci_supply_chain.py` checks all of this, so a change that loosens one fails its
    own pull request.

## Alternatives considered

- **An `Idempotency-Key` header with a stored response.** It needs a table of keys and
  responses, and a rule for a reused key with a different body. Deriving the ID from the key and
  the fields gets the same result with no new state: the audit log's once-only write is the
  store.
- **Refusing a reused key with different fields**, as the IETF idempotency draft suggests. A
  browser's back button and an edited form send exactly that, and what the person means is a
  new submission, which is what they get.
- **Dependabot for the action pins.** It opens pull requests on a schedule. That's left for the
  owner to turn on; until then the pins are updated by hand.

## Consequences

- A form submission is a pure function of its page and fields, so a retry costs no second
  model call.
- A 16-hex-digit ID makes an accidental collision between two different submissions
  negligible. A collision would now be read as a repeat rather than refused.
- These are open:
  - the build backend is pinned but not hash-checked, and its own dependencies aren't pinned,
    so building the project runs unpinned code;
  - the runner image isn't pinned, and no SBOM or provenance is published;
  - the action pins are updated by hand;
  - the live eval's API key still sits in a job with third-party actions, now pinned by commit;
  - the spend ledger still reserves again for a case retried after a crash, which is the
    conservative side.
