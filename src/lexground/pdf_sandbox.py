"""Run the PDF worker in an explicitly configured local Docker sandbox."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from lexground.config import Settings
from lexground.models import ErrorCode, IngestError
from lexground.pdf import ParsedPdf
from lexground.pdf_subprocess import _collect, _timeout, _worker_failed, decode_worker_response

WORKER_FILES = ("__init__.py", "models.py", "pdf.py", "pdf_worker.py")
MEMORY_BYTES = 512 * 1024**2
PIDS_LIMIT = 32
TMPFS = "rw,noexec,nosuid,nodev,size=16m,mode=1777"
USER = "65532:65532"
SOURCE_LABEL = "org.lexground.pdf-worker.source"
LOCK_LABEL = "org.lexground.pdf-worker.lock"
OWNER_LABEL = "org.lexground.pdf-worker.run"


def worker_source_hash(package: Path) -> str:
    digest = hashlib.sha256()
    for name in WORKER_FILES:
        digest.update(name.encode("ascii") + b"\0")
        digest.update(hashlib.sha256((package / name).read_bytes()).digest())
    return digest.hexdigest()


def _unavailable() -> IngestError:
    return IngestError(
        ErrorCode.PDF_SANDBOX_UNAVAILABLE,
        "PDF sandbox unavailable. Check the local Docker engine and parser image.",
    )


def docker_command(socket: Path, workdir: str) -> list[str]:
    binary = shutil.which("docker")
    if binary is None or not socket.is_socket():
        raise _unavailable()
    return [str(Path(binary).resolve()), "--config", workdir, "--host", f"unix://{socket}"]


class DockerPdfSandbox:
    def __init__(self, settings: Settings, workdir: str, deadline: float) -> None:
        self.deadline = deadline
        self.workdir = workdir
        self.image = settings.pdf_sandbox_image_id
        if self.image is None:
            raise _unavailable()
        self.command = docker_command(settings.pdf_docker_socket, workdir)
        self.env = {"PATH": os.defpath, "LC_ALL": "C", "HOME": workdir}
        engine = self._json("info", "--format", "{{json .}}")
        if (
            engine.get("OSType") != "linux"
            or engine.get("MemoryLimit") is not True
            or engine.get("SwapLimit") is not True
            or "name=seccomp,profile=builtin" not in (engine.get("SecurityOptions") or [])
        ):
            raise _unavailable()
        image = self._json("image", "inspect", "--format", "{{json .}}", self.image)
        labels = image.get("Config", {}).get("Labels") or {}
        self.lock_hash = labels.get(LOCK_LABEL)
        self.architecture = image.get("Architecture")
        if (
            image.get("Id") != self.image
            or image.get("Os") != "linux"
            or labels.get(SOURCE_LABEL) != worker_source_hash(Path(__file__).parent)
            or not isinstance(self.lock_hash, str)
            or len(self.lock_hash) != 64
            or any(ch not in "0123456789abcdef" for ch in self.lock_hash)
        ):
            raise _unavailable()

    def _time_left(self) -> float:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise _timeout()
        return remaining

    def _control(self, *args: str, timeout: float | None = None) -> bytes:
        try:
            result = subprocess.run(
                [*self.command, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=self.env,
                cwd=self.workdir,
                timeout=self._time_left() if timeout is None else timeout,
                check=True,
            )
        except subprocess.TimeoutExpired as exc:
            raise _timeout() from exc
        except (OSError, subprocess.CalledProcessError) as exc:
            raise _unavailable() from exc
        return result.stdout

    def _json(self, *args: str) -> dict[str, Any]:
        try:
            value = json.loads(self._control(*args))
        except (ValueError, UnicodeError) as exc:
            raise _unavailable() from exc
        if not isinstance(value, dict):
            raise _unavailable()
        return value

    def _inspect(self, name: str) -> dict[str, Any]:
        return self._json("container", "inspect", "--format", "{{json .}}", name)

    def _remove(self, name: str, *, create_uncertain: bool) -> None:
        try:
            self._control("container", "rm", "--force", name, timeout=3)
        except IngestError:
            try:
                remaining = self._control(
                    "container",
                    "ls",
                    "--all",
                    "--quiet",
                    "--filter",
                    f"name=^/{name}$",
                    timeout=2,
                )
                if not remaining.strip() and not create_uncertain:
                    return
            except IngestError:
                pass
            raise IngestError(
                ErrorCode.PDF_SANDBOX_CLEANUP_FAILED,
                "PDF sandbox cleanup could not be confirmed.",
            ) from None

    def run(self, data: bytes, arguments: list[str]) -> bytes:
        name = f"lexground-pdf-{uuid4().hex}"
        assert self.image is not None
        create_timeout = self._time_left()
        create_uncertain = True
        try:
            self._control(
                "container",
                "create",
                "--name",
                name,
                "--label",
                f"{OWNER_LABEL}={name}",
                "--pull=never",
                "--interactive",
                "--network=none",
                "--read-only",
                "--init",
                "--user",
                USER,
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--memory",
                str(MEMORY_BYTES),
                "--memory-swap",
                str(MEMORY_BYTES),
                "--pids-limit",
                str(PIDS_LIMIT),
                "--tmpfs",
                f"/tmp:{TMPFS}",
                "--ipc=private",
                "--cgroupns=private",
                "--restart=no",
                "--no-healthcheck",
                "--log-driver=none",
                "--entrypoint=python",
                self.image,
                "-I",
                "-B",
                *arguments,
                timeout=create_timeout,
            )
            create_uncertain = False
            state = self._inspect(name)
            host = state["HostConfig"]
            if (
                state["Image"] != self.image
                or state["Config"]["User"] != USER
                or state["Config"]["Labels"].get(OWNER_LABEL) != name
                or state["Mounts"]
                or host["Privileged"]
                or host["Init"] is not True
                or host["NetworkMode"] != "none"
                or host["LogConfig"]["Type"] != "none"
                or host["ReadonlyRootfs"] is not True
                or host["CapDrop"] != ["ALL"]
                or host["CapAdd"]
                or not set(host["SecurityOpt"])
                <= {
                    "no-new-privileges",
                    "no-new-privileges:true",
                }
                or not host["SecurityOpt"]
                or host["Memory"] != MEMORY_BYTES
                or host["MemorySwap"] != MEMORY_BYTES
                or host["PidsLimit"] != PIDS_LIMIT
                or host["Tmpfs"] != {"/tmp": TMPFS}
                or host["CgroupnsMode"] != "private"
                or host["IpcMode"] != "private"
            ):
                raise _unavailable()
            self._time_left()
            with tempfile.TemporaryFile(dir=self.workdir) as source:
                source.write(data)
                source.seek(0)
                with subprocess.Popen(
                    [*self.command, "container", "start", "--attach", "--interactive", name],
                    stdin=source,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env=self.env,
                    cwd=self.workdir,
                    close_fds=True,
                ) as process:
                    try:
                        output = _collect(process, self.deadline, check_exit=False)
                    finally:
                        if process.returncode is None:
                            process.kill()
                            process.wait()
            status = self._inspect(name)["State"]
            if status["OOMKilled"]:
                raise IngestError(
                    ErrorCode.PDF_MEMORY_LIMIT, "PDF parser exceeded its memory limit."
                )
            if status["ExitCode"] == 128 + signal.SIGALRM:
                raise _timeout()
            if status["Status"] != "exited" or status["ExitCode"] != 0 or process.returncode != 0:
                raise _worker_failed()
            return output
        except (KeyError, TypeError, OSError) as exc:
            raise _unavailable() from exc
        except IngestError as exc:
            if isinstance(exc.__cause__, (subprocess.CalledProcessError, OSError)):
                create_uncertain = False
            raise
        finally:
            self._remove(name, create_uncertain=create_uncertain)


@contextmanager
def _sandbox(settings: Settings) -> Iterator[DockerPdfSandbox]:
    try:
        with tempfile.TemporaryDirectory(prefix="lexground-pdf-docker-") as workdir:
            yield DockerPdfSandbox(
                settings,
                workdir,
                time.monotonic() + settings.pdf_parse_timeout_seconds,
            )
    except OSError as exc:
        raise _unavailable() from exc


def parse_in_sandbox(
    data: bytes,
    *,
    settings: Settings,
) -> ParsedPdf:
    with _sandbox(settings) as sandbox:
        output = sandbox.run(
            data,
            [
                "-m",
                "lexground.pdf_worker",
                str(settings.max_pdf_pages),
                str(settings.pdf_parse_timeout_seconds),
            ],
        )
    return decode_worker_response(output, settings.max_pdf_pages)


def check_sandbox(settings: Settings) -> dict[str, object]:
    if settings.pdf_sandbox_mode == "process-only":
        return {"mode": "process-only", "sandbox_ready": False}
    with _sandbox(settings) as sandbox:
        output = sandbox.run(
            b"%PDF-1.7\n",
            ["-m", "lexground.pdf_worker", "1", str(settings.pdf_parse_timeout_seconds)],
        )
        try:
            decode_worker_response(output, 1)
        except IngestError as exc:
            if exc.code is not ErrorCode.MALFORMED_PDF:
                raise _unavailable() from exc
        else:
            raise _unavailable()
        return {
            "mode": "required",
            "sandbox_ready": True,
            "backend": "docker",
            "image_id": sandbox.image,
            "image_architecture": sandbox.architecture,
            "image_lock_sha256": sandbox.lock_hash,
            "memory_bytes": MEMORY_BYTES,
            "swap_bytes": 0,
            "pids_limit": PIDS_LIMIT,
            "read_only": True,
            "network": "none",
        }
