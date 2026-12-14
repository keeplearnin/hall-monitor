# Quickstart timing record

Each row is one run of the [quickstart](quickstart.md), start to finish, on a machine that had
never installed hall-monitor. "Skipped" names every step that wasn't done as written.

| Date | Who | Commit timed | Machine | Time | Skipped | Notes |
|---|---|---|---|---|---|---|
| 2026-12-14 | Scripted run by the project's coding agent, not a person | `718a460` (the rewritten page, PR for review 86) | Ubuntu 24.04 container, Python 3.12, uv 0.11, empty uv cache | 47 seconds of command time, steps 1 to 7 including the install; step 8 a further 86 seconds (verifier at `bd0bae4`, 5 PASS) | The live model call in step 5 (run with no key: refused before any model call, as the page says) and step 6's CI check | Measures only the commands. Every command exited as the page says. |
| 2026-12-14 | Scripted run by the project's coding agent, not a person | `baedcce` (head of PR 135, merged unchanged) | Fresh Ubuntu 24.04 container, Python 3.13, uv 0.11, empty uv cache | 33 seconds of command time, steps 1 to 7 including the install | The live model call in step 5 (no API key, no cost; the offline path ran instead), step 1's pip alternative, and step 6's CI check (`check-append-only` against the base branch) | Measures only the commands. A person's time reading the page, writing `my_agent.py` and filling in `hall-monitor.yaml` is not in it. |

## The second run (review 86)

The page was rewritten after a newcomer's walk-through (review 86): step 2's code logs a
refusal's reason, step 5's snippets are files with their imports, step 6 tries the mid-run stop on
the newcomer's own agent with the new `before-action` command, and step 8 says how to clone the
verifier. From an empty directory with an empty uv cache: `uv init --bare` and `uv add` from
the git URL at `718a460` (5 s), the demo (4 s), `init` and the six commands of step 4 (15 s),
both step 5 scripts (5 s), step 6's eight commands (18 s) and step 7 (2 s), 47 seconds in all.
Each command takes about 2 seconds, most of it starting Python and importing the package. Step 8
(clone, `uv sync`, `verifier.adopt` with the relative paths the page shows) took 87 seconds, 86
of them the challenges. Later commits to the review 86 pull request changed what a refusal is
logged as when there is no key (review 86, finding 1), not any command on the page.

## What the 33 seconds covers

From an empty project directory: `uv init --bare`, `uv add` from the git URL at that commit
(4 s, about 100 packages), the offline demo (3 s), `init` (2 s), `record`, `sign-owners`, both `sign`s
and two `status` calls (10 s), one offline run (1 s), `stop`, a refused run, `resume` and a run
again (11 s), and `verify-audit` with the audit head (2 s). Every command exited as the page
says: `status` refused before the second signature and while stopped, the stopped run raised
`Refused`, and `verify-audit` reported `ok: 4 entries`. The install time depends on the network.

## Step 8, timed separately

Step 8 was added after the timed run, when the verifier gained `verifier.adopt`. Run afterwards
against the same project (verifier `main` at `76cf424`), it took 52 seconds and reported
5 PASS, 0 FAIL, 0 ERROR, 0 NOT_COVERED. That time is not in the 33 seconds above.

## Found while timing

- Step 5's offline snippet runs in a separate file only if it imports `AGENT` and
  `TicketSummary` from `my_agent`; the page now shows that import.
- Two problems would have stopped a literal run of the page as it was before PR 135, and the run
  followed PR 135's page, which fixes both: `uv add` fails in an empty directory with no
  `pyproject.toml` (PR 135 adds `uv init --bare`), and `init` writes `data_classes: []`, so the
  `carries=["pii"]` run in step 2's code is refused until the hall pass lists `pii` (PR 135 says
  to add it). The run set `data_classes: [pii]` by hand, as PR 135's step 3 says.
- PR 135 merged with `baedcce` as its head: the quickstart and `hall_monitor/adopt/` on main
  after that merge are the same as the commit timed. A later change to either needs a new row.

## Still to do

A person's time is the measure that matters, so the next row should be a person working from
the page alone, ideally someone outside the project. A self-timed run by the maintainer counts
if it says so in the Who column.
