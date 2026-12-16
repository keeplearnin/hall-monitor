"""The quickstart page, run as written from an empty directory, offline.

The page is read top to bottom: each Python block that starts with a file name is saved under
that name, each command is run when the page reaches it, and the exit code is checked against
the page's own comment (ending "exit N", 0 otherwise). So the page can't drift from the code: a
command that changes, fails or exits differently fails this test.

Left out, and why: the install (step 1's `mkdir`, `uv init` and `uv add`, which need the
network; this runs the checkout's own environment instead) and step 8 (the verifier is another
repository). Step 6's CI check runs against a copy of the stop list instead of the base branch's.
Step 5's live run runs with no key, so it shows the refusal the page describes and makes no
model call. The `before_action` snippet in step 6 is a fragment, not a file, so it isn't run;
its command-line form is.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "adoption" / "quickstart.md"

# Commands the page shows that this test can't run offline, by their start.
NOT_RUN = (
    "mkdir ",
    "uv init",
    "uv add",
    "git ",
    "cd ",
    "uv sync",
    "uv run python -m verifier.adopt",
)
# Step 6's CI check reads the base branch's stop list with git; here the base is the stop list
# as the page reaches it, so the check runs against an unchanged list.
BASE_STOPS = "git show origin/main:governance/stops.yaml > /tmp/base-stops.yaml"
EDIT = ("data_classes: []", "data_classes: [pii]")  # step 3's one edit for step 2's code
STEP = re.compile(
    r"```python\n# (?P<file>[\w.]+\.py)\n(?P<code>.*?)```"  # a file to save
    r"|```bash\n(?P<bash>.*?)```"  # commands to run
    r"|run\s+`(?P<inline>uv run python [\w.]+\.py)`",  # a command in the text
    re.S,
)


def _commands(block: str) -> list[str]:
    return [line for line in block.replace("\\\n", " ").splitlines() if line.strip()]


def _expected_exit(line: str) -> int:
    match = re.search(r"#.*\bexit (\d+)\)?$", line.rstrip())  # not "exit 3 if tampered with"
    return int(match.group(1)) if match else 0


def _run(line: str, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    argv = shlex.split(line, comments=True)
    assert argv[:3] == ["uv", "run", "python"], line
    return subprocess.run(
        [sys.executable, *argv[3:]], cwd=cwd, env=env, capture_output=True, text=True, timeout=120
    )


def test_the_quickstart_page_runs_as_written_from_an_empty_directory(tmp_path):
    page = PAGE.read_text()
    assert f"change `{EDIT[0]}` to\n  `{EDIT[1]}`" in page  # the edit this test makes
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("ANTHROPIC_", "HALL_MONITOR_", "PYTHONPATH"))
    }
    ran, outputs = [], {}
    for step in STEP.finditer(page):
        if step["file"]:
            (tmp_path / step["file"]).write_text(f"# {step['file']}\n{step['code']}")
            continue
        for line in _commands(step["bash"] or step["inline"]):
            if line == BASE_STOPS:
                base = tmp_path / "base-stops.yaml"
                base.write_text((tmp_path / "governance" / "stops.yaml").read_text())
                continue
            line = line.replace("/tmp/base-stops.yaml", "base-stops.yaml")
            if line.startswith(NOT_RUN):
                continue
            done = _run(line, tmp_path, env)
            assert done.returncode == _expected_exit(line), (line, done.stdout, done.stderr)
            ran.append(line)
            outputs[line] = done.stdout + done.stderr
            if " init --agent " in line:
                config = tmp_path / "hall-monitor.yaml"
                assert EDIT[0] in config.read_text()
                config.write_text(config.read_text().replace(EDIT[0], EDIT[1]))

    # Every step ran, in the page's order, with what the page says it shows.
    assert len(ran) == 20, ran  # every command the page shows, less NOT_RUN
    assert outputs["uv run python try_offline.py"].startswith("category='access'")
    live = outputs["uv run python try_live.py"]
    assert live.startswith("None\n")  # stdout, then the warning on stderr
    assert "ticket-1043 refused (ModelCredentialsMissingError)" in live
    refused = [out for line, out in outputs.items() if "REFUSED, exit 3" in line]
    assert refused and "REFUSED (AgentStoppedError)" in refused[0]
    assert any(out.startswith("ok: ") for out in outputs.values())  # verify-audit
    assert (tmp_path / "governance").is_dir() and (tmp_path / "var" / "audit.sqlite").is_file()
