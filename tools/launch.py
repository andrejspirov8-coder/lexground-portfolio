"""Single local LexGround launcher with cached PDF sandbox image setup."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform as platform_module
import re
import subprocess
import sys
from collections.abc import Callable, MutableMapping, Sequence
from pathlib import Path

from pydantic import ValidationError

from lexground.config import Settings
from lexground.models import ErrorCode, IngestError
from lexground.pdf_sandbox import worker_source_hash

ROOT = Path(__file__).resolve().parents[1]
CACHE_NAME = "lexground-pdf-sandbox.json"
IMAGE_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
_NO_BUILD_COMMANDS = frozenset({"config-check", "--version"})


def cache_path(root: Path) -> Path:
    """Return the gitignored local cache path for the built sandbox image."""
    return root / ".venv" / CACHE_NAME


def sandbox_fingerprint(root: Path, settings: Settings) -> dict[str, str]:
    """Identify the inputs that require a fresh local sandbox image build."""
    package = root / "src" / "lexground"
    return {
        "worker_source": worker_source_hash(package),
        "lock_sha256": hashlib.sha256((root / "uv.lock").read_bytes()).hexdigest(),
        "dockerfile_sha256": hashlib.sha256(
            (root / "tools" / "pdf-worker.Dockerfile").read_bytes()
        ).hexdigest(),
        "docker_socket": str(settings.pdf_docker_socket),
        "platform": f"{platform_module.system().lower()}-{platform_module.machine()}",
    }


def _read_cache(path: Path, fingerprint: dict[str, str]) -> str | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(value, dict) or value.get("fingerprint") != fingerprint:
        return None
    image = value.get("image_id")
    if not isinstance(image, str) or IMAGE_PATTERN.fullmatch(image) is None:
        return None
    return image


def _write_cache(path: Path, fingerprint: dict[str, str], image_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    payload = json.dumps(
        {"fingerprint": fingerprint, "image_id": image_id},
        indent=2,
        sort_keys=True,
    )
    try:
        temporary.write_text(payload + "\n", encoding="utf-8")
        temporary.chmod(0o600)
        temporary.replace(path)
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink()


def _default_builder(settings: Settings, target_platform: str | None) -> str:
    del settings
    command = [sys.executable, "-m", "tools.build_pdf_sandbox"]
    if target_platform is not None:
        command.extend(["--platform", target_platform])
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        timeout=360,
        check=False,
    )
    if result.returncode != 0:
        for stream in (result.stdout, result.stderr):
            if stream:
                print(stream, file=sys.stderr, end="")
        raise subprocess.CalledProcessError(result.returncode, command)
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    for line in lines[:-1]:
        print(line, file=sys.stderr)
    if result.stderr:
        print(result.stderr, file=sys.stderr, end="")
    if not lines:
        raise ValueError("sandbox build produced no image ID")
    return lines[-1].strip()


def configure_sandbox_environment(
    root: Path,
    env: MutableMapping[str, str],
    *,
    build_image: Callable[[Settings, str | None], str] | None = None,
) -> None:
    """Populate the sandbox image ID when required, building and caching once."""
    try:
        settings = Settings()
    except ValidationError:
        return
    if settings.pdf_sandbox_mode == "process-only":
        return
    if settings.pdf_sandbox_image_id is not None:
        env.setdefault("LEXGROUND_PDF_SANDBOX_IMAGE_ID", settings.pdf_sandbox_image_id)
        return

    fingerprint = sandbox_fingerprint(root, settings)
    cache = cache_path(root)
    image = _read_cache(cache, fingerprint)
    if image is None:
        builder: Callable[[Settings, str | None], str] = (
            _default_builder if build_image is None else build_image
        )
        try:
            image = builder(settings, None)
            if not isinstance(image, str) or IMAGE_PATTERN.fullmatch(image) is None:
                raise ValueError("invalid sandbox image ID")
        except (IngestError, OSError, subprocess.SubprocessError, ValueError) as exc:
            raise IngestError(
                ErrorCode.PDF_SANDBOX_UNAVAILABLE,
                "Could not build the local PDF sandbox image.",
            ) from exc
        _write_cache(cache, fingerprint, image)
    env["LEXGROUND_PDF_SANDBOX_IMAGE_ID"] = image


def _should_build_sandbox(args: Sequence[str]) -> bool:
    if not args:
        return False
    if any(argument in {"-h", "--help"} for argument in args):
        return False
    return args[0] not in _NO_BUILD_COMMANDS


def main(argv: Sequence[str] | None = None) -> int:
    """Launch LexGround or the bundled local demo."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    root = ROOT
    os.chdir(root)
    if arguments and arguments[0] == "demo":
        try:
            configure_sandbox_environment(root, os.environ)
        except IngestError as exc:
            print(exc.to_response().model_dump_json(), file=sys.stderr)
            return 1
        from tools.demo import main as demo_main

        return demo_main(arguments[1:], root=root)
    if _should_build_sandbox(arguments):
        try:
            configure_sandbox_environment(root, os.environ)
        except IngestError as exc:
            print(exc.to_response().model_dump_json(), file=sys.stderr)
            return 1
    from lexground.cli import main as cli_main

    return cli_main(arguments)


if __name__ == "__main__":
    raise SystemExit(main())
