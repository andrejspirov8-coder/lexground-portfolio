#!/usr/bin/env python3
"""Check the locked web dependency licenses against the LexGround JS policy.

Policy (ADR-0017):
- Production allows MIT, ISC, BSD-2-Clause, BSD-3-Clause, Apache-2.0 and 0BSD.
  CC-BY-4.0 is allowed only for the ``caniuse-lite`` data package, with
  attribution in ``docs/THIRD_PARTY_NOTICES.md``.
- Development-only allows the production permissive set plus MIT-0 and
  BlueOak-1.0.0; MPL-2.0 is allowed only for ``lightningcss`` and its platform
  packages (``lightningcss-*``).
- Everything else fails closed: GPL/AGPL/LGPL/SSPL/EUPL/BUSL, unknown
  identifiers, ``WITH`` qualifiers, empty values, CC-BY-4.0 on other packages
  and expressions containing any disallowed term.

The live check reads ``pnpm licenses list --json`` and ``--prod``. A
script-generated report pins the reviewed macOS arm64 inventory and workspace
hashes so offline tests can detect lockfile drift without invoking pnpm.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import shlex
import subprocess
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT = ROOT / "evals" / "reports" / "security" / "v0_1_1_js_licenses.json"
SCHEMA_VERSION = "lexground.js_license_report.v1"
REPORT_NAME = "v0_1_1_js_licenses"
WEB_DIR = Path("web")
WEB_PACKAGE = WEB_DIR / "package.json"
WEB_LOCKFILE = WEB_DIR / "pnpm-lock.yaml"
WEB_WORKSPACE = WEB_DIR / "pnpm-workspace.yaml"
TOKEN_PATTERN = re.compile(r"\(|\)|[A-Za-z0-9][A-Za-z0-9.+\-]*|[^\s()]+")

Scope = Literal["production", "development-only"]

PRODUCTION_PERMISSIVE = frozenset(
    {"MIT", "ISC", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "0BSD"}
)
DEV_ONLY_ADDITIONAL = frozenset({"MIT-0", "BlueOak-1.0.0"})
CC_BY_DATA_PACKAGE = "caniuse-lite"
MPL_DEV_PACKAGE = "lightningcss"
DISALLOWED_LICENSES = frozenset(
    {
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "LGPL-2.1-only",
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "SSPL-1.0",
        "EUPL-1.2",
        "BUSL-1.1",
    }
)
KNOWN_LICENSES = (
    PRODUCTION_PERMISSIVE | DEV_ONLY_ADDITIONAL | DISALLOWED_LICENSES | {"CC-BY-4.0", "MPL-2.0"}
)
CANONICAL_LICENSES = {license_id.lower(): license_id for license_id in KNOWN_LICENSES}


class JsLicenseError(Exception):
    """A content-free JS license check or report failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class InventoryEntry:
    name: str
    version: str
    license: str
    scope: Scope

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name,
            "version": self.version,
            "license": self.license,
            "scope": self.scope,
        }


@dataclass(frozen=True)
class InventorySnapshot:
    entries: tuple[InventoryEntry, ...]
    pnpm_version: str
    node_version: str


def _parse_expression(text: str) -> tuple[set[str], str | None]:
    """Parse an SPDX-style expression, rejecting unknown or qualified terms."""
    tokens = TOKEN_PATTERN.findall(text)
    if not tokens:
        return set(), "empty expression"
    ids: set[str] = set()
    expect_term = True
    depth = 0
    for token in tokens:
        if token == "(":
            if not expect_term:
                return ids, "missing operator before '('"
            depth += 1
            continue
        if token == ")":
            if expect_term or depth == 0:
                return ids, "unexpected ')'"
            depth -= 1
            continue
        if token in {"AND", "OR"}:
            if expect_term:
                return ids, f"unexpected operator {token!r}"
            expect_term = True
            continue
        if not expect_term:
            return ids, f"unexpected term {token!r}"
        canonical = CANONICAL_LICENSES.get(token.lower())
        if canonical is None:
            return ids, f"unrecognised license term {token!r}"
        ids.add(canonical)
        expect_term = False
    if expect_term:
        return ids, "missing license term"
    if depth != 0:
        return ids, "unbalanced parentheses"
    return ids, None


def _is_lightningcss_package(name: str) -> bool:
    return name == MPL_DEV_PACKAGE or name.startswith(f"{MPL_DEV_PACKAGE}-")


def evaluate_js_license(name: str, license_text: str, *, production: bool) -> str | None:
    """Return a failure message for a license, or None when acceptable."""
    stripped = license_text.strip()
    if not stripped:
        return f"{name}: unknown license (failing closed)"
    ids, error = _parse_expression(stripped)
    if error is not None:
        return f"{name}: unrecognised license expression ({error}; failing closed)"
    if not ids:
        return f"{name}: no recognised license terms (failing closed)"
    disallowed = sorted(ids & DISALLOWED_LICENSES)
    if disallowed:
        return f"{name}: disallowed copyleft/source-available license ({', '.join(disallowed)})"
    common = set(PRODUCTION_PERMISSIVE)
    if name == CC_BY_DATA_PACKAGE:
        common.add("CC-BY-4.0")
    if production:
        allowed = common
    else:
        allowed = common | set(DEV_ONLY_ADDITIONAL)
        if _is_lightningcss_package(name):
            allowed.add("MPL-2.0")
    unknown = sorted(ids - allowed)
    if not unknown:
        return None
    if "CC-BY-4.0" in unknown:
        return f"{name}: CC-BY-4.0 is allowed only for {CC_BY_DATA_PACKAGE}"
    if "MPL-2.0" in unknown:
        if production:
            return f"{name}: MPL-2.0 is allowed only for dev-only {MPL_DEV_PACKAGE} packages"
        return f"{name}: MPL-2.0 is allowed only for {MPL_DEV_PACKAGE} packages"
    dev_only_in_prod = sorted(ids & DEV_ONLY_ADDITIONAL)
    if production and dev_only_in_prod:
        return (
            f"{name}: development-only license in production scope ({', '.join(dev_only_in_prod)})"
        )
    scope = "production" if production else "development-only"
    return f"{name}: license not allowed in {scope} scope ({', '.join(unknown)})"


def _parse_license_groups(payload: object, label: str) -> dict[tuple[str, str], str]:
    if not isinstance(payload, dict):
        raise JsLicenseError("invalid_inventory", f"pnpm {label} inventory was not a JSON object.")
    groups: dict[tuple[str, str], str] = {}
    for license_id, items in payload.items():
        if not isinstance(license_id, str) or not isinstance(items, list):
            raise JsLicenseError(
                "invalid_inventory", f"pnpm {label} inventory has an invalid license group."
            )
        for item in items:
            if not isinstance(item, dict):
                raise JsLicenseError(
                    "invalid_inventory", f"pnpm {label} inventory has an invalid package entry."
                )
            name = item.get("name")
            versions = item.get("versions")
            item_license = item.get("license")
            if (
                not isinstance(name, str)
                or not name
                or not isinstance(versions, list)
                or not versions
                or not all(isinstance(version, str) and version for version in versions)
                or not isinstance(item_license, str)
                or item_license != license_id
            ):
                raise JsLicenseError(
                    "invalid_inventory", f"pnpm {label} inventory has an invalid package entry."
                )
            for version in versions:
                key = (name, version)
                previous = groups.get(key)
                if previous is not None and previous != license_id:
                    raise JsLicenseError(
                        "invalid_inventory",
                        f"pnpm {label} inventory has conflicting licenses for {name}@{version}.",
                    )
                groups[key] = license_id
    if not groups:
        raise JsLicenseError("invalid_inventory", f"pnpm {label} inventory was empty.")
    return groups


def _run_pnpm_licenses(web: Path, extra_args: Sequence[str], label: str) -> dict[str, Any]:
    command = ["pnpm", "licenses", "list", "--json", *extra_args]
    try:
        result = subprocess.run(
            command,
            cwd=web,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise JsLicenseError("pnpm_unavailable", "Could not run pnpm licenses list.") from exc
    if result.returncode != 0:
        raise JsLicenseError("pnpm_failed", f"pnpm {label} inventory command failed.")
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise JsLicenseError(
            "invalid_inventory", f"pnpm {label} inventory was not valid JSON."
        ) from exc
    if not isinstance(payload, dict):
        raise JsLicenseError("invalid_inventory", f"pnpm {label} inventory was not a JSON object.")
    return payload


def _tool_version(command: Sequence[str], cwd: Path) -> str:
    try:
        result = subprocess.run(
            list(command),
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise JsLicenseError("tool_unavailable", f"Could not run {command[0]}.") from exc
    version = result.stdout.strip()
    if result.returncode != 0 or not version:
        raise JsLicenseError("tool_unavailable", f"Could not determine {command[0]} version.")
    return version


def collect_inventory(root: Path = ROOT) -> InventorySnapshot:
    """Read and classify the current installed pnpm dependency inventory."""
    web = root / WEB_DIR
    if not (web / WEB_LOCKFILE.name).is_file():
        raise JsLicenseError("missing_web_graph", "The web dependency lockfile was not found.")
    all_groups = _parse_license_groups(_run_pnpm_licenses(web, [], "all"), "all")
    prod_groups = _parse_license_groups(
        _run_pnpm_licenses(web, ["--prod"], "production"), "production"
    )
    if not set(prod_groups).issubset(all_groups):
        raise JsLicenseError(
            "inventory_mismatch",
            "Production inventory entries are missing from the full inventory.",
        )
    for key, license_id in prod_groups.items():
        if all_groups[key] != license_id:
            raise JsLicenseError(
                "inventory_mismatch",
                f"Production license differs from full inventory for {key[0]}@{key[1]}.",
            )
    entries: list[InventoryEntry] = []
    for (name, version), license_id in sorted(all_groups.items()):
        scope: Scope = "production" if (name, version) in prod_groups else "development-only"
        entries.append(InventoryEntry(name=name, version=version, license=license_id, scope=scope))
    return InventorySnapshot(
        entries=tuple(entries),
        pnpm_version=_tool_version(["pnpm", "--version"], web),
        node_version=_tool_version(["node", "--version"], web),
    )


def validate_entries(entries: Sequence[InventoryEntry]) -> list[str]:
    failures: list[str] = []
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        key = (entry.name, entry.version)
        if key in seen:
            failures.append(f"{entry.name}@{entry.version}: duplicate inventory entry")
            continue
        seen.add(key)
        failure = evaluate_js_license(
            entry.name,
            entry.license,
            production=entry.scope == "production",
        )
        if failure is not None:
            failures.append(f"{failure} [{entry.version}]")
    return failures


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _input_record(root: Path, relative: Path) -> dict[str, str]:
    path = root / relative
    if not path.is_file():
        raise JsLicenseError(
            "missing_input", f"Required web input is missing: {relative.as_posix()}."
        )
    return {"path": relative.as_posix(), "sha256": _sha256_file(path)}


def _license_counts(entries: Sequence[InventoryEntry]) -> dict[str, int]:
    return dict(sorted(Counter(entry.license for entry in entries).items()))


def policy_summary() -> dict[str, Any]:
    return {
        "production_allowed": sorted(PRODUCTION_PERMISSIVE),
        "production_package_specific": {"CC-BY-4.0": [CC_BY_DATA_PACKAGE]},
        "development_only_additional": sorted(DEV_ONLY_ADDITIONAL),
        "development_only_weak_copyleft": {"MPL-2.0": [MPL_DEV_PACKAGE, f"{MPL_DEV_PACKAGE}-*"]},
        "disallowed": sorted(DISALLOWED_LICENSES),
        "unknown_and_qualified_fail_closed": True,
        "optional_ignored": ["sharp"],
        "policy_reference": "docs/adr/0017-r7-portfolio-release.md",
        "attribution_notice": "docs/THIRD_PARTY_NOTICES.md",
    }


def build_report(
    root: Path,
    snapshot: InventorySnapshot,
    *,
    command: str,
    generated_at: datetime,
) -> dict[str, Any]:
    failures = validate_entries(snapshot.entries)
    if failures:
        raise JsLicenseError("policy_failed", failures[0])
    entries = [entry.to_dict() for entry in snapshot.entries]
    production = [entry for entry in snapshot.entries if entry.scope == "production"]
    development = [entry for entry in snapshot.entries if entry.scope == "development-only"]
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "report": REPORT_NAME,
        "status": "passed",
        "generated_at": generated_at.astimezone(UTC).isoformat(),
        "command": command,
        "reproduce_command": (
            "uv run --offline python tools/check_js_licenses.py --write-report <new-report-path>"
        ),
        "platform": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "tooling": {
            "pnpm_version": snapshot.pnpm_version,
            "node_version": snapshot.node_version,
        },
        "policy": policy_summary(),
        "inputs": {
            "web_package": _input_record(root, WEB_PACKAGE),
            "web_lockfile": _input_record(root, WEB_LOCKFILE),
            "web_workspace": _input_record(root, WEB_WORKSPACE),
        },
        "counts": {
            "unique_packages": len(snapshot.entries),
            "production": len(production),
            "development_only": len(development),
            "by_license": _license_counts(snapshot.entries),
            "production_by_license": _license_counts(production),
            "development_only_by_license": _license_counts(development),
        },
        "entries": entries,
        "errors": [],
    }
    errors = report_errors(report, root=root)
    if errors:
        raise JsLicenseError("report_invalid", errors[0])
    return report


def _mapping(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def report_errors(report: dict[str, Any], *, root: Path | None = None) -> list[str]:
    """Return content-free invariant findings for one JS license report."""
    errors: list[str] = []
    if report.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version is not supported")
    if report.get("report") not in (REPORT_NAME, "r7_js_licenses"):
        errors.append("report name is not supported")
    if report.get("status") != "passed":
        errors.append("report status must be passed")
    if report.get("errors") != []:
        errors.append("report errors must be empty")
    generated_at = report.get("generated_at")
    if not isinstance(generated_at, str):
        errors.append("generated_at is missing")
    else:
        try:
            parsed = datetime.fromisoformat(generated_at)
        except ValueError:
            errors.append("generated_at is not a timestamp")
        else:
            if parsed.tzinfo is None:
                errors.append("generated_at must include a timezone")
    for field in ("command", "reproduce_command"):
        if not isinstance(report.get(field), str) or not report[field]:
            errors.append(f"{field} is missing")
    platform_info = _mapping(report.get("platform"))
    for field in ("system", "machine", "python"):
        if not isinstance(platform_info.get(field), str) or not platform_info[field]:
            errors.append(f"platform.{field} is missing")
    tooling = _mapping(report.get("tooling"))
    for field in ("pnpm_version", "node_version"):
        if not isinstance(tooling.get(field), str) or not tooling[field]:
            errors.append(f"tooling.{field} is missing")
    if report.get("policy") != policy_summary():
        errors.append("policy summary does not match the implemented JS policy")
    inputs = _mapping(report.get("inputs"))
    current_paths = {
        "web_package": WEB_PACKAGE,
        "web_lockfile": WEB_LOCKFILE,
        "web_workspace": WEB_WORKSPACE,
    }
    for key, relative in current_paths.items():
        record = _mapping(inputs.get(key))
        if record.get("path") != relative.as_posix():
            errors.append(f"inputs.{key}.path is invalid")
        if not _is_sha256(record.get("sha256")):
            errors.append(f"inputs.{key}.sha256 is invalid")
        if root is not None and record.get("path") == relative.as_posix():
            path = root / relative
            if not path.is_file():
                errors.append(f"current web input is missing: {relative.as_posix()}")
            elif _sha256_file(path) != record.get("sha256"):
                errors.append(f"current web input hash differs from report: {relative.as_posix()}")

    raw_entries = report.get("entries")
    if not isinstance(raw_entries, list) or not raw_entries:
        errors.append("entries must be a non-empty list")
        return errors
    entries: list[InventoryEntry] = []
    seen: set[tuple[str, str]] = set()
    for item in raw_entries:
        if not isinstance(item, dict):
            errors.append("entries contain a non-object value")
            continue
        name = item.get("name")
        version = item.get("version")
        license_id = item.get("license")
        scope = item.get("scope")
        if (
            not isinstance(name, str)
            or not name
            or not isinstance(version, str)
            or not version
            or not isinstance(license_id, str)
            or not license_id
            or scope not in {"production", "development-only"}
        ):
            errors.append("entries contain an invalid package record")
            continue
        pair = (name, version)
        if pair in seen:
            errors.append(f"duplicate package entry: {name}@{version}")
            continue
        seen.add(pair)
        entry = InventoryEntry(
            name=name,
            version=version,
            license=license_id,
            scope="production" if scope == "production" else "development-only",
        )
        failure = evaluate_js_license(name, license_id, production=entry.scope == "production")
        if failure is not None:
            errors.append(f"policy violation: {failure} [{version}]")
        entries.append(entry)
    if entries != sorted(entries, key=lambda entry: (entry.name, entry.version)):
        errors.append("entries are not sorted by name and version")

    production = [entry for entry in entries if entry.scope == "production"]
    development = [entry for entry in entries if entry.scope == "development-only"]
    expected_counts = {
        "unique_packages": len(entries),
        "production": len(production),
        "development_only": len(development),
        "by_license": _license_counts(entries),
        "production_by_license": _license_counts(production),
        "development_only_by_license": _license_counts(development),
    }
    if report.get("counts") != expected_counts:
        errors.append("counts do not match entries")
    if production == []:
        errors.append("production inventory must not be empty")
    try:
        serialized = json.dumps(report, allow_nan=False)
    except (TypeError, ValueError):
        errors.append("report contains non-JSON values")
    else:
        if not serialized:
            errors.append("report is empty")
    return errors


def validate_report(report: dict[str, Any], *, root: Path | None = None) -> None:
    errors = report_errors(report, root=root)
    if errors:
        raise JsLicenseError("report_invalid", errors[0])


def load_report(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise JsLicenseError(
            "report_unreadable", "The JS license report could not be read."
        ) from exc
    if not isinstance(payload, dict):
        raise JsLicenseError("report_invalid", "The JS license report was not a JSON object.")
    return payload


def write_report(report: dict[str, Any], output: Path) -> str:
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    temporary = output.with_name(output.name + ".tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(output)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _summary(snapshot: InventorySnapshot) -> str:
    production = sum(entry.scope == "production" for entry in snapshot.entries)
    development = len(snapshot.entries) - production
    return (
        f"js license check passed: {len(snapshot.entries)} packages "
        f"({production} production, {development} development-only), all allowed"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--write-report",
        type=Path,
        default=None,
        help="Write a script-generated JS license inventory report.",
    )
    group.add_argument(
        "--verify-report",
        action="store_true",
        help="Verify a checked-in JS license report offline against policy and workspace hashes.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT,
        help="Report to verify (default: %(default)s).",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(arguments)
    if args.verify_report:
        report_path = args.report if args.report.is_absolute() else Path.cwd() / args.report
        try:
            report = load_report(report_path)
            validate_report(report, root=root)
        except JsLicenseError as exc:
            print(f"js license report verification failed: {exc.message}", file=sys.stderr)
            return 1
        counts = report["counts"]
        print(
            "js license report verified: "
            f"{counts['unique_packages']} packages "
            f"({counts['production']} production, {counts['development_only']} development-only)"
        )
        return 0

    try:
        snapshot = collect_inventory(root)
        failures = validate_entries(snapshot.entries)
        if failures:
            print("js license check failed:", file=sys.stderr)
            for failure in failures:
                print(f"  - {failure}", file=sys.stderr)
            return 1
        if args.write_report is None:
            print(_summary(snapshot))
            return 0
        output = (
            args.write_report if args.write_report.is_absolute() else Path.cwd() / args.write_report
        )
        command = f"python tools/check_js_licenses.py {shlex.join(arguments)}"
        report = build_report(
            root,
            snapshot,
            command=command,
            generated_at=datetime.now(UTC),
        )
        report_sha256 = write_report(report, output)
    except JsLicenseError as exc:
        print(f"js license check failed: {exc.message}", file=sys.stderr)
        return 1
    counts = report["counts"]
    try:
        output_name = output.relative_to(root).as_posix()
    except ValueError:
        output_name = str(output)
    print(
        json.dumps(
            {
                "status": "passed",
                "report": REPORT_NAME,
                "output": output_name,
                "report_sha256": report_sha256,
                "counts": counts,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
