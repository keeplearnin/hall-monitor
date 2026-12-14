# Quickstart timing record

Each row is one run of the [quickstart](quickstart.md), start to finish, on a machine that had
never installed hall-monitor. "Skipped" names every step that wasn't done as written.

| Date | Who | Commit timed | Machine | Time | Skipped | Notes |
|---|---|---|---|---|---|---|
| 2026-12-14 | Scripted run by the project's coding agent, not a person | `baedcce` (head of PR 135, which changes the quickstart) | Fresh Ubuntu 24.04 container, Python 3.13, uv 0.11, empty uv cache | 33 seconds of command time, steps 1 to 7 including the install | The live model call in step 5 (no API key, no cost); the offline path ran instead | Measures only the commands. A person's time reading the page, writing `my_agent.py` and filling in `hall-monitor.yaml` is not in it. |

## What the 33 seconds covers

From an empty project directory: `uv init --bare`, `uv add` from the git URL at that commit
(4 s, 104 packages), the offline demo (3 s), `init` (2 s), `record`, `sign-owners`, both `sign`s
and two `status` calls (10 s), one offline run (1 s), `stop`, a refused run, `resume` and a run
again (11 s), and `verify-audit` with the audit head (2 s). Every command exited as the page
says: `status` refused before the second signature and while stopped, the stopped run raised
`Refused`, and `verify-audit` reported `ok, 4 entries`. The install time depends on the network.

## Found while timing

- Step 5's offline snippet runs in a separate file only if it imports `AGENT` and
  `TicketSummary` from `my_agent`; the page now shows that import.

## Still to do

A person's time is the measure that matters, so the next row should be a person working from
the page alone, ideally someone outside the project. A self-timed run by the maintainer counts
if it says so in the Who column.
