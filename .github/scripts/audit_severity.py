"""Grades a pip-audit JSON report by advisory severity and fails on high or critical.

pip-audit reports no severity, so each finding is looked up in the OSV database through its GitHub
advisory alias. A finding with no GitHub advisory, or whose lookup fails, counts as high: an
unknown severity must not pass silently.

Usage: python3 -I audit_severity.py <pip-audit JSON> <markdown report to write>
Exits 1 when any finding is high or critical, 0 otherwise. The report lists every finding and is
written only when there are findings.
"""

import json
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

OSV_VULN_URL = "https://api.osv.dev/v1/vulns/"
FAILING_SEVERITIES = {"HIGH", "CRITICAL"}
UNKNOWN_SEVERITY = "UNKNOWN"


@dataclass(frozen=True)
class Finding:
    """One advisory against one locked package."""

    package: str
    version: str
    advisory_id: str
    aliases: tuple[str, ...]
    fix_versions: tuple[str, ...]


def read_findings(report_path: Path) -> list[Finding]:
    """Reads every advisory from a pip-audit JSON report."""
    report = json.loads(report_path.read_text())
    findings = []
    for dependency in report.get("dependencies", []):
        for vuln in dependency.get("vulns", []):
            findings.append(
                Finding(
                    package=dependency["name"],
                    version=dependency["version"],
                    advisory_id=vuln["id"],
                    aliases=tuple(vuln.get("aliases", [])),
                    fix_versions=tuple(vuln.get("fix_versions", [])),
                )
            )
    return findings


def github_advisory_id(finding: Finding) -> str | None:
    """Returns the finding's GitHub advisory ID, the only OSV source that carries a severity grade."""
    for advisory_id in (finding.advisory_id, *finding.aliases):
        if advisory_id.startswith("GHSA-"):
            return advisory_id
    return None


def severity_of(finding: Finding) -> str:
    """Returns LOW, MODERATE, HIGH, CRITICAL or UNKNOWN for the finding."""
    advisory_id = github_advisory_id(finding)
    if advisory_id is None:
        return UNKNOWN_SEVERITY
    try:
        with urllib.request.urlopen(OSV_VULN_URL + advisory_id, timeout=30) as response:
            advisory = json.load(response)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        print(f"::warning::Could not read the severity of {advisory_id}: {error}")
        return UNKNOWN_SEVERITY
    return advisory.get("database_specific", {}).get("severity", UNKNOWN_SEVERITY).upper()


def is_failing(severity: str) -> bool:
    """True for severities that fail the build; unknown counts as failing."""
    return severity in FAILING_SEVERITIES or severity == UNKNOWN_SEVERITY


def main() -> int:
    report_path, markdown_path = Path(sys.argv[1]), Path(sys.argv[2])
    findings = read_findings(report_path)
    if not findings:
        return 0

    rows = ["| Package | Version | Advisory | Severity | Fixed in |", "| --- | --- | --- | --- | --- |"]
    failing = 0
    for finding in findings:
        severity = severity_of(finding)
        if is_failing(severity):
            failing += 1
            print(f"::error::{finding.package} {finding.version}: {finding.advisory_id} is {severity}.")
        else:
            print(f"::warning::{finding.package} {finding.version}: {finding.advisory_id} is {severity}.")
        fixed_in = ", ".join(finding.fix_versions) or "no fix yet"
        rows.append(
            f"| {finding.package} | {finding.version} | {finding.advisory_id} | {severity} | {fixed_in} |"
        )
    markdown_path.write_text("\n".join(rows) + "\n")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
