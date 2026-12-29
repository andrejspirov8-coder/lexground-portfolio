"""Verify that the native gate rejects a skipped test or an unsupported host."""

from __future__ import annotations

import json
import platform
from pathlib import Path

import pytest
from tools import verify_r5_native_linux as native


@pytest.mark.parametrize(
    ("name", "outcome", "skipped", "passes"),
    [
        (native.TEST_NAME, "", "0", True),
        (native.TEST_NAME, "<skipped/>", "1", False),
        (native.TEST_NAME, "<skipped/>", "0", False),
        ("unexpected_test", "", "0", False),
    ],
)
def test_native_gate_requires_one_executed_pass(
    tmp_path: Path,
    name: str,
    outcome: str,
    skipped: str,
    passes: bool,
) -> None:
    report = tmp_path / "sandbox.xml"
    report.write_text(
        f'<testsuites><testsuite tests="1" failures="0" errors="0" skipped="{skipped}">'
        f'<testcase classname="{native.TEST_MODULE}" name="{name}">{outcome}</testcase>'
        "</testsuite></testsuites>",
        encoding="utf-8",
    )
    if passes:
        assert native.verify_test_report(report)["passed"] == 1
    else:
        with pytest.raises(ValueError):
            native.verify_test_report(report)


@pytest.mark.parametrize(("system", "architecture"), [("Darwin", "arm64"), ("Linux", "aarch64")])
def test_native_gate_rejects_non_linux_x86_host(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    system: str,
    architecture: str,
) -> None:
    monkeypatch.setattr(platform, "system", lambda: system)
    monkeypatch.setattr(platform, "machine", lambda: architecture)
    assert native.main() == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "unsupported_host",
        "host": {"system": system, "architecture": architecture},
    }
