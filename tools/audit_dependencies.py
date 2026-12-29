"""Audit locked Python dependencies against OSV using the reviewed uv version."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

UV_VERSION = "0.14.0"
ROOT = Path(__file__).resolve().parents[1]
SCOPES = {"project": [], "pdf-worker": ["--only-group", "pdf-worker"]}


def audit_scope(flags: list[str], env: dict[str, str]) -> dict[str, object]:
    try:
        process = subprocess.run(
            ["uv", "audit", "--locked", "--output-format", "json", *flags],
            capture_output=True,
            timeout=45,
            cwd=ROOT,
            env=env,
            check=False,
        )
        result: dict[str, Any] = json.loads(process.stdout)
        summary = result["summary"]
        counts = {
            key: summary[key] for key in ("audited_packages", "vulnerabilities", "adverse_statuses")
        }
        if any(type(value) is not int or value < 0 for value in counts.values()):
            return {"status": "scanner_failed"}
        if counts["audited_packages"] == 0:
            return {"status": "scanner_failed"}
        if counts["vulnerabilities"] or counts["adverse_statuses"]:
            return {
                "status": "findings",
                **counts,
                "advisories": result["vulnerabilities"],
                "package_statuses": result["adverse_statuses"],
            }
        if process.returncode == 0:
            return {"status": "passed", **counts}
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        pass
    return {"status": "scanner_failed"}


def main() -> int:
    # Ignore ambient UV_* arguments that can change the audit scope or service.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("UV_")}
    try:
        detected = subprocess.check_output(["uv", "--version"], env=env, timeout=5).split()
    except (OSError, subprocess.SubprocessError):
        detected = []
    if detected[:2] != [b"uv", UV_VERSION.encode("ascii")]:
        print(json.dumps({"status": "scanner_failed", "required_uv_version": UV_VERSION}))
        return 2
    scopes = {name: audit_scope(flags, env) for name, flags in SCOPES.items()}
    statuses = {scope["status"] for scope in scopes.values()}
    print(json.dumps({"uv_version": UV_VERSION, "service": "OSV", "scopes": scopes}, indent=2))
    if "scanner_failed" in statuses:
        return 2
    return 1 if "findings" in statuses else 0


if __name__ == "__main__":
    raise SystemExit(main())
