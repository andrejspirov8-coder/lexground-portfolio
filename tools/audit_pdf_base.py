"""Look up Debian source packages in a locally built worker image using OSV."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from lexground.config import Settings
from lexground.models import IngestError
from lexground.pdf_sandbox import DockerPdfSandbox

OSV_URL = "https://api.osv.dev/v1/querybatch"
BASELINE_SCHEMA = "lexground.accepted_debian_baseline.v1"
INVENTORY = """\
import json
import subprocess
from pathlib import Path

release = dict(line.split("=", 1) for line in Path("/etc/os-release").read_text().splitlines())
assert release["ID"] == "debian"
output = subprocess.check_output(
    ["dpkg-query", "-W", "-f=${source:Package}\\t${source:Version}\\n"], text=True
)
packages = sorted({tuple(line.split("\\t")) for line in output.splitlines()})
print(json.dumps({"debian_version": release["VERSION_ID"].strip('"'), "packages": packages}))
"""


def load_baseline(path: Path) -> tuple[set[tuple[str, str, str]], str]:
    """Load the reviewed accepted-advisory baseline and return its SHA-256."""
    data = path.read_bytes()
    value = json.loads(data)
    if not isinstance(value, dict) or value.get("schema") != BASELINE_SCHEMA:
        raise ValueError("Invalid baseline schema")
    packages = value.get("packages")
    if not isinstance(packages, list) or not packages:
        raise ValueError("Invalid baseline packages")
    accepted: set[tuple[str, str, str]] = set()
    for entry in packages:
        if not isinstance(entry, dict):
            raise ValueError("Invalid baseline entry")
        package = entry.get("package")
        version = entry.get("version")
        advisory_ids = entry.get("advisory_ids")
        if (
            not isinstance(package, str)
            or not package
            or not isinstance(version, str)
            or not version
            or not isinstance(advisory_ids, list)
            or not advisory_ids
        ):
            raise ValueError("Invalid baseline entry")
        for advisory_id in advisory_ids:
            if not isinstance(advisory_id, str) or not advisory_id:
                raise ValueError("Invalid baseline advisory ID")
            key = (package, version, advisory_id)
            if key in accepted:
                raise ValueError("Duplicate baseline entry")
            accepted.add(key)
    return accepted, hashlib.sha256(data).hexdigest()


def filter_new_findings(
    matches: list[dict[str, Any]], accepted: set[tuple[str, str, str]]
) -> tuple[list[dict[str, Any]], int]:
    """Return findings outside the accepted baseline and accepted match count."""
    new_matches: list[dict[str, Any]] = []
    matched_keys: set[tuple[str, str, str]] = set()
    for row in matches:
        package = str(row["package"])
        version = str(row["version"])
        advisory_ids = [str(item) for item in row["advisory_ids"]]
        new_ids: list[str] = []
        for advisory_id in advisory_ids:
            key = (package, version, advisory_id)
            if key in accepted:
                matched_keys.add(key)
            else:
                new_ids.append(advisory_id)
        if new_ids:
            new_matches.append({"package": package, "version": version, "advisory_ids": new_ids})
    return new_matches, len(matched_keys)


def evaluate(
    *,
    matches: list[dict[str, Any]],
    package_count: int,
    ecosystem: str,
    image_id: str | None,
    baseline: set[tuple[str, str, str]] | None,
    baseline_sha256: str | None,
) -> tuple[dict[str, Any], int]:
    """Build the audit result and exit code, applying a baseline when supplied."""
    output: dict[str, Any] = {
        "status": "findings" if matches else "passed",
        "service": "OSV",
        "ecosystem": ecosystem,
        "image_id": image_id,
        "audited_source_packages": package_count,
        "packages_with_advisories": matches,
    }
    exit_code = 1 if matches else 0
    if baseline is not None:
        new_matches, matched = filter_new_findings(matches, baseline)
        if new_matches:
            output["status"] = "findings"
            exit_code = 1
        elif matches:
            output["status"] = "accepted_findings"
            exit_code = 0
        else:
            output["status"] = "passed"
            exit_code = 0
        output["baseline"] = {
            "sha256": baseline_sha256,
            "accepted_advisories": len(baseline),
            "matched_accepted_advisories": matched,
            "resolved_or_stale_accepted_advisories": len(baseline) - matched,
            "new_matches": new_matches,
        }
    return output, exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Accepted Debian advisory baseline JSON.")
    args = parser.parse_args(argv)
    baseline: set[tuple[str, str, str]] | None = None
    baseline_sha256: str | None = None
    if args.baseline is not None:
        try:
            baseline, baseline_sha256 = load_baseline(args.baseline)
        except (OSError, TypeError, ValueError):
            print(json.dumps({"status": "baseline_invalid"}))
            return 2
    try:
        settings = Settings()
        with tempfile.TemporaryDirectory(prefix="lexground-pdf-audit-") as workdir:
            worker = DockerPdfSandbox(settings, workdir, time.monotonic() + 30)
            inventory = json.loads(worker.run(b"", ["-c", INVENTORY]))
        ecosystem = f"Debian:{inventory['debian_version']}"
        packages = inventory["packages"]
        if not packages:
            raise ValueError("Empty base image inventory")
        request = Request(
            OSV_URL,
            data=json.dumps(
                {
                    "queries": [
                        {"package": {"ecosystem": ecosystem, "name": name}, "version": version}
                        for name, version in packages
                    ]
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=20) as response:
            if response.geturl() != OSV_URL:
                raise ValueError("Unexpected advisory service")
            data = json.loads(response.read(4 * 1024**2))["results"]
        if len(data) != len(packages) or any(row.get("next_page_token") for row in data):
            raise ValueError("Incomplete advisory lookup")
        matches = [
            {"package": name, "version": version, "advisory_ids": [v["id"] for v in row["vulns"]]}
            for (name, version), row in zip(packages, data, strict=True)
            if row.get("vulns")
        ]
    except (IngestError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print(json.dumps({"status": "scanner_failed"}))
        return 2

    output, exit_code = evaluate(
        matches=matches,
        package_count=len(packages),
        ecosystem=ecosystem,
        image_id=worker.image,
        baseline=baseline,
        baseline_sha256=baseline_sha256,
    )
    print(json.dumps(output, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
