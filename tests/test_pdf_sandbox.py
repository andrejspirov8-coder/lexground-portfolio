"""Offline and opt-in Docker PDF containment checks."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from pydantic import ValidationError
from tools.audit_pdf_base import INVENTORY

from lexground import pdf_subprocess
from lexground.cli import main
from lexground.config import Settings
from lexground.models import ErrorCode, IngestError
from lexground.pdf_sandbox import OWNER_LABEL, DockerPdfSandbox, docker_command
from lexground.service import LexGroundService

pytestmark = pytest.mark.integration
CORPUS = Path(__file__).resolve().parents[1] / "evals" / "datasets" / "golden"


def _sample() -> Path:
    return sorted(CORPUS.rglob("*.pdf"))[0]


def test_ingestion_stops_when_required_image_is_missing(tmp_path: Path) -> None:
    store = tmp_path / "store"
    service = LexGroundService(Settings(data_dir=store, pdf_sandbox_mode="required"))
    with pytest.raises(IngestError) as failed:
        service.ingest_file(_sample())
    assert failed.value.code is ErrorCode.PDF_SANDBOX_UNAVAILABLE
    assert not store.exists()


@pytest.mark.parametrize(
    "value", ["tcp://localhost:2375", "/tmp/a?context=remote", "relative.sock"]
)
def test_docker_socket_rejects_nonlocal_or_ambiguous_values(value: str) -> None:
    with pytest.raises(ValidationError):
        Settings(pdf_docker_socket=Path(value))


def test_preflight_returns_nonzero_for_process_only_and_unavailable(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert main(["pdf-sandbox-check"]) == 1
    assert json.loads(capsys.readouterr().out) == {"mode": "process-only", "sandbox_ready": False}
    monkeypatch.delenv("LEXGROUND_PDF_SANDBOX_MODE")
    assert Settings().pdf_sandbox_mode == "required"
    assert main(["pdf-sandbox-check"]) == 1
    assert "pdf_sandbox_unavailable" in capsys.readouterr().err


def test_expired_deadline_stops_before_creating_a_container() -> None:
    sandbox = DockerPdfSandbox.__new__(DockerPdfSandbox)
    sandbox.image = "unused"
    sandbox.deadline = time.monotonic() - 1
    with pytest.raises(IngestError) as failed:
        sandbox.run(b"", ["-m", "lexground.pdf_worker", "1"])
    assert failed.value.code is ErrorCode.PARSE_TIMEOUT


@pytest.mark.e2e
def test_docker_sandbox_enforces_boundaries_and_recovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    image = os.environ.get("R5_PDF_TEST_IMAGE_ID")
    if image is None:
        pytest.skip("Set R5_PDF_TEST_IMAGE_ID to run the Docker sandbox test")
    settings = Settings(
        data_dir=tmp_path / "data",
        pdf_sandbox_mode="required",
        pdf_sandbox_image_id=image,
        pdf_docker_socket=Path(os.environ.get("R5_PDF_TEST_SOCKET", "/var/run/docker.sock")),
    )
    sentinel = tmp_path / "synthetic-host-only.txt"
    sentinel.write_text("synthetic host sentinel")
    monkeypatch.setenv("R5_PDF_HOST_SENTINEL", sentinel.read_text())
    probe = (
        "import os,socket,pathlib\n"
        "status = dict(line.split(':', 1) for line in open('/proc/self/status') if ':' in line)\n"
        "assert os.getuid() == 65532 and os.getgid() == 65532\n"
        "assert int(status['CapEff'],16) == 0\n"
        "assert status['Seccomp'].strip() == '2' and status['NoNewPrivs'].strip() == '1'\n"
        "flags = [pathlib.Path('/sys/class/net', name, 'flags').read_text() "
        "for _, name in socket.if_nameindex() if name != 'lo']\n"
        "assert all(int(flag,16) & 1 == 0 for flag in flags)\n"
        "assert len(open('/proc/net/route').read().splitlines()) == 1\n"
        "assert os.statvfs('/').f_flag & os.ST_RDONLY\n"
        f"assert not pathlib.Path({str(sentinel)!r}).exists()\n"
        "assert not pathlib.Path('/var/run/docker.sock').exists()\n"
        "assert 'R5_PDF_HOST_SENTINEL' not in os.environ\n"
        "pathlib.Path('/tmp/probe').write_text('temporary')\n"
        "assert open('/sys/fs/cgroup/memory.max').read().strip() == '536870912'\n"
        "assert open('/sys/fs/cgroup/memory.swap.max').read().strip() == '0'\n"
        "assert open('/sys/fs/cgroup/pids.max').read().strip() == '32'\n"
        "print('isolated')"
    )
    with tempfile.TemporaryDirectory() as workdir:
        sandbox = DockerPdfSandbox(settings, workdir, time.monotonic() + 30)
        assert sandbox.run(b"", ["-c", probe]) == b"isolated\n"
        # Exercise the release scanner's real inventory inside the isolated runtime.
        inventory = json.loads(sandbox.run(b"", ["-c", INVENTORY]))
        sources = {package for package, _ in inventory["packages"]}
        # Exact source set from the runtime libraries and the two inventory utilities.
        assert sources == {
            "base-files",
            "bzip2",
            "dpkg",
            "gcc-14",
            "glibc",
            "libffi",
            "libmd",
            "libselinux",
            "libzstd",
            "pcre2",
            "util-linux",
            "xz-utils",
            "zlib",
        }
        libraries = sandbox.run(
            b"",
            [
                "-c",
                "from pathlib import Path\n"
                "for name in ('libssl.so*', 'libcrypto.so*', 'libsqlite3.so*'):\n"
                "    assert not any(Path('/usr').rglob(name)), name\n"
                "print('checked')",
            ],
        )
        assert libraries == b"checked\n"
        with pytest.raises(IngestError) as oom:
            sandbox.run(b"", ["-c", "blocks = [bytearray(32 * 1024**2) for _ in range(18)]"])
        assert oom.value.code is ErrorCode.PDF_MEMORY_LIMIT
        with pytest.raises(IngestError) as watchdog:
            sandbox.run(
                b"",
                [
                    "-c",
                    (
                        "import signal,time\n"
                        "signal.signal(signal.SIGALRM, signal.SIG_DFL)\n"
                        "signal.setitimer(signal.ITIMER_REAL, 0.1)\n"
                        "time.sleep(20)"
                    ),
                ],
            )
        assert watchdog.value.code is ErrorCode.PARSE_TIMEOUT
        with monkeypatch.context() as scoped:
            scoped.setattr(pdf_subprocess, "OUTPUT_LIMIT_BYTES", 256)
            with pytest.raises(IngestError) as overflow:
                sandbox.run(b"", ["-c", "print('x' * 1024)"])
        assert overflow.value.code is ErrorCode.PDF_OUTPUT_LIMIT
        sandbox.deadline = time.monotonic() + 3
        with pytest.raises(IngestError) as stalled:
            sandbox.run(b"", ["-c", "import time; time.sleep(20)"])
        assert stalled.value.code is ErrorCode.PARSE_TIMEOUT
        active = subprocess.check_output(
            [
                *docker_command(settings.pdf_docker_socket, workdir),
                "container",
                "ls",
                "--all",
                "--quiet",
                "--filter",
                f"label={OWNER_LABEL}",
            ],
            env=sandbox.env,
            timeout=5,
        )
        assert not active.strip()

    malformed = tmp_path / "malformed.pdf"
    malformed.write_bytes(b"%PDF-1.7\nthis is synthetic invalid input")
    service = LexGroundService(settings)
    with pytest.raises(IngestError) as bad_pdf:
        service.ingest_file(malformed)
    assert bad_pdf.value.code is ErrorCode.MALFORMED_PDF
    assert not settings.data_dir.exists()
    assert service.ingest_file(_sample()).page_count == 6
