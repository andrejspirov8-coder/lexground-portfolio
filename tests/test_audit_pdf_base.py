"""Offline tests for the accepted Debian advisory baseline gate."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from tools import audit_pdf_base

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "evals/reports/security/r5_accepted_debian_baseline.json"


def test_repository_baseline_loads_expected_accepted_findings() -> None:
    accepted, digest = audit_pdf_base.load_baseline(BASELINE)
    assert len(accepted) == 99
    assert ("acl", "2.3.2-2", "DEBIAN-CVE-2026-54369") in accepted
    assert len(digest) == 64


def test_local_release_audit_matches_inputs_and_accepted_baseline() -> None:
    raw = (ROOT / "evals/reports/security/v0_1_1_audits.json").read_bytes()
    expected_digest = "1548ab2f39e0e7b1df174781506f162ec970e30f467ab4808e94e77031d28571"
    assert hashlib.sha256(raw).hexdigest() == expected_digest
    evidence = json.loads(raw)
    for name, expected in evidence["input_sha256"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected
    recipe = ROOT / "tools/pdf-worker.Dockerfile"
    assert hashlib.sha256(recipe.read_bytes()).hexdigest() == evidence["dockerfile_sha256"]

    approved, digest = audit_pdf_base.load_baseline(BASELINE)
    audit = evidence["debian"]
    inventory = {(p["package"], p["version"]) for p in evidence["runtime_source_packages"]}
    assert len(inventory) == audit["audited_source_packages"]
    assert all(
        (row["package"], row["version"]) in inventory for row in audit["packages_with_advisories"]
    )
    result, code = audit_pdf_base.evaluate(
        matches=audit["packages_with_advisories"],
        package_count=len(inventory),
        ecosystem=audit["ecosystem"],
        image_id=evidence["sandbox"]["image_id"],
        baseline=approved,
        baseline_sha256=digest,
    )
    assert code == 0
    assert result == audit
    assert audit["baseline"]["new_matches"] == []
    assert evidence["passed"] is True
    assert evidence["exit_codes"] == {"sandbox": 0, "debian": 0, "python": 0, "web": 0}


def test_load_baseline_rejects_invalid_and_duplicate_entries(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"schema": "other"}', encoding="utf-8")
    with pytest.raises(ValueError):
        audit_pdf_base.load_baseline(invalid)

    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text(
        json.dumps(
            {
                "schema": audit_pdf_base.BASELINE_SCHEMA,
                "packages": [{"package": "acl", "version": "1", "advisory_ids": ["A", "A"]}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        audit_pdf_base.load_baseline(duplicate)


def test_evaluate_accepts_only_baseline_findings() -> None:
    matches = [
        {
            "package": "acl",
            "version": "2.3.2-2",
            "advisory_ids": ["DEBIAN-CVE-2026-54369", "DEBIAN-CVE-2026-54370"],
        }
    ]
    baseline = {
        ("acl", "2.3.2-2", "DEBIAN-CVE-2026-54369"),
        ("acl", "2.3.2-2", "DEBIAN-CVE-2026-54370"),
    }
    output, code = audit_pdf_base.evaluate(
        matches=matches,
        package_count=61,
        ecosystem="Debian:13",
        image_id="sha256:" + "a" * 64,
        baseline=baseline,
        baseline_sha256="b" * 64,
    )
    assert code == 0
    assert output["status"] == "accepted_findings"
    baseline_result = output["baseline"]
    assert baseline_result["new_matches"] == []
    assert baseline_result["matched_accepted_advisories"] == 2


def test_evaluate_fails_on_new_advisory_or_scanner_without_baseline() -> None:
    baseline = {("acl", "2.3.2-2", "DEBIAN-CVE-2026-54369")}
    matches = [
        {
            "package": "acl",
            "version": "2.3.2-2",
            "advisory_ids": ["DEBIAN-CVE-2026-54369", "DEBIAN-CVE-2026-99999"],
        }
    ]
    output, code = audit_pdf_base.evaluate(
        matches=matches,
        package_count=61,
        ecosystem="Debian:13",
        image_id="sha256:" + "a" * 64,
        baseline=baseline,
        baseline_sha256="b" * 64,
    )
    assert code == 1
    assert output["status"] == "findings"
    assert output["baseline"]["new_matches"] == [
        {
            "package": "acl",
            "version": "2.3.2-2",
            "advisory_ids": ["DEBIAN-CVE-2026-99999"],
        }
    ]

    unfiltered, unfiltered_code = audit_pdf_base.evaluate(
        matches=matches,
        package_count=61,
        ecosystem="Debian:13",
        image_id=None,
        baseline=None,
        baseline_sha256=None,
    )
    assert unfiltered_code == 1
    assert unfiltered["status"] == "findings"
    assert "baseline" not in unfiltered


def test_evaluate_passes_when_baseline_findings_are_resolved() -> None:
    baseline = {("acl", "2.3.2-2", "DEBIAN-CVE-2026-54369")}
    output, code = audit_pdf_base.evaluate(
        matches=[],
        package_count=61,
        ecosystem="Debian:13",
        image_id="sha256:" + "a" * 64,
        baseline=baseline,
        baseline_sha256="b" * 64,
    )
    assert code == 0
    assert output["status"] == "passed"
    assert output["baseline"]["resolved_or_stale_accepted_advisories"] == 1
