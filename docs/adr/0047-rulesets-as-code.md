# ADR 0047: The ruleset main should have is kept in the repository and checked against the CI jobs

- **Status:** Accepted; applied on `main` on 14 December 2026 (see Amendment)
- **Control:** [HM-17](../controls.md#hm-17); Bounded Autonomy Standard A1 (change control)

## Context

Every control in this repository assumes that a change reaches `main` only through a pull
request that passed CI: the approvals check, the stops-are-append-only check, the owners
generation check, the eval gate, the no-send check and, since ADR 0046, the dependency scan.
Today `main` has one ruleset, which blocks deletion and force pushes on every branch. Nothing
requires a pull request or a passing check, so each of those checks is advisory, and CODEOWNERS
has no effect.

Rulesets are repository settings, changed in GitHub, not in a pull request. That makes them easy
to get wrong without anyone noticing: a required check whose name no workflow produces blocks
every pull request, and a job left out of the list can fail and still merge. The project has one
maintainer, and GitHub doesn't count an author's approval of their own pull request.

## Decision

- **The ruleset is a file:** `.github/rulesets/main.json`, in the shape the GitHub REST API
  takes, under CODEOWNERS (`/.github/`). It targets the default branch, is active, has no bypass
  actors, blocks deletion and force pushes, requires a pull request with every review thread
  resolved and merge commits only (they keep cited commits on `main`), and requires the CI jobs
  "Lint and tests" and "Dependency scan and SBOM", from GitHub Actions, on the latest code.
- **Tests keep it honest** (`tests/test_rulesets.py`): the required checks must be exactly the
  jobs that run on every pull request, so adding or renaming a job fails until the ruleset
  follows, and no bypass is allowed.
- **No approving review is required.** The project owner decided this on 2026-12-14 (decision
  D5 of the roadmap's infrastructure decisions: require status checks now, and record the
  single-maintainer limit as a governance exception, not as independent review). With one maintainer a required review can
  only be met by a bypass, which would defeat the ruleset. This is recorded in HM-17's gaps as a
  governance exception: the required checks are the only gate, which is status checks, not
  independent review. When a second maintainer joins, the file should require one approving
  review, code-owner review and approval of the last push, and the exception is closed.
- **Applying it is the owner's step**, with an admin token:

  ```bash
  gh api -X POST repos/keeplearnin/hall-monitor/rulesets --input .github/rulesets/main.json
  ```

  To change it later, `PUT repos/keeplearnin/hall-monitor/rulesets/<id>` with the same file. To
  check what GitHub holds, `gh api repos/keeplearnin/hall-monitor/rulesets` lists the rulesets
  and `gh api repos/keeplearnin/hall-monitor/rules/branches/main` the rules in force on `main`.

## Consequences

- Once applied, a failing check blocks the merge, so both required jobs should have passed on
  `main` before it is applied: "Lint and tests" since review 71, and "Dependency scan and SBOM"
  only once ADR 0046 is merged. Each pull request's own scan queries the live advisory database,
  so a newly published advisory fails every open pull request's scan (strict mode re-runs it
  after an update) until the dependency is fixed or the advisory accepted in a pull request,
  whose own scan then passes (ADR 0046).
- The existing "EDIT" ruleset (deletion and force pushes, all branches) stays; it overlaps on
  `main` and still protects other branches.
- Limits: the tests check the file, not GitHub. Whether the ruleset is applied and unchanged is
  a setting the tests can't see; until a check compares them, it is declared, not enforced. With
  no bypass, an emergency fix also has to pass CI; the owner can still edit or disable the
  ruleset, and GitHub records that in the repository's audit log, not here.

## Amendment (14 December 2026): what GitHub enforces

The owner applied the file on 14 December 2026 (ruleset 29447780; `vigilant-engine` has its own,
ADR-0013 there). GitHub now enforces on `main` a pull request, the checks "Lint and tests" and
"Dependency scan and SBOM" passing on the latest code, merge commits only, and no deletion or
force push, with no bypass actors; but it requires zero approving reviews, there is one
maintainer, CODEOWNERS still does not bind (code-owner review is not required), and the owner
can edit or disable the ruleset in GitHub. So this is change control by status checks, not
independent review, and the governance exception above stands.

The "until a check compares them" limit is partly met outside this repository: the independent
verifier (`keeplearnin/bounded-autonomy-verifier`) reads the rules in force on `main` daily and
checks that a pull request and every required check this file names are enforced and that
deletion and force pushes are blocked. It doesn't yet compare the rest of the file (bypass
actors, merge methods, strict checks). Since its pull request 3 (merged 14 December 2026) a row
also compares the approving-review count and code-owner review with this file and with the
values it records (0 and off), so a later requirement for one review is a deliberate change
there as well as here. A change in GitHub between runs shows
only at the next run.
