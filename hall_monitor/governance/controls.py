"""The controls register (controls/controls.yaml) and the document generated from it.

    uv run python -m hall_monitor.governance.controls     # regenerate docs/controls.md and
                                                          # docs/first-deployment.md

The tests in tests/test_controls.py keep the register honest: every code and test reference
must exist, every framework ID must be in controls/frameworks.yaml, every audit event the code
writes must be mapped, and docs/controls.md must match the register.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
REGISTER = ROOT / "controls" / "controls.yaml"
FRAMEWORKS = ROOT / "controls" / "frameworks.yaml"
DOC = ROOT / "docs" / "controls.md"
FIRST_DEPLOYMENT = ROOT / "docs" / "first-deployment.md"
TIER_TITLES = {
    "day_one": "Day one",
    "go_live": "Before go-live",
    "triggered": "When triggered",
    "example": "Worked example only",
}


def load_register(path: Path = REGISTER) -> dict:
    return yaml.safe_load(path.read_text())


def load_frameworks(path: Path = FRAMEWORKS) -> dict:
    return yaml.safe_load(path.read_text())


def _anchor(control: dict) -> str:
    return control["id"].lower()


def _ref(ref: str) -> str:
    if ref.startswith("pending:"):
        return f"*Pending live run:* `{ref.removeprefix('pending:').strip()}`"
    path, _, symbol = ref.partition("::")
    return f"[`{path}`](../{path})" + (f" `{symbol}`" if symbol else "")


def _has_evidence(control: dict) -> bool:
    return any(not e.startswith("pending:") for e in control["evidence"])


def evidence_is_current(ref: str) -> bool:
    """Whether a published piece of evidence was scored on the agents approved now: the result
    file beside it records the agent versions it ran, checked as the gate checks them. Evidence
    with no result file beside it (a data README) doesn't depend on agent versions."""
    import json

    from hall_monitor.evals.gate import stale_agents
    from hall_monitor.registry import load_approvals

    results = ROOT / Path(ref).parent / "results.json"
    if not results.exists():
        return True
    return not stale_agents(json.loads(results.read_text()), load_approvals())


def _tier_line(c: dict) -> str:
    line = TIER_TITLES[c["tier"]]
    if "part_of" in c:
        line += f", with {c['part_of']}"
    if c.get("trigger"):
        line += f": {c['trigger']}"
    elif c.get("purpose"):
        line += f": {c['purpose']}"
    return line


def render_first_deployment(register: dict) -> str:
    """The one page a client team starts from: the day-one controls, what go-live adds, and
    what to switch on when the system changes. Generated from the register's tiers."""
    controls = register["controls"]
    tiers = register["tiers"]
    folded: dict[str, list[str]] = {}
    for c in controls:
        if "part_of" in c:
            folded.setdefault(c["part_of"], []).append(c["id"])

    def link(i: str) -> str:
        return f"[{i}](controls.md#{i.lower()})"

    def ids(c: dict) -> str:
        return " + ".join(link(i) for i in [c["id"], *folded.get(c["id"], [])])

    def evidence(c: dict) -> str:
        group = [c] + [x for x in controls if x.get("part_of") == c["id"]]
        refs = [e for x in group for e in x["evidence"] if not e.startswith("pending:")]
        if any(evidence_is_current(r) for r in refs):
            return "yes"
        # Scored on agent versions that have changed since (review 52).
        return "older agent versions only" if refs else "none yet (tests only)"

    def primary(tier: str) -> list[dict]:
        return [c for c in controls if c["tier"] == tier and "part_of" not in c]

    day_one = primary("day_one")
    # Counted as the table counts them: a control with those folded into it.
    missing = [c["id"] for c in day_one if evidence(c) == "none yet (tests only)"]
    older = [c["id"] for c in day_one if evidence(c) == "older agent versions only"]
    lines = [
        "# First deployment",
        "",
        "<!-- Generated from the tiers in controls/controls.yaml by "
        "`uv run python -m hall_monitor.governance.controls`. Don't edit by hand. -->",
        "",
        f"hall-monitor's register has {len(controls)} controls. A first deployment doesn't need "
        f"them all: these {len(day_one)} are the day-one set, what go-live adds, and what to "
        "switch on when the system changes. Each links to its full entry, with its code, tests, "
        "evidence and gaps, in [the register](controls.md).",
        "",
        "## Day one",
        "",
        tiers["day_one"],
        "",
        "| Control | What it stops | Published evidence |",
        "|---|---|---|",
    ]
    for c in day_one:
        lines.append(f"| {ids(c)} {c['name']} | {c['purpose']} | {evidence(c)} |")
    lines += [
        "",
        "**Published evidence missing on day one:** "
        + (
            ", ".join(missing)
            + ": their tests prove the mechanism, but no published run shows it working end to "
            "end yet."
            if missing
            else "none."
        ),
        "",
        "**Published evidence only from older agent versions:** "
        + (
            ", ".join(older)
            + ": the results were scored on agent versions approved before the current ones, "
            "so they show the mechanism on an earlier system."
            if older
            else "none."
        ),
        "",
        "Each control's purpose says what it is for. Where it falls short today is in its gaps, "
        "in the register; read the two together.",
        "",
        "## Before go-live",
        "",
        tiers["go_live"],
        "",
        "| Control | What it stops | Published evidence |",
        "|---|---|---|",
    ]
    for c in primary("go_live"):
        lines.append(f"| {ids(c)} {c['name']} | {c['purpose']} | {evidence(c)} |")
    lines += [
        "",
        "## When triggered",
        "",
        tiers["triggered"],
        "",
        "| When this happens | Switch on |",
        "|---|---|",
    ]
    for c in primary("triggered"):
        lines.append(f"| {c['trigger']} | {ids(c)} {c['name']} |")
    lines += ["", "## Worked examples only", "", tiers["example"], ""]
    for c in primary("example"):
        lines.append(f"- {ids(c)} {c['name']}")
    lines += [
        "",
        "What the register doesn't cover, and why, is listed at the end of "
        "[the register](controls.md).",
        "",
    ]
    return "\n".join(lines)


def render(register: dict, frameworks: dict) -> str:
    nist = frameworks["nist_ai_rmf"]
    finos = frameworks["finos_aigf"]
    controls = register["controls"]
    not_covered = {n["ref"]: n["why"] for n in register["not_covered"]}

    def by(key: str, sub: str | None = None) -> dict[str, list[str]]:
        index: dict[str, list[str]] = {}
        for c in controls:
            values = c[key][sub] if sub else c[key]
            for v in values:
                index.setdefault(v, []).append(c["id"])
        return index

    def links(ids: list[str]) -> str:
        return ", ".join(f"[{i}](#{i.lower()})" for i in ids)

    lines = [
        "# Controls",
        "",
        "<!-- Generated from controls/controls.yaml by "
        "`uv run python -m hall_monitor.governance.controls`. Don't edit by hand. -->",
        "",
        f"Every hall-monitor control, mapped to the {nist['name']} and the "
        f"{finos['name']} ({finos['version']}). Each control names its code, the tests that "
        "prove it and its published evidence; a test fails if any reference goes stale. "
        "Framework identifiers were checked against the sources listed at the end.",
        "",
        "## Summary",
        "",
        "Which controls a first deployment needs, and when to switch on the rest: "
        "[first-deployment.md](first-deployment.md).",
        "",
        "| ID | Control | Status | Tier | NIST AI RMF | FINOS risks | FINOS mitigations |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in controls:
        lines.append(
            f"| [{c['id']}](#{_anchor(c)}) | {c['name']} | {c['status']} "
            f"| {TIER_TITLES[c['tier']]} | {', '.join(c['nist'])} "
            f"| {', '.join(c['finos']['risks'])} | {', '.join(c['finos']['mitigations'])} |"
        )

    lines += ["", "## Controls", ""]
    for c in controls:
        lines += [f"### {c['id']}", "", f"**{c['name']}** ({c['status']})", "", c["what"], ""]
        lines += [f"- **Tier:** {_tier_line(c)}"]
        lines += ["- **Code:** " + "; ".join(_ref(r) for r in c["code"])]
        lines += ["- **Tests:** " + "; ".join(_ref(r) for r in c["tests"])]
        if c["evidence"]:
            lines += ["- **Evidence:** " + "; ".join(_ref(r) for r in c["evidence"])]
        lines += [
            "- **NIST AI RMF:** "
            + "; ".join(f"{n} ({nist['subcategories'][n].split('.')[0]})" for n in c["nist"])
        ]
        lines += [
            "- **FINOS risks:** "
            + "; ".join(f"{r} {finos['risks'][r]}" for r in c["finos"]["risks"])
        ]
        lines += [
            "- **FINOS mitigations:** "
            + "; ".join(f"{m} {finos['mitigations'][m]}" for m in c["finos"]["mitigations"])
        ]
        if c.get("gaps"):
            lines += [f"- **Gaps:** {c['gaps']}"]
        lines.append("")

    nist_index = by("nist")
    lines += ["## NIST AI RMF coverage", "", "| Subcategory | Controls |", "|---|---|"]
    for sub, text in nist["subcategories"].items():
        cell = links(nist_index[sub]) if sub in nist_index else f"Not covered: {not_covered[sub]}"
        lines.append(f"| **{sub}** {text} | {cell} |")

    for kind, title in (("risks", "risks"), ("mitigations", "mitigations")):
        index = by("finos", kind)
        lines += ["", f"## FINOS AIGF {title}", "", "| ID | Title | Controls |", "|---|---|---|"]
        for fid, ftitle in finos[kind].items():
            if fid in index:
                cell = links(index[fid])
            elif fid in not_covered:
                cell = f"Not covered: {not_covered[fid]}"
            else:
                cell = "Not mapped"
            lines.append(f"| {fid} | {ftitle} | {cell} |")

    lines += ["", "## Audit log events", "", "| Event | Evidence for |", "|---|---|"]
    for event, ids in register["audit_events"].items():
        lines.append(f"| `{event}` | {links(ids)} |")

    lines += [
        "",
        "## Sources",
        "",
        f"- {nist['name']}: <{nist['source']}>. {nist['note']}",
        f"- {finos['name']} {finos['version']}: <{finos['source']}>",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    DOC.write_text(render(load_register(), load_frameworks()))
    FIRST_DEPLOYMENT.write_text(render_first_deployment(load_register()))
