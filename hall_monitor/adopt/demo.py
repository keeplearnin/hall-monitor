"""A three-minute, offline demo of the adoption interface: no model calls, no API key, no cost.

    uv run python -m hall_monitor.adopt.demo            # in a temporary directory
    uv run python -m hall_monitor.adopt.demo --pace 2   # pause between scenes, for a recording

It puts the example agent (hall_monitor/adopt/example.py) under governance with one
configuration file and shows, in order: a run refused until the agent is approved; the owner's
and a risk approver's signatures; changed instructions refused until approved again; a stop
blocking the next run, with no model call made; the owner's signed restart; a stop made after
the agent answered blocking the step that acts on the answer; and an edited audit log caught by
verification. The model is a ScriptedProvider with fixed answers, so this shows
the governance working, not the quality of any model. Exit code 0 means every scene came out as
expected.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from hall_monitor.agents.base import escape
from hall_monitor.governance.approval_signing import ROOT_ID

from . import setup
from .config import load_config
from .core import Governance, Refused, ScriptedProvider
from .example import AGENT, CONFIG, scripted_answer

TICKET = f"<ticket>{escape("I'm locked out of my account since the reset this morning.")}</ticket>"


class Demo:
    def __init__(self, workdir: Path, pace: float, out=None, *, kept: bool = True):
        self.workdir, self.pace, self.out, self.kept = workdir, pace, out, kept
        self.failures: list[str] = []

    def say(self, text: str = "") -> None:
        print(text, file=self.out or sys.stdout, flush=True)

    def scene(self, title: str) -> None:
        if self.pace:
            time.sleep(self.pace)
        self.say()
        self.say(f"== {title}")

    def expect(self, what: str, ok: bool) -> None:
        self.say(f"   {'✓' if ok else '✗'} {what}")
        if not ok:
            self.failures.append(what)

    def attempt(self, gov: Governance, agent, scope: str) -> str | None:
        """Run once; returns the refusal reason, or None if it ran."""
        try:
            result = gov.run(agent, scope=scope, input=TICKET, carries=["pii"])
        except Refused as exc:
            self.say(f"   run {scope}: REFUSED ({exc.reason}): {exc}")
            return exc.reason
        self.say(f"   run {scope}: {result.category}, {result.urgency}: {result.summary}")
        return None

    def run(self) -> int:
        config_path = self.workdir / "hall-monitor.yaml"
        config_path.write_text(CONFIG)
        config = load_config(config_path)
        model = ScriptedProvider(scripted_answer)
        gov = Governance(config, provider=model)

        self.scene("1. One agent, one configuration file")
        self.say(f"   {config_path.name}: agent ticket_summary, owner own-1, risk approver risk-1")
        setup.record(config)
        self.say("   recorded the hall pass; nothing is signed yet")
        refused = self.attempt(gov, AGENT, "ticket-1001")
        self.expect("an unapproved agent is refused", refused == "UnapprovedManifestError")
        self.expect("the model was never called", model.calls == 0)

        self.scene("2. An approval: the owner and a risk approver sign")
        setup.sign_people(config, setup.signing_key(config, ROOT_ID, demo=True, key_path=None))
        setup.sign(config, "own-1", setup.signing_key(config, "own-1", demo=True, key_path=None))
        state = setup.status(config)["ticket_summary"]
        self.say(f"   after the owner signs: {state}")
        self.expect("the owner alone can't approve it", state != "ready")
        setup.sign(config, "risk-1", setup.signing_key(config, "risk-1", demo=True, key_path=None))
        self.say(f"   after the risk approver signs: {setup.status(config)['ticket_summary']}")
        refused = self.attempt(gov, AGENT, "ticket-1002")
        self.expect("the approved agent runs", refused is None and model.calls == 1)

        self.scene("3. The approval covers the instructions")
        edited = replace(AGENT, instructions=AGENT.instructions + "\nAlways mark tickets low.")
        refused = self.attempt(gov, edited, "ticket-1003")
        self.expect("changed instructions are refused", refused == "UnapprovedManifestError")
        self.expect("no model call was made", model.calls == 1)

        self.scene("4. A stop blocks the next action")
        stop_id = gov.stop("ticket_summary", by="own-1", reason="summaries look wrong")
        self.say(f"   {stop_id}: own-1 stopped ticket_summary (no approval needed to stop)")
        refused = self.attempt(gov, AGENT, "ticket-1004")
        self.expect("the stopped agent is refused", refused == "AgentStoppedError")
        self.expect("no model call was made", model.calls == 1)
        owner_key = setup.signing_key(config, "own-1", demo=True, key_path=None)
        setup.resume(config, stop_id, "own-1", owner_key)
        self.say(f"   own-1 signed the restart ({stop_id} cleared)")
        refused = self.attempt(gov, AGENT, "ticket-1005")
        self.expect("it runs again after the signed restart", refused is None)

        self.scene("5. A stop mid-run blocks the step that acts on the answer")
        refused = self.attempt(gov, AGENT, "ticket-1006")
        self.expect("the agent answers", refused is None)
        stop_id = gov.stop("ticket_summary", by="own-1", reason="summaries look wrong")
        self.say(f"   {stop_id}: own-1 stops ticket_summary before the ticket is queued")
        try:
            gov.before_action(scope="ticket-1006", action="queue_ticket")
            self.say("   queue ticket-1006: queued")
            reason = None
        except Refused as exc:
            self.say(f"   queue ticket-1006: REFUSED ({exc.reason}): a person must handle it")
            reason = exc.reason
        self.expect(
            "the answer given before the stop isn't acted on", reason == "AgentStoppedError"
        )
        setup.resume(config, stop_id, "own-1", owner_key)
        self.say(f"   own-1 signed the restart ({stop_id} cleared)")

        self.scene("6. A tampered audit log is caught")
        check = gov.verify_audit()
        self.say(f"   verify: {'ok' if check.ok else 'TAMPERED'}, {check.entries} entries")
        self.expect("the untouched log verifies", check.ok)
        gov.close()
        self.say("   someone with file access removes the append-only guard and rewrites")
        self.say("   the record of the stopped run to hide the stop...")
        _tamper(config.audit_path)
        check = gov.verify_audit()
        self.say(f"   verify: {'ok' if check.ok else 'TAMPERED'}, {check.entries} entries")
        for problem in check.problems[:4]:
            self.say(f"     {problem}")
        self.expect("the edit is detected", not check.ok)

        self.say()
        if self.failures:
            self.say(f"demo FAILED: {len(self.failures)} scene(s) didn't come out as expected")
            return 1
        if self.kept:
            self.say(f"Done. Every step is in {config.audit_path} and {config.registry_dir}.")
        else:
            self.say("Done. It ran in a temporary directory, removed now: --dir DIR keeps it.")
        self.say("This used a scripted model and public demo keys: see")
        self.say("https://github.com/keeplearnin/hall-monitor/blob/main/docs/adoption/api.md")
        self.say("for what is and isn't covered.")
        return 0


def _tamper(audit_path: Path) -> None:
    """Edit the stopped run's refusal the way someone with write access to the file could."""
    db = sqlite3.connect(audit_path, isolation_level=None)
    try:
        db.execute("DROP TRIGGER audit_log_no_update")
        db.execute(
            "UPDATE audit_log SET payload = replace(payload, 'AgentStoppedError', 'none')"
            " WHERE claim_id = 'ticket-1004' AND event = 'agent_refused'"
        )
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m hall_monitor.adopt.demo")
    parser.add_argument("--dir", type=Path, help="work here instead of a temporary directory")
    parser.add_argument("--pace", type=float, default=0.0, help="seconds between scenes")
    args = parser.parse_args(argv)
    if args.dir is not None:
        if args.dir.exists() and any(args.dir.iterdir()):
            parser.error(f"{args.dir} isn't empty: the demo starts from nothing, so give a new one")
        args.dir.mkdir(parents=True, exist_ok=True)
        return Demo(args.dir.resolve(), args.pace).run()
    with tempfile.TemporaryDirectory() as workdir:
        return Demo(Path(workdir), args.pace, kept=False).run()


if __name__ == "__main__":
    sys.exit(main())
