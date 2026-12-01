"""Decision records, the board brief and the review package must point at things that exist."""

import re
from pathlib import Path

import pytest

from hall_monitor.governance.controls import ROOT, load_register

DOCS = ROOT / "docs"
ADRS = sorted((DOCS / "adr").glob("[0-9][0-9][0-9][0-9]-*.md"))
PAGES = [
    *ADRS,
    DOCS / "adr" / "README.md",
    DOCS / "board-brief.md",
    *(DOCS / "review").glob("*.md"),
    *sorted((DOCS / "examples").glob("*.md")),
    ROOT / "README.md",
]
EXAMPLE_HEADINGS = [
    "Why this domain",
    "What the agents do",
    "What code decides",
    "Who decides",
    "Data",
    "Results",
    "Run it",
    "Where it lives",
]
CONTROL_IDS = {c["id"] for c in load_register()["controls"]}

LINK = re.compile(r"\]\(([^)\s]+)\)")


def _local_links(page: Path) -> list[str]:
    return [t for t in LINK.findall(page.read_text()) if not re.match(r"[a-z]+:", t)]


def _headings(page: Path) -> set[str]:
    return {
        re.sub(r"[^\w\- ]", "", h).strip().lower().replace(" ", "-")
        for h in re.findall(r"^#+ (.+)$", page.read_text(), re.M)
    }


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_relative_links_resolve(page):
    for target in _local_links(page):
        path, _, anchor = target.partition("#")
        resolved = (page.parent / path).resolve() if path else page
        assert resolved.exists(), f"{target} doesn't exist"
        if anchor and resolved.suffix == ".md":
            assert anchor in _headings(resolved), f"{target}: no anchor {anchor}"


# ADRs retired with the HR leave and partner claims examples on 2026-12-01: their numbers stay
# unused, and the index lists them, linking to the tag that keeps them.
RETIRED_ADRS = {17, 18, 19, 20, 32, 33, 34}


def test_adrs_are_numbered_in_order_and_indexed():
    numbers = [int(p.name[:4]) for p in ADRS]
    assert numbers == sorted(numbers) and not set(numbers) & RETIRED_ADRS
    assert sorted(set(numbers) | RETIRED_ADRS) == list(range(1, max(numbers) + 1))
    index = (DOCS / "adr" / "README.md").read_text()
    assert all(f"]({p.name})" in index for p in ADRS)
    assert all(f"{n:04d}" in index for n in RETIRED_ADRS)
    assert "four-examples-2026-12-01" in index


@pytest.mark.parametrize("adr", ADRS, ids=lambda p: p.name[:4])
def test_adr_has_status_and_known_controls(adr):
    text = adr.read_text()
    assert re.search(r"^- \*\*Status:\*\* (Accepted|Proposed|Superseded by)", text, re.M)
    cited = set(re.findall(r"\bHM-\d{2}\b", text))
    assert cited, "an ADR names the control it supports"
    assert cited <= CONTROL_IDS


def test_adr_0001_lists_every_routing_check():
    """The ADR that explains the routing rule must name each fact the code checks."""
    adr = (DOCS / "adr" / "0001-routing-decided-in-code.md").read_text()
    for fact in (
        "insured",
        "coverage period",
        "USD",
        "no policy record",
        "incident date",
        "claim documents",
        "add up",
        "already filed",
    ):
        assert fact in adr, fact
    # What the code no longer does (review 39, finding 1).
    assert "named only in a header still counts as USD" not in adr
    assert "traces as $20" not in adr


def test_adr_0006_says_the_step_order_is_the_supervisors():
    """ADR 0028 made the claims step order agentic; ADR 0006 must not still rest on fixed steps."""
    adr = (DOCS / "adr" / "0006-plain-python-then-langgraph.md").read_text()
    assert "0028-agent-picks-the-steps-code-holds-the-boundaries.md" in adr
    assert "since the steps are fixed" not in adr


def test_adr_0014_says_erasing_a_pack_leaves_the_checkpoint_copy():
    """A deleted pack isn't the whole answer to an erasure request while checkpoints keep a copy."""
    for name in ("0014-signed-decisions-and-stored-evidence.md", "0008-hash-chained-audit-log.md"):
        adr = (DOCS / "adr" / name).read_text()
        assert "checkpoint" in adr and "HM-10" in adr, name


@pytest.mark.parametrize("page", sorted((DOCS / "examples").glob("*.md")), ids=lambda p: p.name)
def test_every_example_page_has_the_same_headings(page):
    headings = re.findall(r"^## (.+)$", page.read_text(), re.M)
    assert headings == EXAMPLE_HEADINGS


def test_the_readme_counts_the_controls_in_the_register():
    import yaml

    count = len(yaml.safe_load((ROOT / "controls" / "controls.yaml").read_text())["controls"])
    readme = (ROOT / "README.md").read_text()
    assert f"Framework mapping | {count} controls in `controls/controls.yaml`" in readme


def test_the_readiness_checklist_counts_match_its_rows():
    """The summary line in docs/readiness-checklist.md must match the table's statuses."""
    import re

    text = (ROOT / "docs" / "readiness-checklist.md").read_text()
    statuses = re.findall(r"^\| \d+ \| [^|]+ \| \*\*(Pass|Partial|Gap)\*\* \|", text, re.M)
    counts = {s: statuses.count(s) for s in ("Pass", "Partial", "Gap")}
    line = (
        f"**Count:** {counts['Pass']} pass, {counts['Partial']} partial, {counts['Gap']} gap "
        f"({len(statuses)} items)."
    )
    assert line in text, line
