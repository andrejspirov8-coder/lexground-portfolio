"""Build the hash-pinned PDF worker from a minimal local build context."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from lexground.config import Settings
from lexground.pdf_sandbox import (
    LOCK_LABEL,
    SOURCE_LABEL,
    WORKER_FILES,
    docker_command,
    worker_source_hash,
)

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "lexground"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=("linux/arm64", "linux/amd64"))
    args = parser.parse_args()
    settings = Settings()
    with tempfile.TemporaryDirectory(prefix="lexground-pdf-build-") as temp:
        config = Path(temp, "config")
        config.mkdir()
        context = Path(temp, "context")
        (context / "lexground").mkdir(parents=True)
        for name in WORKER_FILES:
            shutil.copyfile(PACKAGE / name, context / "lexground" / name)
        shutil.copyfile(ROOT / "tools" / "pdf-worker.Dockerfile", context / "Dockerfile")
        subprocess.run(
            [
                "uv",
                "export",
                "--locked",
                "--only-group",
                "pdf-worker",
                "--format",
                "requirements-txt",
                "--no-header",
                "--no-annotate",
                "--output-file",
                str(context / "requirements.txt"),
                "--quiet",
            ],
            cwd=ROOT,
            timeout=60,
            check=True,
        )
        lock_hash = hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest()
        image_id_file = Path(temp, "image-id")
        command = [
            *docker_command(settings.pdf_docker_socket, str(config)),
            "build",
            "--iidfile",
            str(image_id_file),
            "--label",
            f"{SOURCE_LABEL}={worker_source_hash(context / 'lexground')}",
            "--label",
            f"{LOCK_LABEL}={lock_hash}",
        ]
        if args.platform:
            command.extend(["--platform", args.platform])
        subprocess.run(
            [*command, str(context)],
            env={"PATH": os.environ["PATH"], "LC_ALL": "C"},
            cwd=config,
            timeout=300,
            check=True,
        )
        print(image_id_file.read_text().strip())


if __name__ == "__main__":
    main()
