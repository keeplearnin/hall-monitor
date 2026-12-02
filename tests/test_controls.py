"""The controls register can't drift from the code, the tests or the frameworks."""

import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from hall_monitor.governance.controls import (
    DOC,
    FIRST_DEPLOYMENT,
    ROOT,
    load_frameworks,
    load_register,
    render,
    render_first_deployment,
)

REGISTER = load_register()
FRAMEWORKS = load_frameworks()
CONTROLS = REGISTER["controls"]
NIST = set(FRAMEWORKS["nist_ai_rmf"]["subcategories"])
RISKS = set(FRAMEWORKS["finos_aigf"]["risks"])
MITIGATIONS = set(FRAMEWORKS["finos_aigf"]["mitigations"])


def _defined(path: Path, symbol: str) -> bool:
    return (
        re.search(rf"^\s*(?:async\s+)?(?:def|class) {re.escape(symbol)}\b", path.read_text(), re.M)
        is not None
    )


def _check_ref(ref: str) -> None:
    path, _, symbol = ref.partition("::")
    file = ROOT / path
    assert file.exists(), f"{path} doesn't exist"
    if symbol:
        assert _defined(file, symbol), f"{symbol} isn't defined in {path}"


def test_control_ids_are_unique_and_ordered():
    ids = [c["id"] for c in CONTROLS]
    assert ids == sorted(set(ids))


@pytest.mark.parametrize("control", CONTROLS, ids=lambda c: c["id"])
def test_every_reference_exists(control):
    for ref in control["code"] + control["tests"]:
        _check_ref(ref)
    for ref in control["evidence"]:
        if not ref.startswith("pending:"):
            _check_ref(ref)


@pytest.mark.parametrize("control", CONTROLS, ids=lambda c: c["id"])
def test_every_control_is_tested_and_mapped(control):
    assert control["tests"], "a control without a test doesn't count"
    assert all(t.startswith("tests/") for t in control["tests"])
    assert control["nist"] and set(control["nist"]) <= NIST
    assert set(control["finos"]["risks"]) <= RISKS
    assert set(control["finos"]["mitigations"]) <= MITIGATIONS
    assert control["finos"]["risks"] or control["finos"]["mitigations"]


def test_every_finos_entry_is_mapped_or_explained():
    mapped = {i for c in CONTROLS for i in c["finos"]["risks"] + c["finos"]["mitigations"]}
    explained = {n["ref"] for n in REGISTER["not_covered"]}
    assert (RISKS | MITIGATIONS) - mapped - explained == set()
    assert not mapped & explained, "an entry is both mapped and listed as not covered"


def test_every_nist_subcategory_is_mapped_or_explained():
    mapped = {n for c in CONTROLS for n in c["nist"]}
    explained = {n["ref"] for n in REGISTER["not_covered"]}
    assert NIST - mapped - explained == set()
    assert explained <= NIST | RISKS | MITIGATIONS


def _audit_events_in_code() -> set[str]:
    """Event names written to the audit log: literal appends (read from the AST) and the
    triage recorder's events."""
    events = set()
    for file in (ROOT / "hall_monitor").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "append"
                and len(node.args) >= 3
                and isinstance(node.args[1], ast.Constant)
                and isinstance(node.args[1].value, str)
            ):
                events.add(node.args[1].value)
    # Recorded events are written by a recorder, one _<event> method each: the shared
    # EventRecorder's and every subclass's (the claims TriageRecorder, and any added later).
    for recorder in _recorders():
        events |= {n[1:] for n in vars(recorder) if n.startswith("_") and not n.startswith("__")}
    return events


def _recorders() -> list[type]:
    """EventRecorder and every class that subclasses it anywhere in the package, found in the
    source so a recorder in a module nothing has imported yet is still read."""
    import importlib

    from hall_monitor.governance.audit import EventRecorder

    for path in sorted((ROOT / "hall_monitor").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ClassDef) and any(
                getattr(base, "id", getattr(base, "attr", None)) == "EventRecorder"
                for base in node.bases
            ):
                importlib.import_module(".".join(path.relative_to(ROOT).with_suffix("").parts))
    found, pending = [], [EventRecorder]
    while pending:
        cls = pending.pop()
        found.append(cls)
        pending.extend(cls.__subclasses__())
    return found


def test_every_recorder_s_events_are_read():
    from hall_monitor.claims.recorder import TriageRecorder

    assert TriageRecorder in _recorders()


def test_audit_events_are_all_mapped():
    mapped = set(REGISTER["audit_events"])
    assert _audit_events_in_code() == mapped
    ids = {c["id"] for c in CONTROLS}
    assert all(set(v) <= ids for v in REGISTER["audit_events"].values())


# --- Tiers: a first deployment, and when to switch on the rest ---------------------------------

TIERS = REGISTER["tiers"]
BY_ID = {c["id"]: c for c in CONTROLS}


def test_the_tiers_are_the_four_described():
    assert list(TIERS) == ["day_one", "go_live", "triggered", "example"]
    assert all(isinstance(t, str) and t.strip() for t in TIERS.values())


@pytest.mark.parametrize("control", CONTROLS, ids=lambda c: c["id"])
def test_every_control_has_a_tier_and_says_why_or_when(control):
    tier = control.get("tier")
    assert tier in TIERS
    if tier in ("day_one", "go_live") and "part_of" not in control:
        assert control.get("purpose", "").strip(), "say what it stops, in a line"
    assert bool(control.get("trigger", "").strip()) == (tier == "triggered")
    if "part_of" in control:
        parent = BY_ID[control["part_of"]]
        assert parent["tier"] == tier and "part_of" not in parent


def test_the_day_one_set_stays_small():
    """The promise to a client: at most ten controls on day one (entries folded into another
    with part_of count with it)."""
    primary = [c for c in CONTROLS if c["tier"] == "day_one" and "part_of" not in c]
    assert 8 <= len(primary) <= 10, [c["id"] for c in primary]


def test_no_worked_example_s_own_control_is_needed_on_day_one():
    examples = {"HM-26", "HM-27", "HM-28", "HM-33"}  # the complaint desk's own
    assert {c["id"] for c in CONTROLS if c["tier"] == "example"} == examples


def test_the_first_deployment_page_is_current_and_names_missing_evidence():
    page = render_first_deployment(REGISTER)
    assert FIRST_DEPLOYMENT.read_text() == page, (
        "docs/first-deployment.md is stale: uv run python -m hall_monitor.governance.controls"
    )
    for c in CONTROLS:
        assert f"[{c['id']}](controls.md#{c['id'].lower()})" in page, c["id"]

    # Each day-one row's evidence, judged independently of the page with the gate's own check.
    import json

    from hall_monitor.evals.gate import stale_agents
    from hall_monitor.registry import load_approvals

    approvals = load_approvals()

    def state(c):
        group = [c] + [x for x in CONTROLS if x.get("part_of") == c["id"]]
        refs = [e for x in group for e in x["evidence"] if not e.startswith("pending:")]
        current = False
        for ref in refs:
            results = ROOT / Path(ref).parent / "results.json"
            if not results.exists() or not stale_agents(json.loads(results.read_text()), approvals):
                current = True
        return "yes" if current else ("older" if refs else "none")

    lines = page.splitlines()
    none_line = next(x for x in lines if x.startswith("**Published evidence missing"))
    older_line = next(x for x in lines if x.startswith("**Published evidence only from older"))
    for c in (c for c in CONTROLS if c["tier"] == "day_one" and "part_of" not in c):
        row = next(x for x in lines if x.startswith(f"| [{c['id']}]"))
        expected = {"yes": "| yes |", "older": "older agent versions only", "none": "none yet"}
        assert expected[state(c)] in row, (c["id"], row)
        assert (c["id"] in none_line) == (state(c) == "none"), c["id"]
        assert (c["id"] in older_line) == (state(c) == "older"), c["id"]


def test_generated_doc_is_current():
    assert DOC.read_text() == render(REGISTER, FRAMEWORKS), (
        "docs/controls.md is stale: uv run python -m hall_monitor.governance.controls"
    )


# HM-11: traces carry metadata only.
def test_traces_never_capture_inputs_or_outputs(monkeypatch):
    import langfuse

    from hall_monitor import tracing

    seen = {}

    def fake_observe(**kwargs):
        seen.update(kwargs)
        return lambda fn: fn

    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk")
    monkeypatch.setenv("HALL_MONITOR_TRACING", "1")
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    monkeypatch.delenv("LANGFUSE_BASE_URL", raising=False)
    monkeypatch.setattr(langfuse, "observe", fake_observe)

    @tracing.observe(name="probe")
    def probe(claim_text):
        return claim_text

    assert probe("medical details") == "medical details"
    assert seen["capture_input"] is False and seen["capture_output"] is False


def test_the_triage_span_wraps_triage():
    """A helper placed between the decorator and triage would take its span (review 6)."""
    from hall_monitor.claims import pipeline

    assert pipeline.triage.__wrapped__.__name__ == "triage"
    assert not hasattr(pipeline._keep_partial, "__wrapped__")


def test_an_exception_never_carries_its_text_into_a_trace(monkeypatch):
    """Langfuse records an exception's message on the span, and pydantic's repeats the model's
    output; the span gets the error type only, and the caller still gets the exception."""
    import langfuse

    from hall_monitor import tracing

    escaped, marked = [], []

    def fake_observe(**kwargs):
        def wrap(fn):
            def traced(*args, **kw):
                try:
                    return fn(*args, **kw)
                except BaseException as exc:
                    escaped.append(str(exc))
                    raise

            return traced

        return wrap

    client = SimpleNamespace(update_current_span=lambda **kw: marked.append(kw))
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk")
    monkeypatch.setenv("HALL_MONITOR_TRACING", "1")
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    monkeypatch.delenv("LANGFUSE_BASE_URL", raising=False)
    monkeypatch.setattr(langfuse, "observe", fake_observe)
    monkeypatch.setattr(langfuse, "get_client", lambda: client)

    @tracing.observe(name="probe")
    def probe():
        raise ValueError("input_value='Jane Doe, DOB 1980-02-03'")

    with pytest.raises(ValueError, match="Jane Doe"):
        probe()
    assert escaped == []
    assert marked == [{"level": "ERROR", "status_message": "ValueError"}]


def test_the_model_cards_are_current_and_every_agent_has_written_limits():
    """docs/model-cards.md is generated from the registry and results; a new agent needs its
    workflow and limits written in hall_monitor/governance/model_cards.py."""
    from hall_monitor.governance import model_cards
    from hall_monitor.registry import DEFAULT_REGISTRY_DIR, NON_MANIFEST_FILES

    ids = {p.stem for p in DEFAULT_REGISTRY_DIR.glob("*.yaml") if p.name not in NON_MANIFEST_FILES}
    assert ids == set(model_cards.LIMITS) == set(model_cards.WORKFLOWS)
    assert model_cards.DOC.read_text() == model_cards.current(), (
        "docs/model-cards.md is stale: uv run python -m hall_monitor.governance.model_cards"
    )
