"""Offline tests for the JS dependency license policy, report and notices."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from tools import check_js_licenses as js

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = js.DEFAULT_REPORT
NOTICE_PATH = ROOT / "docs" / "THIRD_PARTY_NOTICES.md"
LICENSE_PATH = ROOT / "LICENSE"
REPORT_SHA256 = "0d8040d3a0ff3f3d85adf095278feacd4de4771ebfb2ecd6b371e5cddbae86bb"
R7_REPORT_SHA256 = "34f59d43b5687a63410141f9af5e98e1f5dc8e060bec7d6d83e355d88a885c0c"


def _report() -> dict[str, Any]:
    return js.load_report(REPORT_PATH)


def _entry(report: dict[str, Any], name: str, version: str) -> dict[str, Any]:
    entries = report["entries"]
    assert isinstance(entries, list)
    for item in entries:
        if isinstance(item, dict) and item.get("name") == name and item.get("version") == version:
            return item
    raise AssertionError(f"missing entry {name}@{version}")


def test_production_permissive_and_reviewed_data_license_allowed() -> None:
    for license_id in (
        "MIT",
        "ISC",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "Apache-2.0",
        "0BSD",
    ):
        assert js.evaluate_js_license("example", license_id, production=True) is None
    assert js.evaluate_js_license("caniuse-lite", "CC-BY-4.0", production=True) is None
    assert js.evaluate_js_license("example", "MIT OR Apache-2.0", production=True) is None
    assert js.evaluate_js_license("example", "(mit AND 0bsd)", production=True) is None


def test_cc_by_is_scoped_to_caniuse_lite() -> None:
    failure = js.evaluate_js_license("other-package", "CC-BY-4.0", production=True)
    assert failure is not None
    assert "caniuse-lite" in failure
    assert js.evaluate_js_license("other-package", "CC-BY-4.0", production=False) is not None
    failure = js.evaluate_js_license("other", "MIT OR CC-BY-4.0", production=True)
    assert failure is not None


def test_dev_only_exceptions_are_scoped_to_development_only() -> None:
    for name, license_id in (
        ("@csstools/color-helpers", "MIT-0"),
        ("graceful-fs", "BlueOak-1.0.0"),
        ("lightningcss", "MPL-2.0"),
        ("lightningcss-darwin-arm64", "MPL-2.0"),
    ):
        assert js.evaluate_js_license(name, license_id, production=False) is None
        failure = js.evaluate_js_license(name, license_id, production=True)
        assert failure is not None, (name, license_id)


def test_mpl_is_scoped_to_lightningcss_packages() -> None:
    assert js.evaluate_js_license("lightningcss", "MPL-2.0", production=False) is None
    assert js.evaluate_js_license("lightningcss-linux-x64-gnu", "MPL-2.0", production=False) is None
    for name in ("lightningcssx", "other-package", "@scope/lightningcss"):
        failure = js.evaluate_js_license(name, "MPL-2.0", production=False)
        assert failure is not None, name
        assert "lightningcss" in failure
    failure = js.evaluate_js_license("other-package", "MIT OR MPL-2.0", production=False)
    assert failure is not None
    failure = js.evaluate_js_license("lightningcss", "MIT OR MPL-2.0", production=True)
    assert failure is not None


def test_copyleft_unknown_qualified_and_malformed_licenses_fail_closed() -> None:
    for license_id in (
        "GPL-2.0-only",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "AGPL-3.0-only",
        "LGPL-2.1-only",
        "LGPL-3.0-or-later",
        "SSPL-1.0",
        "EUPL-1.2",
        "BUSL-1.1",
        "LicenseRef-Proprietary",
        "Proprietary",
        "MIT License",
        "",
        "   ",
        "MIT WITH LLVM-exception",
        "Apache-2.0 WITH Commons-Clause",
        "MIT AND",
        "MIT OR",
        "MIT (Apache-2.0)",
        "(MIT",
        "MIT)",
        "MIT AND LicenseRef-Proprietary",
    ):
        failure = js.evaluate_js_license("example", license_id, production=True)
        assert failure is not None, license_id
        failure = js.evaluate_js_license("example", license_id, production=False)
        assert failure is not None, license_id
    failure = js.evaluate_js_license("example", "MIT AND GPL-3.0-only", production=True)
    assert failure is not None
    assert "disallowed" in failure


def test_original_inventory_is_preserved() -> None:
    original = REPORT_PATH.with_name("r7_js_licenses.json")
    assert hashlib.sha256(original.read_bytes()).hexdigest() == R7_REPORT_SHA256
    assert js.report_errors(js.load_report(original)) == []


def test_report_is_frozen_and_matches_current_workspace() -> None:
    data = REPORT_PATH.read_bytes()
    assert hashlib.sha256(data).hexdigest() == REPORT_SHA256
    report = json.loads(data)
    assert isinstance(report, dict)
    assert js.report_errors(report, root=ROOT) == []
    js.validate_report(report, root=ROOT)


def test_report_records_expected_inventory_counts_and_exceptions() -> None:
    report = _report()
    assert report["schema_version"] == js.SCHEMA_VERSION
    assert report["status"] == "passed"
    assert report["tooling"] == {"pnpm_version": "11.28.9", "node_version": "v26.13.1"}
    assert report["counts"] == {
        "unique_packages": 140,
        "production": 15,
        "development_only": 125,
        "by_license": {
            "0BSD": 1,
            "Apache-2.0": 6,
            "BSD-2-Clause": 2,
            "BSD-3-Clause": 2,
            "BlueOak-1.0.0": 1,
            "CC-BY-4.0": 1,
            "ISC": 4,
            "MIT": 120,
            "MIT-0": 1,
            "MPL-2.0": 2,
        },
        "production_by_license": {
            "0BSD": 1,
            "Apache-2.0": 1,
            "BSD-3-Clause": 1,
            "CC-BY-4.0": 1,
            "ISC": 1,
            "MIT": 10,
        },
        "development_only_by_license": {
            "Apache-2.0": 5,
            "BSD-2-Clause": 2,
            "BSD-3-Clause": 1,
            "BlueOak-1.0.0": 1,
            "ISC": 3,
            "MIT": 110,
            "MIT-0": 1,
            "MPL-2.0": 2,
        },
    }
    assert _entry(report, "caniuse-lite", "1.0.30001835")["scope"] == "production"
    assert _entry(report, "caniuse-lite", "1.0.30001835")["license"] == "CC-BY-4.0"
    assert _entry(report, "lightningcss", "1.33.0")["scope"] == "development-only"
    assert _entry(report, "lightningcss-darwin-arm64", "1.33.0")["scope"] == "development-only"
    assert _entry(report, "@csstools/color-helpers", "5.1.0")["license"] == "MIT-0"
    assert _entry(report, "graceful-fs", "4.2.12")["license"] == "BlueOak-1.0.0"
    entries = report["entries"]
    assert isinstance(entries, list)
    assert not any(isinstance(item, dict) and item.get("name") == "sharp" for item in entries)


def test_report_tampering_and_policy_violations_are_rejected(tmp_path: Path) -> None:
    base = _report()

    bad_count = copy.deepcopy(base)
    bad_count["counts"]["production"] = 14
    assert js.report_errors(bad_count) != []

    changed_license = copy.deepcopy(base)
    _entry(changed_license, "caniuse-lite", "1.0.30001835")["license"] = "MIT"
    assert js.report_errors(changed_license) != []

    scope_escape = copy.deepcopy(base)
    _entry(scope_escape, "graceful-fs", "4.2.12")["scope"] = "production"
    errors = js.report_errors(scope_escape)
    assert any("development-only" in error for error in errors)

    duplicate = copy.deepcopy(base)
    entries = duplicate["entries"]
    assert isinstance(entries, list)
    entries.append(copy.deepcopy(entries[0]))
    assert js.report_errors(duplicate) != []

    unsorted = copy.deepcopy(base)
    entries = unsorted["entries"]
    assert isinstance(entries, list)
    entries.reverse()
    assert js.report_errors(unsorted) != []

    bad_policy = copy.deepcopy(base)
    bad_policy["policy"]["production_allowed"] = ["MIT"]
    assert js.report_errors(bad_policy) != []

    lock_drift = copy.deepcopy(base)
    lock_drift["inputs"]["web_lockfile"]["sha256"] = "0" * 64
    errors = js.report_errors(lock_drift, root=ROOT)
    assert any("web input hash differs" in error for error in errors)

    with pytest.raises(js.JsLicenseError):
        js.validate_report(lock_drift, root=ROOT)

    tampered_path = tmp_path / "tampered.json"
    js.write_report(lock_drift, tampered_path)
    assert js.main(["--verify-report", "--report", str(tampered_path)], root=ROOT) == 1


def test_verify_report_cli_validates_checked_in_report(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert js.main(["--verify-report"], root=ROOT) == 0
    output = capsys.readouterr().out
    assert "140 packages" in output
    assert "15 production" in output
    assert "125 development-only" in output

    missing = ROOT / "does-not-exist.json"
    assert js.main(["--verify-report", "--report", str(missing)], root=ROOT) == 1


def test_parse_license_groups_rejects_invalid_and_conflicting_payloads() -> None:
    valid = js._parse_license_groups(
        {"MIT": [{"name": "a", "versions": ["1.0.0"], "license": "MIT"}]},
        "all",
    )
    assert valid == {("a", "1.0.0"): "MIT"}
    bad_payloads: list[object] = [
        [],
        {"MIT": "a"},
        {"MIT": ["a"]},
        {"MIT": [{"name": "a", "versions": [], "license": "MIT"}]},
        {"MIT": [{"name": "a", "versions": ["1.0.0"], "license": "ISC"}]},
        {"MIT": [{"name": "", "versions": ["1.0.0"], "license": "MIT"}]},
        {},
    ]
    for payload in bad_payloads:
        with pytest.raises(js.JsLicenseError):
            js._parse_license_groups(payload, "all")
    with pytest.raises(js.JsLicenseError):
        js._parse_license_groups(
            {
                "MIT": [{"name": "a", "versions": ["1.0.0"], "license": "MIT"}],
                "ISC": [{"name": "a", "versions": ["1.0.0"], "license": "ISC"}],
            },
            "all",
        )


def test_collect_inventory_classifies_scope_and_rejects_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
    all_payload: dict[str, Any] = {
        "MIT": [
            {"name": "pkg-a", "versions": ["1.0.0"], "license": "MIT"},
            {"name": "pkg-b", "versions": ["2.0.0"], "license": "MIT"},
        ]
    }
    prod_payload: dict[str, Any] = {
        "MIT": [{"name": "pkg-a", "versions": ["1.0.0"], "license": "MIT"}]
    }

    def fake_licenses(web: Path, extra_args: list[str], label: str) -> dict[str, Any]:
        assert web == tmp_path / "web"
        if list(extra_args) == ["--prod"]:
            return prod_payload
        assert list(extra_args) == []
        return all_payload

    def fake_version(command: list[str], cwd: Path) -> str:
        return "test-version"

    monkeypatch.setattr(js, "_run_pnpm_licenses", fake_licenses)
    monkeypatch.setattr(js, "_tool_version", fake_version)
    snapshot = js.collect_inventory(tmp_path)
    assert snapshot.pnpm_version == "test-version"
    assert snapshot.node_version == "test-version"
    assert [(entry.name, entry.scope) for entry in snapshot.entries] == [
        ("pkg-a", "production"),
        ("pkg-b", "development-only"),
    ]
    assert js.validate_entries(snapshot.entries) == []

    prod_payload["MIT"][0]["license"] = "ISC"
    with pytest.raises(js.JsLicenseError):
        js.collect_inventory(tmp_path)


def test_notice_and_mit_license_cover_project_and_dependencies() -> None:
    license_text = LICENSE_PATH.read_text(encoding="utf-8")
    assert license_text.startswith("MIT License\n")
    assert "Copyright (c) 2026 LexGround contributors" in license_text
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'license = "MIT"' in pyproject
    assert 'license-files = ["LICENSE"]' in pyproject

    notice = NOTICE_PATH.read_text(encoding="utf-8")
    flat_notice = " ".join(notice.split())
    assert "MIT License" in flat_notice
    assert "2026 LexGround contributors" in flat_notice
    assert "CC BY 4.0" in notice
    assert "Ben Briggs" in notice
    assert "Can I Use" in notice
    assert "https://creativecommons.org/licenses/by/4.0/" in notice
    assert "MPL-2.0" in notice
    assert "lightningcss" in notice
    assert "evals/reports/security/v0_1_1_js_licenses.json" in flat_notice
    report = _report()
    entries = report["entries"]
    assert isinstance(entries, list)
    production = 0
    for item in entries:
        assert isinstance(item, dict)
        if item["scope"] != "production":
            continue
        production += 1
        name = item["name"]
        version = item["version"]
        license_id = item["license"]
        assert f"`{name}`" in notice, name
        assert version in notice, (name, version)
        assert license_id in notice, (name, license_id)
    assert production == 15
    for name, version, license_id in (
        ("@csstools/color-helpers", "5.1.0", "MIT-0"),
        ("graceful-fs", "4.2.12", "BlueOak-1.0.0"),
        ("lightningcss", "1.33.0", "MPL-2.0"),
        ("lightningcss-darwin-arm64", "1.33.0", "MPL-2.0"),
    ):
        assert f"`{name}`" in notice, name
        assert version in notice, (name, version)
        assert license_id in notice, (name, license_id)
