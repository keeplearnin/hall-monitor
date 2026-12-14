# The three-minute demo

```bash
uv run python -m hall_monitor.adopt.demo            # in a temporary directory
uv run python -m hall_monitor.adopt.demo --pace 2   # two seconds between scenes, for a recording
uv run python -m hall_monitor.adopt.demo --dir demo # keep the files to look at afterwards
```

Offline: a scripted model with fixed answers, public demo keys, no API key, no cost. It shows the
governance working, not the quality of any model. It exits 0 only if every scene comes out as
expected, and CI runs it on every change (`tests/test_adopt.py`).

## The scenes

| Scene | What happens | What it shows |
|---|---|---|
| 1. One agent, one configuration file | The example agent's hall pass is recorded; a run is refused (`UnapprovedManifestError`) and the model is never called | Nothing runs on a hall pass alone |
| 2. An approval | The governance root signs the people; the owner signs, and the agent is still refused; a risk approver co-signs, and the run returns a typed answer | Two people, one of them the second line, approve every agent |
| 3. The approval covers the instructions | The same agent with one line added to its instructions is refused before the model is called | A prompt change is an approval change |
| 4. A stop blocks the next action | The owner stops the agent with no approval; the next run is refused (`AgentStoppedError`) and no model call is made; the owner signs the restart and it runs again | Stopping is instant and unilateral; restarting is signed |
| 5. A stop mid-run blocks the step that acts on the answer | The agent answers a ticket; the owner stops it before the ticket is queued; `before_action` refuses the queueing (`AgentStoppedError`); the owner signs the restart | A stop reaches work already in progress, not only the next run |
| 6. A tampered audit log is caught | The log verifies; someone with file access drops the append-only trigger and rewrites the stopped run's entry; verification reports the changed entry and the missing trigger | The record can't be quietly edited |

## Recording script (about three minutes)

Run it at `--pace 2` in a terminal with a large font. Suggested narration:

1. **(0:00)** "This is an agent that summarises support tickets. To put it under governance we
   installed one package and wrote one configuration file: who owns the agent, who approves it,
   which model it may use and what data it may see."
2. **(0:25)** "It has a hall pass, but nobody has approved it, so it's refused, and the model
   is never called."
3. **(0:45)** "The owner signs. Still refused: an approval needs the second line too. The risk
   approver signs, and now it runs."
4. **(1:15)** "Someone adds a line to the instructions. That's a different agent from the one
   approved, so it's refused until the same two people approve it again."
5. **(1:40)** "The owner sees something wrong and stops it. No meeting, no approval to stop.
   The next run is refused before any model call. Restarting takes the owner's signature."
6. **(2:15)** "This time the agent has already answered when the owner stops it. The answer
   is there, but the step that would act on it checks again, and refuses. A person handles it."
7. **(2:35)** "Every run, refused or not, went into the audit log, and it verifies. Now someone
   with access to the file removes the guard and edits the stopped run to hide it. Verification
   catches it: the entry changed after it was written, and the guard is gone."
8. **(3:05)** "This used a scripted model and public demo keys, so it shows the mechanism, not
   who approved. The API page says what is and isn't covered."
