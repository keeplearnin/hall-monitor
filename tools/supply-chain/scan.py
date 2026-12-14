"""Dependency scan (Bounded Autonomy Standard A10): fail CI on a known vulnerability in any
locked dependency.

For each lockfile in PROJECTS, exports exactly what is locked (hashes included, every dependency
group) and runs pip-audit on it against the PyPI vulnerability service. A vulnerability fails the
scan unless controls/vulnerability-exceptions.yaml accepts it: by its ID or an alias, for its
package, with a reason, for at most MAX_DAYS. An expired exception fails the scan even while the
vulnerability is still unfixed, so accepting one again is a reviewed change. An exception that
matches nothing is reported for removal.

Runs only in .github/workflows/supply-chain.yml, from the scanner's own locked project
(tools/supply-chain), because pip-audit needs an HTTP client and the product refuses one (HM-25):

    uv run --locked --project tools/supply-chain python tools/supply-chain/scan.py

The pure rules (parse_exceptions, read_findings, evaluate) are tested offline in
tests/test_supply_chain_scan.py.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import NamedTuple

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = (ROOT, ROOT / "tools" / "supply-chain")
EXCEPTIONS = ROOT / "controls" / "vulnerability-exceptions.yaml"
MAX_DAYS = 90
_FIELDS = ("id", "package", "reason", "added", "expires")


class ScanError(Exception):
    """The scan couldn't check everything, so it can't pass."""


class Finding(NamedTuple):
    project: str
    package: str
    version: str
    vuln_id: str
    aliases: tuple[str, ...]
    fix_versions: tuple[str, ...]


@dataclass(frozen=True)
class Accepted:
    vuln_id: str
    package: str
    reason: str
    added: date
    expires: date

    def matches(self, finding: Finding) -> bool:
        return _norm(self.package) == _norm(finding.package) and self.vuln_id in (
            finding.vuln_id,
            *finding.aliases,
        )


def _norm(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def _date(value: object, field: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as err:
        raise ValueError(f"{field} must be a date (YYYY-MM-DD), not {value!r}") from err


def parse_exceptions(data: dict | None) -> list[Accepted]:
    """The accepted vulnerabilities; raises ValueError on an entry that isn't complete."""
    entries = (data or {}).get("exceptions") or []
    parsed = []
    for entry in entries:
        missing = [f for f in _FIELDS if not str(entry.get(f, "")).strip()]
        if missing:
            raise ValueError(f"vulnerability exception {entry.get('id')!r} lacks {missing}")
        added = _date(entry["added"], "added")
        expires = _date(entry["expires"], "expires")
        if not 0 <= (expires - added).days <= MAX_DAYS:
            raise ValueError(
                f"exception {entry['id']} must expire within {MAX_DAYS} days of being added"
            )
        parsed.append(
            Accepted(str(entry["id"]), str(entry["package"]), entry["reason"], added, expires)
        )
    return parsed


_REQUIREMENT = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==\S+(\s*;[^\\\n]*)?", re.MULTILINE)


def without_markers(export: str) -> tuple[str, set[str]]:
    """The exported requirements with their environment markers removed, and every package
    name in them. pip-audit drops a requirement whose marker is false on the machine it runs
    on (a Windows-only package on a Linux runner) without saying so; removing the markers
    audits every package in the lockfile, whichever platform installs it."""
    names = {_norm(m.group(1)) for m in _REQUIREMENT.finditer(export)}
    text = _REQUIREMENT.sub(lambda m: m.group(0).split(";")[0], export)
    return text, names


def read_findings(project: str, report: dict, expected: set[str]) -> list[Finding]:
    """Every vulnerability in pip-audit's JSON report. A ScanError if the report has no
    dependency list, skipped a package, or doesn't cover every expected package."""
    if not isinstance(report.get("dependencies"), list):
        raise ScanError(f"{project}: pip-audit's report has no dependency list")
    audited = {_norm(dep["name"]) for dep in report["dependencies"]}
    missing = {_norm(n) for n in expected} - audited
    if missing:
        raise ScanError(f"{project}: not audited: {', '.join(sorted(missing))}")
    findings = []
    for dep in report["dependencies"]:
        if dep.get("skip_reason"):
            raise ScanError(f"{project}: {dep['name']} wasn't checked: {dep['skip_reason']}")
        for vuln in dep.get("vulns", []):
            findings.append(
                Finding(
                    project=project,
                    package=dep["name"],
                    version=dep["version"],
                    vuln_id=vuln["id"],
                    aliases=tuple(vuln.get("aliases", [])),
                    fix_versions=tuple(vuln.get("fix_versions", [])),
                )
            )
    return findings


def evaluate(
    findings: list[Finding], exceptions: list[Accepted], today: date
) -> tuple[list[str], list[str]]:
    """(failures, warnings). Any failure fails the scan."""
    failures, warnings = [], []
    for exc in exceptions:
        if (exc.expires - today).days > MAX_DAYS:
            failures.append(
                f"exception {exc.vuln_id} ({exc.package}) runs past {MAX_DAYS} days from today "
                f"(added {exc.added}, expires {exc.expires})"
            )
        if today > exc.expires:
            failures.append(
                f"exception {exc.vuln_id} ({exc.package}) expired on {exc.expires}: "
                "fix the dependency or review and renew the exception"
            )
    for finding in findings:
        accepted = [e for e in exceptions if e.matches(finding)]
        if not accepted:
            fix = ", ".join(finding.fix_versions) or "none released"
            failures.append(
                f"{finding.project}: {finding.package} {finding.version} has {finding.vuln_id} "
                f"(aliases {', '.join(finding.aliases) or 'none'}; fixed in {fix})"
            )
    for exc in exceptions:
        if not any(exc.matches(f) for f in findings):
            warnings.append(f"exception {exc.vuln_id} ({exc.package}) matches nothing: remove it")
    return failures, warnings


def _audit(project: Path, workdir: Path) -> tuple[dict, set[str]]:
    exported = workdir / f"{project.name}-export.txt"
    requirements = workdir / f"{project.name}-requirements.txt"
    report = workdir / f"{project.name}-audit.json"
    subprocess.run(
        [
            "uv",
            "export",
            "--quiet",
            "--locked",
            "--all-groups",
            "--all-extras",
            "--no-emit-project",
            "--format",
            "requirements-txt",
            "--project",
            str(project),
            "--output-file",
            str(exported),
        ],
        check=True,
    )
    text, names = without_markers(exported.read_text())
    if not names:
        raise ScanError(f"the export of {project} lists no packages")
    requirements.write_text(text)
    # pip-audit exits 1 when it finds a vulnerability; the JSON report decides, and a missing
    # report means the scan didn't run.
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip_audit",
            "--requirement",
            str(requirements),
            "--require-hashes",
            "--disable-pip",
            "--progress-spinner",
            "off",
            "--format",
            "json",
            "--output",
            str(report),
        ],
        check=False,
    )
    if not report.exists():
        raise ScanError(f"pip-audit wrote no report for {project}")
    return json.loads(report.read_text()), names


def main() -> int:
    exceptions = parse_exceptions(yaml.safe_load(EXCEPTIONS.read_text()))
    findings = []
    with tempfile.TemporaryDirectory() as tmp:
        for project in PROJECTS:
            name = "hall-monitor" if project == ROOT else project.name
            report, names = _audit(project, Path(tmp))
            findings += read_findings(name, report, expected=names)
    failures, warnings = evaluate(findings, exceptions, date.today())
    accepted = [f for f in findings if any(e.matches(f) for e in exceptions)]
    for f in accepted:
        print(f"accepted: {f.project}: {f.package} {f.version} {f.vuln_id}")
    for w in warnings:
        print(f"warning: {w}")
    for f in failures:
        print(f"FAIL: {f}")
    print(
        f"{len(findings)} known vulnerabilities in {len(PROJECTS)} lockfiles: "
        f"{len(accepted)} accepted, {len(failures)} failures"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
