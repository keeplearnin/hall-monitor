# ADR 0040: Approvals are signed by the owner and a risk approver

- **Status:** Accepted; amended by review 57 and by architect review point 7 (owners-file generations)
- **Control:** [HM-01](../controls.md#hm-01), with [HM-05](../controls.md#hm-05), [HM-19](../controls.md#hm-19), [HM-34](../controls.md#hm-34) and [HM-39](../controls.md#hm-39)

## Context

Until now an approval was a line in `registry/approvals.yaml`: a manifest digest, a prompt hash,
or the digest of the budgets, the adjusters or the rollout setting. Anyone who could commit
could regenerate the file. Whether a person reviewed the change depended on repository settings
(CODEOWNERS and branch protection), and branch protection isn't on. The file recorded what
was approved but not who approved it. Nothing stopped one person approving their own change.

A regulated firm's model risk function expects two things the file couldn't show:

- an approval names the people who gave it;
- whoever builds or owns a model isn't the only person who approves it (the second line
  reviews the first).

## Decision

- **Keys.** Everyone in `registry/owners.yaml` has an Ed25519 public key. One person, risk-101,
  is a risk approver (`risk_approver: true`): the second line.
- **The root.** The owners file is signed by a governance root. Its public key is pinned in
  `governance/approval_signing.py`. So adding a key, or making someone a risk approver, needs the
  root's signature. Changing the root needs a code change.
- **Who signs what.** The rules are in code, not in the file:

  | Approval | Signed by |
  |---|---|
  | An agent's manifest and prompt | its owner and a risk approver |
  | The budgets | every workflow owner they name and a risk approver |
  | The adjusters | the claims owner and a risk approver |
  | The rollout setting | the claims owner and a risk approver; or the claims owner alone for shadow |
  | A stop cleared (an agent restarted) | the agent's owner alone |

  - The risk approver must be a different person from the owners who signed. An owner who is
    also a risk approver can't sign twice.
  - The claims owner is the one the signed, approved budgets name. Editing who owns claims in an
    unapproved budgets file doesn't change who must sign.
  - Moving claims to shadow needs one signature: tightening shouldn't wait for a second.
  - A restart is the one loosening a single person approves. The owner stopped the agent alone,
    and the stop and its clearing are both in the reviewed history. The optional maximum age
    doesn't apply to it, so a restart doesn't silently lapse.
  - While a budgets change waits for its signatures, the claims owner is unknown. So adjuster
    decisions are refused and claims run in shadow (the approved rollout needs the claims owner
    too) until the budgets are signed; cases are refused anyway while budgets are unapproved. The refusal says so. This coupling is deliberate: the claims owner is taken only
    from signed budgets.
- **What a signature covers.** The signed message is canonical JSON containing:
  - the kind of approval;
  - the item it is for;
  - the content: digests and versions, but not the cleared stops, which are signed one by one;
  - who signed;
  - the date.

  So a signature doesn't count if the content was edited after signing, if it was moved from
  another item or another kind of approval, if it came from a key not in the owners file, or if
  it is dated in the future.
- **One verifier, fail closed.** `verified_approvals` returns only what verifies, and every
  reader goes through it:
  - the registry refuses the agent ("no approval signed by its owner and a risk approver");
  - spend is refused, and no model has a price;
  - adjuster decisions are refused;
  - claims fall back to shadow;
  - a stop stays in force.

  If the root didn't sign the owners file, nothing is approved.
- **Tooling.** `python -m hall_monitor.approvals` records the content. It keeps the signatures
  on anything unchanged and drops them from anything that changed. Then the commands below
  run. `sign` refuses unless approvals.yaml records exactly what the files in the tree are, so
  nobody signs the digest of a file they can't see.
  - `sign --as ID` adds one person's signature wherever it is needed (`--key PEM`, or `--demo`
    for a fictional person);
  - `resume STOP_ID --as OWNER` clears a stop;
  - `sign-owners` is the root's command;
  - `verify` lists what isn't signed well enough, and CI runs it.
- **Expiry, off by default.** If owners.yaml sets `approval_max_age_days`, older signatures stop
  counting. This supports periodic re-approval, such as an annual model validation. It is off
  here, so the published approvals don't expire under the tests.
- **A drill scenario.** The day-one drill widens a manifest, records it, and has its owner sign
  it alone. The claim must be stopped by the hall pass. A test switches signature checking off,
  and the drill must then fail.

## Consequences

- An approval now says who gave it. Provided the keys are personal, one person can't approve a
  change that loosens a control, except a restart.
- **The demo keys are public by design.** Every fictional person's key, and the root's, is
  derived from a public seed, and owners.yaml marks them `demo_key: true`. In this repository
  anyone can sign as anyone, so the signatures show the mechanism, not who approved. A
  deployment issues keys from its identity system (a smart card, an HSM, or signing behind
  single sign-on) and pins its own root, held offline or split (2 of N).
- What isn't covered (in HM-01's gaps):
  - the signing date is self-declared;
  - there is no revocation list beyond the root re-signing an owners file without the key;
  - an agent's new owner and risk can approve a change of owner without the old owner.
- Verification reads the registry files and checks about two dozen signatures. The result is
  cached on a hash of the same bytes it parsed. Uncached it takes about 25 ms, and about 0.4 ms once
  cached.
- Merging approvals.yaml still depends on repository settings. A signature makes an approval
  attributable, but it doesn't stop an unreviewed merge of a change that removes signatures.
  Such a merge fails closed: the item is simply no longer approved.

## Amended (review 57): a deployment refuses the demo keys

A pilot that replaced the people's keys but left the pinned demo root would be as open as the
demo, since anyone can derive the root's private key from the public seed. And the `demo_key`
label was typed into the YAML, never checked against the key.

- `HALL_MONITOR_ROOT_PUBLIC_KEY` replaces the pinned root.
- With `HALL_MONITOR_DEPLOYMENT=1`:
  - the demo root approves nothing;
  - any person or adjuster whose key is the one derived from the public seed for their ID is
    refused, whatever the label says;
  - the HTTP boundary won't serve with the demo issuer.
- Whether a decision was signed with a demo key is now computed from the key, not the label.
- Still open: signatures carry no sequence number, so a replaced approval restored with the
  files it approved verifies again. That needs an epoch kept outside the repository.

## Amended (architect review point 7): the owners file can't be rolled back

- `owners.yaml` carries a `generation`, signed by the root with the rest of the file.
- Readers refuse an owners file older than the lowest generation trusted: the deployment's
  `HALL_MONITOR_MIN_OWNERS_GENERATION` (required in deployment mode, 1 or more, like the root
  key) or the highest generation `approvals verify` has recorded (`var/owners_generation` under
  the repository, or `HALL_MONITOR_OWNERS_MARK`), whichever is higher. Only the verify command
  raises the mark; the panel and pipelines read it. A mark or floor that isn't a whole number
  approves nothing.
- CI fails a pull request that changes `owners.yaml` without raising its generation, and
  `sign-owners` refuses to sign one.
- So where a floor has been raised, revoking a key or removing an approver sticks: an earlier
  owners file and its approvals, restored together, approve nothing there.
- Not covered: a fresh clone and a CI run start with no mark and no pinned floor, so a pull
  request that restores an earlier signed pair passes CI; deleting the mark file resets the
  floor on that machine. The pinned floor in a deployment's own configuration is the part that
  holds.
- Still open: an earlier `approvals.yaml`, restored with the earlier files it approved under the
  same owners file, verifies again. Approvals have no generation of their own.
