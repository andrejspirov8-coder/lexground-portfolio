"""Exercise the audit gate without using the advisory service."""

from __future__ import annotations

import json
import subprocess

import pytest
from tools.audit_dependencies import audit_scope


@pytest.mark.parametrize(
    ("code", "count", "expected"),
    [(0, 0, "passed"), (1, 1, "findings"), (1, 0, "scanner_failed"), (1, None, "scanner_failed")],
)
def test_audit_outcomes(
    monkeypatch: pytest.MonkeyPatch,
    code: int,
    count: int | None,
    expected: str,
) -> None:
    result = {
        "summary": {"audited_packages": 6, "vulnerabilities": count, "adverse_statuses": 0},
        "vulnerabilities": [],
        "adverse_statuses": [],
    }

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(command, code, stdout=json.dumps(result).encode())

    monkeypatch.setattr(subprocess, "run", run)
    assert audit_scope(["--only-group", "pdf-worker"], {})["status"] == expected
