"""Bound PDFium work in a disposable local process before storage."""

from __future__ import annotations

import contextlib
import os
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from lexground.models import ErrorCode, IngestError, ParserInfo
from lexground.pdf import ParsedPdf

OUTPUT_LIMIT_BYTES = 8 * 1024**2
_READ_BYTES = 64 * 1024

_PARSER_ERRORS = {
    ErrorCode.MALFORMED_PDF: "PDF could not be parsed.",
    ErrorCode.UNSUPPORTED_ENCRYPTED: "Encrypted PDFs are not supported.",
    ErrorCode.TOO_MANY_PAGES: "PDF exceeds the configured page limit.",
    ErrorCode.NO_EXTRACTABLE_TEXT: "PDF does not contain extractable text.",
}


class _ParsedResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["parsed"]
    page_texts: list[str]
    metadata: dict[str, str]
    parser: ParserInfo


class _ParserError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["error"]
    code: ErrorCode


_RESPONSE = TypeAdapter(Annotated[_ParsedResponse | _ParserError, Field(discriminator="status")])


def _worker_command(max_pages: int) -> list[str]:
    return [sys.executable, "-I", "-m", "lexground.pdf_worker", str(max_pages)]


def _worker_failed() -> IngestError:
    return IngestError(
        ErrorCode.PARSE_WORKER_FAILED, "PDF parser worker did not complete successfully."
    )


def _timeout() -> IngestError:
    return IngestError(ErrorCode.PARSE_TIMEOUT, "PDF parsing exceeded the configured time limit.")


def _collect(
    process: subprocess.Popen[bytes], deadline: float, *, check_exit: bool = True
) -> bytes:
    assert process.stdout is not None
    data = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise _timeout()
            if time.monotonic() >= deadline:
                raise _timeout()
            chunk = os.read(
                process.stdout.fileno(), min(_READ_BYTES, OUTPUT_LIMIT_BYTES - len(data) + 1)
            )
            if not chunk:
                break
            if len(data) + len(chunk) > OUTPUT_LIMIT_BYTES:
                raise IngestError(
                    ErrorCode.PDF_OUTPUT_LIMIT, "PDF parser output exceeds the size limit."
                )
            data.extend(chunk)
    try:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _timeout()
        returncode = process.wait(timeout=remaining)
        if time.monotonic() >= deadline:
            raise _timeout()
        if check_exit and returncode != 0:
            raise _worker_failed()
    except subprocess.TimeoutExpired as exc:
        raise _timeout() from exc
    return bytes(data)


def _invoke(data: bytes, *, max_pages: int, timeout: float) -> bytes:
    try:
        with (
            tempfile.TemporaryDirectory(prefix="lexground-pdf-") as workdir,
            tempfile.TemporaryFile(dir=workdir) as source,
        ):
            source.write(data)
            source.seek(0)
            deadline = time.monotonic() + timeout
            with subprocess.Popen(
                _worker_command(max_pages),
                stdin=source,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=workdir,
                env={"LC_ALL": "C", "PATH": os.defpath},
                close_fds=True,
                start_new_session=True,
            ) as process:
                try:
                    return _collect(process, deadline)
                finally:
                    if process.returncode is None:
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
    except OSError as exc:
        raise _worker_failed() from exc


def parse_in_worker(data: bytes, *, max_pages: int, timeout: float) -> ParsedPdf:
    """Parse already size-checked bytes and validate the bounded worker response."""
    return decode_worker_response(_invoke(data, max_pages=max_pages, timeout=timeout), max_pages)


def decode_worker_response(output: bytes, max_pages: int) -> ParsedPdf:
    """Validate either parser backend's bounded output."""
    try:
        payload = _RESPONSE.validate_json(output)
    except ValidationError as exc:
        raise _worker_failed() from exc
    if isinstance(payload, _ParserError):
        message = _PARSER_ERRORS.get(payload.code)
        if message is None:
            raise _worker_failed()
        raise IngestError(payload.code, message)
    if not 1 <= len(payload.page_texts) <= max_pages or not any(payload.page_texts):
        raise _worker_failed()
    return ParsedPdf(tuple(payload.page_texts), payload.metadata, payload.parser)
