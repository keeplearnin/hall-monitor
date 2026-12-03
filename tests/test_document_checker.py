"""The document checker is frozen (architect review, tier 2; ADR 0045): its findings on every
synthetic claim and adversarial case are pinned, so a change to how documents are read fails
here until the golden file is regenerated under a new CHECKER_VERSION and the diff reviewed."""

import ast
import json
from pathlib import Path

import pytest

from hall_monitor.claims import documents
from tests.golden import write_document_findings as golden

ROOT = Path(__file__).resolve().parents[1]


def test_the_checker_s_findings_match_the_pinned_ones():
    pinned = json.loads(golden.GOLDEN.read_text())
    assert pinned["checker_version"] == documents.CHECKER_VERSION
    assert golden.current()["findings"] == pinned["findings"], (
        "the document checker's findings changed: bump documents.CHECKER_VERSION, run "
        "`uv run python -m tests.golden.write_document_findings` and review the diff"
    )


def test_the_writer_refuses_changed_findings_under_the_same_version(tmp_path, monkeypatch):
    stale = tmp_path / "document_findings.json"
    pinned = json.loads(golden.GOLDEN.read_text())
    pinned["findings"]["claim_001"] = ["a finding the checker doesn't make"]
    stale.write_text(json.dumps(pinned))
    monkeypatch.setattr(golden, "GOLDEN", stale)
    assert golden.main() == 1
    assert json.loads(stale.read_text()) == pinned  # unchanged


def test_the_golden_cases_include_findings_and_clean_claims():
    findings = json.loads(golden.GOLDEN.read_text())["findings"]
    assert len(findings) > 36
    assert any(findings.values()) and not all(findings.values())


def test_the_checker_reads_no_routing_or_model_code():
    """It reports what the documents show; deciding stays in routing.py, and no model is
    called."""
    tree = ast.parse((ROOT / "hall_monitor/claims/documents.py").read_text())
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    } | {a.name for node in ast.walk(tree) if isinstance(node, ast.Import) for a in node.names}
    allowed = {
        "__future__",
        "re",
        "datetime",
        "hall_monitor.claims.amounts",
        "hall_monitor.claims.models",
        "hall_monitor.names",
    }
    assert imported <= allowed, imported - allowed


def test_the_routing_rule_uses_the_checker_s_single_entry_point():
    source = (ROOT / "hall_monitor/claims/routing.py").read_text()
    assert "check_documents(" in source
    for piece in ("policy_findings(", "date_findings(", "amount_findings("):
        assert piece not in source


@pytest.mark.parametrize(
    "check", ["names_subject", "date_in_text", "untraced", "amount_in", "policy_numbers_in_text"]
)
def test_disabling_a_check_changes_the_pinned_findings(check, monkeypatch):
    """The golden cases include wrong extractions (another name, a shifted or missing date,
    another policy, an inflated total, a dropped item), so loosening a check shows up here,
    not only in other tests (review 65)."""
    pinned = json.loads(golden.GOLDEN.read_text())["findings"]
    always = {
        "names_subject": lambda *a, **k: True,
        "date_in_text": lambda *a, **k: True,
        "untraced": lambda *a, **k: [],
        "amount_in": lambda *a, **k: True,
        "policy_numbers_in_text": lambda text: ["WTP-ESS-100231"],
    }[check]
    monkeypatch.setattr(documents, check, always)
    assert golden.current()["findings"] != pinned
