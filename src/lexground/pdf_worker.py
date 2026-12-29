"""Private subprocess entry point for PDFium parsing."""

from __future__ import annotations

import json
import signal
import sys

from lexground.models import IngestError


def main() -> int:
    max_pages = int(sys.argv[1])
    if len(sys.argv) == 3:
        # A detached container must stop even if the host application is killed.
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
        signal.setitimer(signal.ITIMER_REAL, float(sys.argv[2]))
    from lexground.pdf import parse_pdf_bytes

    try:
        parsed = parse_pdf_bytes(sys.stdin.buffer.read(), max_pages=max_pages)
    except IngestError as exc:
        response: dict[str, object] = {"status": "error", "code": exc.code.value}
    else:
        response = {
            "status": "parsed",
            "page_texts": parsed.page_texts,
            "metadata": parsed.metadata,
            "parser": parsed.parser.model_dump(mode="json"),
        }
    for fragment in json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).iterencode(
        response
    ):
        sys.stdout.buffer.write(fragment.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
