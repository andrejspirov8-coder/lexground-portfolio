"""Loopback HTTP security middleware: Host, Origin/CSRF, CORS and body limits."""

from __future__ import annotations

from collections.abc import Collection

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from lexground.api.errors import error_response
from lexground.config import validate_loopback_origin

ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
ALLOWED_CORS_METHODS = ("GET", "POST", "OPTIONS")
ALLOWED_CORS_HEADERS = frozenset(
    {"accept", "accept-language", "content-language", "content-type", "x-lexground-csrf"}
)
CORS_ALLOW_HEADERS = "Accept, Accept-Language, Content-Language, Content-Type, X-LexGround-CSRF"
MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CSRF_HEADER = "x-lexground-csrf"
CSRF_VALUE = "1"
MAX_JSON_BODY_BYTES = 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 64 * 1024


def _valid_host(value: str | None) -> bool:
    if value is None or not value or value != value.strip():
        return False
    if any(ord(ch) < 33 or ord(ch) == 127 for ch in value):
        return False
    if value.startswith("["):
        end = value.find("]")
        if end == -1:
            return False
        host = value[1:end].lower()
        rest = value[end + 1 :]
        if host not in ALLOWED_HOSTS:
            return False
        if not rest:
            return True
        if not rest.startswith(":"):
            return False
        return _valid_port(rest[1:])
    if value.count(":") > 1:
        return False
    host, separator, port = value.partition(":")
    if host.lower() not in ALLOWED_HOSTS:
        return False
    return _valid_port(port) if separator else True


def _valid_port(port: str) -> bool:
    if not port or not port.isascii() or not port.isdigit() or len(port) > 5:
        return False
    number = int(port)
    return 1 <= number <= 65535


def _canonical_allowed_origin(origin: str, allowed_origins: frozenset[str]) -> str | None:
    try:
        canonical = validate_loopback_origin(origin, field_name="origin")
    except ValueError:
        return None
    return canonical if canonical in allowed_origins else None


class HostAllowlistMiddleware:
    """Reject requests whose Host header is not a loopback authority."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        host_values = headers.getlist("host")
        if len(host_values) != 1 or not _valid_host(host_values[0]):
            response = error_response(400, "invalid_host", "Host header is not allowed.")
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


class OriginCsrfMiddleware:
    """Enforce allowlisted Origins, no cross-site fetch metadata and CSRF headers."""

    def __init__(self, app: ASGIApp, *, allowed_origins: Collection[str]) -> None:
        self.app = app
        self.allowed_origins = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin_values = headers.getlist("origin")
        if len(origin_values) > 1:
            response = error_response(403, "forbidden_origin", "Request origin is not allowed.")
            await response(scope, receive, send)
            return
        origin = origin_values[0] if origin_values else None
        if origin is not None and _canonical_allowed_origin(origin, self.allowed_origins) is None:
            response = error_response(403, "forbidden_origin", "Request origin is not allowed.")
            await response(scope, receive, send)
            return
        sec_fetch_site = headers.get("sec-fetch-site")
        if sec_fetch_site is not None and sec_fetch_site.strip().lower() == "cross-site":
            response = error_response(
                403, "cross_site_request", "Cross-site requests are not allowed."
            )
            await response(scope, receive, send)
            return
        if scope["method"].upper() in MUTATING_METHODS:
            csrf_values = headers.getlist(CSRF_HEADER)
            if csrf_values != [CSRF_VALUE]:
                response = error_response(
                    403,
                    "csrf_required",
                    "State-changing requests require X-LexGround-CSRF: 1.",
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


class CorsMiddleware:
    """Allowlisted loopback CORS with no wildcard and no credentials."""

    def __init__(self, app: ASGIApp, *, allowed_origins: Collection[str]) -> None:
        self.app = app
        self.allowed_origins = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        method = scope["method"].upper()
        requested_method = headers.get("access-control-request-method")
        if method == "OPTIONS" and origin is not None and requested_method is not None:
            if len(headers.getlist("origin")) != 1:
                rejected: Response = error_response(
                    400, "invalid_origin", "Request origin is not allowed."
                )
                await rejected(scope, receive, send)
                return
            response = self._preflight(origin, headers, requested_method)
            await response(scope, receive, send)
            return

        allowed_origin = (
            _canonical_allowed_origin(origin, self.allowed_origins) if origin is not None else None
        )

        async def send_with_cors(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                response_headers = MutableHeaders(scope=message)
                if origin is not None:
                    if allowed_origin is not None:
                        response_headers["Access-Control-Allow-Origin"] = origin
                    vary = [*response_headers.getlist("Vary"), "Origin"]
                    response_headers["Vary"] = ", ".join(dict.fromkeys(vary))
            await send(message)

        await self.app(scope, receive, send_with_cors)

    def _preflight(self, origin: str, headers: Headers, requested_method: str) -> Response:
        if _canonical_allowed_origin(origin, self.allowed_origins) is None:
            return error_response(400, "invalid_origin", "Request origin is not allowed.")
        if requested_method.upper() not in ALLOWED_CORS_METHODS:
            return error_response(400, "invalid_method", "Requested method is not allowed.")
        requested_headers = headers.get("access-control-request-headers")
        if requested_headers is not None:
            for item in requested_headers.split(","):
                if item.strip().lower() not in ALLOWED_CORS_HEADERS:
                    return error_response(
                        400,
                        "invalid_headers",
                        "Requested headers are not allowed.",
                    )
        response_headers = {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": ", ".join(ALLOWED_CORS_METHODS),
            "Access-Control-Allow-Headers": CORS_ALLOW_HEADERS,
            "Access-Control-Max-Age": "600",
            "Vary": "Origin, Access-Control-Request-Method, Access-Control-Request-Headers",
        }
        return PlainTextResponse("OK", status_code=200, headers=response_headers)


class BodyLimitMiddleware:
    """Bound total request bodies and emit a JSON 413 envelope before buffering."""

    def __init__(self, app: ASGIApp, *, max_pdf_bytes: int) -> None:
        self.app = app
        self.max_pdf_bytes = max_pdf_bytes

    def _limit_for(self, scope: Scope) -> int:
        method = str(scope.get("method", "")).upper()
        path = str(scope.get("path", "")).rstrip("/")
        if method == "POST" and path == "/api/v1/documents":
            return self.max_pdf_bytes + MULTIPART_OVERHEAD_BYTES
        return MAX_JSON_BODY_BYTES

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self._limit_for(scope)
        headers = Headers(scope=scope)
        raw_content_length = headers.get("content-length")
        if raw_content_length is not None:
            try:
                content_length = int(raw_content_length)
            except ValueError:
                content_length = 0
            if content_length > limit:
                response = error_response(
                    413,
                    "payload_too_large",
                    "Request body exceeds the configured limit.",
                )
                await response(scope, receive, send)
                return

        total = 0

        async def limited_receive() -> Message:
            nonlocal total
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > limit:
                    raise StarletteHTTPException(
                        status_code=413,
                        detail="Request body exceeds the configured limit.",
                    )
            return message

        await self.app(scope, limited_receive, send)


__all__ = [
    "BodyLimitMiddleware",
    "CorsMiddleware",
    "HostAllowlistMiddleware",
    "OriginCsrfMiddleware",
]
