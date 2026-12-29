"""Fingerprint an explicitly authorized local oMLX model directory without running it."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from lexground.analyze.models import sha256_json

MODEL_FILE_SUFFIXES = {".safetensors", ".json", ".model", ".py", ".jinja"}
ALGORITHM = "sha256_canonical_json_filename_size_digest_map_v1"


def fingerprint(directory: Path, model: str) -> dict[str, object]:
    """Hash local weights, model config, tokenizer and code files by relative name."""
    files: dict[str, dict[str, int | str]] = {}
    for path in sorted(directory.iterdir()):
        if path.suffix not in MODEL_FILE_SUFFIXES or not path.is_file():
            continue
        if path.is_symlink():
            raise ValueError(f"Fingerprint input is a symbolic link: {path.name}")
        before = path.stat()
        with path.open("rb") as model_file:
            digest = hashlib.file_digest(model_file, "sha256").hexdigest()
        after = path.stat()
        if (before.st_size, before.st_mtime_ns, before.st_ino) != (
            after.st_size,
            after.st_mtime_ns,
            after.st_ino,
        ):
            raise ValueError(f"Fingerprint input changed while reading: {path.name}")
        files[path.name] = {"bytes": before.st_size, "sha256": digest}
    if "config.json" not in files or not any(name.endswith(".safetensors") for name in files):
        raise ValueError("Fingerprint input must contain model configuration and weight files")
    return {
        "model": model,
        "algorithm": ALGORITHM,
        "files": files,
        "model_sha256": sha256_json(files),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-directory", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Choose a new manifest path")
    data = fingerprint(args.model_directory, args.model)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2)
        output.write("\n")
    print(data["model_sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
