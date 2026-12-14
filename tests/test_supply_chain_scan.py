"""Dependency scan and SBOM (Bounded Autonomy Standard A10): what CI refuses about the
locked dependencies.

tools/supply-chain/scan.py runs pip-audit on every lockfile and fails CI on a known
vulnerability unless controls/vulnerability-exceptions.yaml accepts it, for a reason, for at
most 90 days. These tests pin the rules offline (no scan, no network): the scan itself runs only
in .github/workflows/supply-chain.yml.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCAN = ROOT / "tools" / "supply-chain" / "scan.py"
WORKFLOW = ROOT / ".github" / "workflows" / "supply-chain.yml"
EXCEPTIONS = ROOT / "controls" / "vulnerability-exceptions.yaml"


def _scan():
    spec = importlib.util.spec_from_file_location("supply_chain_scan", SCAN)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


def _finding(scan, vuln="PYSEC-1", aliases=("CVE-1",), package="orjson", fix=()):
    return scan.Finding(
        project="hall-monitor",
        package=package,
        version="1.0",
        vuln_id=vuln,
        aliases=tuple(aliases),
        fix_versions=tuple(fix),
    )


def _exception(scan, vuln="PYSEC-1", added="2026-12-14", expires="2027-01-13", package="orjson"):
    return scan.parse_exceptions(
        {
            "exceptions": [
                {
                    "id": vuln,
                    "package": package,
                    "reason": "No fixed version is released; not called directly.",
                    "added": added,
                    "expires": expires,
                }
            ]
        }
    )


TODAY = date(2026, 12, 20)


def test_a_vulnerability_with_no_exception_fails():
    scan = _scan()
    failures, _ = scan.evaluate([_finding(scan)], [], TODAY)
    assert len(failures) == 1 and "PYSEC-1" in failures[0]


def test_an_exception_accepts_a_vulnerability_by_its_id_or_an_alias():
    scan = _scan()
    for vuln in ("PYSEC-1", "CVE-1"):
        failures, _ = scan.evaluate([_finding(scan)], _exception(scan, vuln=vuln), TODAY)
        assert failures == []


def test_an_exception_for_another_package_accepts_nothing():
    scan = _scan()
    failures, _ = scan.evaluate([_finding(scan)], _exception(scan, package="other"), TODAY)
    assert len(failures) == 1


def test_an_expired_exception_fails_even_while_the_vulnerability_is_unfixed():
    scan = _scan()
    exceptions = _exception(scan, expires="2026-12-19")
    failures, _ = scan.evaluate([_finding(scan)], exceptions, TODAY)
    assert any("expired" in f for f in failures)


def test_an_exception_may_last_ninety_days_at_most():
    scan = _scan()
    with pytest.raises(ValueError, match="90 days"):
        _exception(scan, added="2026-12-14", expires="2027-03-15")


@pytest.mark.parametrize("missing", ["id", "package", "reason", "added", "expires"])
def test_an_exception_missing_a_field_is_refused(missing):
    scan = _scan()
    entry = {
        "id": "PYSEC-1",
        "package": "orjson",
        "reason": "r",
        "added": "2026-12-14",
        "expires": "2027-01-13",
    }
    del entry[missing]
    with pytest.raises(ValueError):
        scan.parse_exceptions({"exceptions": [entry]})


def test_an_exception_nothing_matches_is_reported_for_removal_but_does_not_fail():
    scan = _scan()
    failures, warnings = scan.evaluate([], _exception(scan), TODAY)
    assert failures == [] and any("PYSEC-1" in w for w in warnings)


def test_pip_audit_output_is_read_into_findings():
    scan = _scan()
    report = {
        "dependencies": [
            {"name": "safe", "version": "1.0", "vulns": []},
            {
                "name": "orjson",
                "version": "3.13.0",
                "vulns": [{"id": "PYSEC-1", "aliases": ["CVE-1"], "fix_versions": []}],
            },
        ]
    }
    findings = scan.read_findings("hall-monitor", report, expected={"safe", "orjson"})
    assert findings == [_finding(scan, package="orjson", fix=())._replace(version="3.13.0")]


def test_a_report_pip_audit_could_not_complete_fails():
    """pip-audit lists a package it couldn't check under "skip_reason"; a scan that checked
    nothing must not pass."""
    scan = _scan()
    report = {"dependencies": [{"name": "x", "version": "1", "skip_reason": "not on PyPI"}]}
    with pytest.raises(scan.ScanError):
        scan.read_findings("hall-monitor", report, expected={"x"})


def test_the_committed_exceptions_are_well_formed():
    """Expiry is checked by the scan itself, against the day it runs."""
    scan = _scan()
    exceptions = scan.parse_exceptions(yaml.safe_load(EXCEPTIONS.read_text()))
    assert all(e.reason.strip() for e in exceptions)


def test_the_scan_covers_the_product_and_the_scanner_lockfiles():
    scan = _scan()
    assert {p.resolve() for p in scan.PROJECTS} == {ROOT, (ROOT / "tools" / "supply-chain")}
    assert all((p / "uv.lock").exists() for p in scan.PROJECTS)


def _workflow() -> dict:
    data = yaml.safe_load(WORKFLOW.read_text())
    data["on"] = data.pop(True, data.get("on"))
    return data


def test_the_scan_runs_on_every_pull_request_on_main_and_weekly():
    triggers = _workflow()["on"]
    assert "pull_request" in triggers
    assert triggers["push"]["branches"] == ["main"]
    assert triggers["schedule"]


def test_the_workflow_runs_the_scan_and_publishes_the_sbom():
    job = _workflow()["jobs"]["scan"]
    assert job["name"] == "Dependency scan and SBOM"
    runs = [s.get("run", "") for s in job["steps"]]
    assert any("tools/supply-chain/scan.py" in r for r in runs)
    sbom = [r for r in runs if "--format cyclonedx1.5" in r]
    assert sbom and all("--locked" in r and "--no-dev" in r for r in sbom)
    uploads = [s for s in job["steps"] if s.get("uses", "").startswith("actions/upload-artifact@")]
    assert uploads and uploads[0]["with"]["if-no-files-found"] == "error"


def test_the_scanner_is_not_a_dependency_of_the_product():
    """pip-audit needs an HTTP client; HM-25's no-send check refuses one in pyproject.toml, so
    the scanner has its own locked project, installed only in the scan job."""
    import tomllib

    product = tomllib.loads((ROOT / "pyproject.toml").read_text())
    specs = list(product["project"]["dependencies"])
    for group in product.get("dependency-groups", {}).values():
        specs += group
    assert not any(s.startswith("pip-audit") for s in specs)
    scanner = tomllib.loads((ROOT / "tools" / "supply-chain" / "pyproject.toml").read_text())
    assert any(s.startswith("pip-audit==") for s in scanner["project"]["dependencies"])


def test_an_exception_added_in_the_future_is_refused():
    """Review 75 #1: the 90 days run from the day the scan runs too, so a future `added` date
    can't stretch an exception."""
    scan = _scan()
    exceptions = _exception(scan, added="2027-12-01", expires="2028-02-28")
    failures, _ = scan.evaluate([_finding(scan)], exceptions, TODAY)
    assert any("90 days" in f for f in failures)


def test_a_report_without_dependencies_fails():
    scan = _scan()
    with pytest.raises(scan.ScanError):
        scan.read_findings("hall-monitor", {"deps": []}, expected={"orjson"})


def test_every_exported_package_is_audited():
    """Review 75 #3: pip-audit silently drops a requirement whose marker is false on the
    runner, so the scan checks that the report covers every exported package."""
    scan = _scan()
    report = {"dependencies": [{"name": "orjson", "version": "3.13.0", "vulns": []}]}
    with pytest.raises(scan.ScanError, match="pywin32"):
        scan.read_findings("hall-monitor", report, expected={"orjson", "pywin32"})


def test_environment_markers_are_dropped_so_every_platform_s_packages_are_audited():
    scan = _scan()
    export = (
        "orjson==3.13.0 \\\n    --hash=sha256:aa\n"
        "pywin32==312 ; sys_platform == 'win32' \\\n    --hash=sha256:bb\n"
    )
    text, names = scan.without_markers(export)
    assert ";" not in text and "pywin32==312 \\" in text and "--hash=sha256:bb" in text
    assert names == {"orjson", "pywin32"}


def test_the_scanner_runs_on_the_product_s_python():
    """Review 75 #4: without its own .python-version the scanner took the runner's Python."""
    assert (ROOT / "tools" / "supply-chain" / ".python-version").read_text().strip() == (
        (ROOT / ".python-version").read_text().strip()
    )
