"""Verify the R5 PDF sandbox on a trusted non-emulated Linux x86-64 runner."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from lexground.config import Settings
from lexground.models import IngestError
from lexground.pdf_sandbox import docker_command

ROOT = Path(__file__).resolve().parents[1]
TEST_MODULE = "tests.test_pdf_sandbox"
TEST_NAME = "test_docker_sandbox_enforces_boundaries_and_recovers"


def verify_test_report(path: Path) -> dict[str, object]:
    """Require the named test to have run and passed exactly once."""
    data = path.read_bytes()
    root = ElementTree.fromstring(data)
    suites = root.findall("testsuite") if root.tag == "testsuites" else [root]
    if len(suites) != 1:
        raise ValueError("Expected one sandbox test suite.")
    suite = suites[0]
    cases = suite.findall("testcase")
    if (
        suite.tag != "testsuite"
        or len(cases) != 1
        or any(
            suite.get(key) != value
            for key, value in {
                "tests": "1",
                "errors": "0",
                "failures": "0",
                "skipped": "0",
            }.items()
        )
        or cases[0].get("classname") != TEST_MODULE
        or cases[0].get("name") != TEST_NAME
        or any(cases[0].find(outcome) is not None for outcome in ("failure", "error", "skipped"))
    ):
        raise ValueError("The native sandbox test did not run and pass exactly once.")
    return {
        "test": f"{TEST_MODULE}.{TEST_NAME}",
        "passed": 1,
        "skipped": 0,
        "junit_sha256": hashlib.sha256(data).hexdigest(),
    }


def _output(command: list[str], env: dict[str, str], timeout: float) -> str:
    return subprocess.check_output(command, cwd=ROOT, env=env, text=True, timeout=timeout)


def main() -> int:
    host = {"system": platform.system(), "architecture": platform.machine()}
    if host["system"] != "Linux" or host["architecture"] != "x86_64":
        print(json.dumps({"status": "unsupported_host", "host": host}))
        return 2

    phase = "docker_check"
    try:
        settings = Settings()
        with tempfile.TemporaryDirectory(prefix="lexground-r5-native-") as workdir:
            docker = docker_command(settings.pdf_docker_socket, workdir)
            docker_env = {"PATH": os.defpath, "LC_ALL": "C", "HOME": workdir}
            engine = json.loads(
                _output([*docker, "info", "--format", "{{json .}}"], docker_env, 10)
            )
            if (
                engine["OSType"] != "linux"
                or engine["Architecture"] not in ("x86_64", "amd64")
                or str(engine["CgroupVersion"]) != "2"
                or not isinstance(engine["ServerVersion"], str)
                or not engine["ServerVersion"]
            ):
                raise ValueError("The local engine must use Linux x86-64 with cgroup v2.")
            docker_version = engine["ServerVersion"]

            phase = "build"
            build = _output(
                [sys.executable, "-m", "tools.build_pdf_sandbox", "--platform", "linux/amd64"],
                os.environ.copy(),
                330,
            )
            image = build.strip().split("\n")[-1]
            if re.fullmatch(r"sha256:[0-9a-f]{64}", image) is None:
                raise ValueError("The build did not return an image ID.")
            env = os.environ | {
                "LEXGROUND_PDF_SANDBOX_MODE": "required",
                "LEXGROUND_PDF_SANDBOX_IMAGE_ID": image,
                "R5_PDF_TEST_IMAGE_ID": image,
                "R5_PDF_TEST_SOCKET": str(settings.pdf_docker_socket),
            }
            phase = "preflight"
            preflight = json.loads(
                _output(
                    [sys.executable, "-m", "lexground", "pdf-sandbox-check"],
                    env,
                    70,
                )
            )
            lock_sha = hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest()
            if (
                preflight["sandbox_ready"] is not True
                or preflight["image_architecture"] != "amd64"
                or preflight["image_id"] != image
                or preflight["image_lock_sha256"] != lock_sha
            ):
                raise ValueError("Preflight did not verify the candidate image and lock.")

            phase = "sandbox_test"
            junit = Path(workdir) / "sandbox.xml"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-m",
                    "e2e",
                    f"tests/test_pdf_sandbox.py::{TEST_NAME}",
                    f"--junitxml={junit}",
                ],
                cwd=ROOT,
                env=env,
                stdout=sys.stderr,
                timeout=90,
                check=True,
            )
            test = verify_test_report(junit)
    except (
        OSError,
        IngestError,
        ValueError,
        KeyError,
        TypeError,
        ElementTree.ParseError,
        subprocess.SubprocessError,
    ):
        print(json.dumps({"status": "failed", "phase": phase, "host": host}))
        return 1

    print(
        json.dumps(
            {
                "status": "passed",
                "host": host,
                "kernel": platform.release(),
                "docker_version": docker_version,
                "preflight": preflight,
                "sandbox_test": test,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
