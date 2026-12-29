"""Offline R6A API Host, Origin, CSRF, CORS, body-limit and error-envelope tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lexground.api import create_app
from lexground.api.security import MAX_JSON_BODY_BYTES
from lexground.config import Settings

pytestmark = pytest.mark.integration
BASE_URL = "http://127.0.0.1:8000"
ALLOWED_ORIGIN = "http://127.0.0.1:3000"
ALLOWED_LOCALHOST_ORIGIN = "http://localhost:3000"
CSRF = {"X-LexGround-CSRF": "1"}


def _app(tmp_path: Path, **overrides: Any) -> FastAPI:
    values: dict[str, Any] = {
        "environment": "test",
        "data_dir": tmp_path / "data",
        "pdf_sandbox_mode": "process-only",
    }
    values.update(overrides)
    return create_app(Settings(**values))


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "127.0.0.1:8000",
        "localhost",
        "LOCALHOST:8000",
        "[::1]:8000",
        "[::1]",
    ],
)
def test_loopback_hosts_allowed(tmp_path: Path, host: str) -> None:
    app = _app(tmp_path)
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.get("/api/v1/health", headers={"Host": host})
    assert response.status_code == 200


@pytest.mark.parametrize(
    "host",
    [
        "evil.example",
        "testserver",
        "127.0.0.1.evil.example",
        "192.168.1.10:8000",
        "127.0.0.1:0",
        "127.0.0.1:99999",
        "127.0.0.1:abc",
        "localhost:",
        "[::2]:8000",
        "localhost:8000:9000",
        "user@127.0.0.1",
        " 127.0.0.1",
    ],
)
def test_non_loopback_hosts_rejected(tmp_path: Path, host: str) -> None:
    app = _app(tmp_path)
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.get("/api/v1/health", headers={"Host": host})
        assert response.status_code == 400
        assert response.json() == {
            "error": {
                "code": "invalid_host",
                "message": "Host header is not allowed.",
            }
        }
        assert host not in response.text or host == "127.0.0.1"
        assert "traceback" not in response.text.lower()


def test_mutations_require_csrf_header(tmp_path: Path) -> None:
    app = _app(tmp_path)
    with TestClient(app, base_url=BASE_URL) as client:
        missing = client.post("/api/v1/workflows", json={})
        wrong = client.post("/api/v1/workflows", json={}, headers={"X-LexGround-CSRF": "0"})
        accepted = client.post("/api/v1/workflows", json={}, headers=CSRF)
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "csrf_required"
    assert wrong.status_code == 403
    assert accepted.status_code == 422
    assert accepted.json()["error"]["code"] == "validation_error"


def test_origin_allowlist_and_fetch_metadata(tmp_path: Path) -> None:
    app = _app(tmp_path)
    headers = {**CSRF, "Origin": ALLOWED_ORIGIN}
    with TestClient(app, base_url=BASE_URL) as client:
        allowed = client.post("/api/v1/workflows", json={}, headers=headers)
        localhost_allowed = client.post(
            "/api/v1/workflows",
            json={},
            headers={**CSRF, "Origin": ALLOWED_LOCALHOST_ORIGIN},
        )
        disallowed = client.post(
            "/api/v1/workflows",
            json={},
            headers={**CSRF, "Origin": "http://evil.example"},
        )
        null_origin = client.post(
            "/api/v1/workflows",
            json={},
            headers={**CSRF, "Origin": "null"},
        )
        cross_site = client.post(
            "/api/v1/workflows",
            json={},
            headers={**headers, "Sec-Fetch-Site": "cross-site"},
        )
        same_origin = client.post(
            "/api/v1/workflows",
            json={},
            headers={**headers, "Sec-Fetch-Site": "same-origin"},
        )
        read_disallowed = client.get(
            "/api/v1/health",
            headers={"Origin": "http://evil.example"},
        )
        read_allowed = client.get(
            "/api/v1/health",
            headers={"Origin": ALLOWED_ORIGIN},
        )
    assert allowed.status_code == 422
    assert localhost_allowed.status_code == 422
    for response in (disallowed, null_origin):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden_origin"
    assert cross_site.status_code == 403
    assert cross_site.json()["error"]["code"] == "cross_site_request"
    assert same_origin.status_code == 422
    assert read_disallowed.status_code == 403
    assert read_disallowed.json()["error"]["code"] == "forbidden_origin"
    assert read_allowed.status_code == 200
    assert read_allowed.headers["access-control-allow-origin"] == ALLOWED_ORIGIN


def test_cors_preflight_and_credentials(tmp_path: Path) -> None:
    app = _app(tmp_path)
    preflight_headers = {
        "Origin": ALLOWED_ORIGIN,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type, x-lexground-csrf",
    }
    with TestClient(app, base_url=BASE_URL) as client:
        allowed = client.options("/api/v1/workflows", headers=preflight_headers)
        bad_origin = client.options(
            "/api/v1/workflows",
            headers={**preflight_headers, "Origin": "http://evil.example"},
        )
        bad_method = client.options(
            "/api/v1/workflows",
            headers={**preflight_headers, "Access-Control-Request-Method": "DELETE"},
        )
        bad_header = client.options(
            "/api/v1/workflows",
            headers={**preflight_headers, "Access-Control-Request-Headers": "authorization"},
        )
        simple = client.get("/api/v1/health", headers={"Origin": ALLOWED_ORIGIN})
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert "POST" in allowed.headers["access-control-allow-methods"]
    assert "X-LexGround-CSRF" in allowed.headers["access-control-allow-headers"]
    assert "access-control-allow-credentials" not in allowed.headers
    assert "origin" in allowed.headers["vary"].lower()
    assert "set-cookie" not in allowed.headers
    assert bad_origin.status_code == 400
    assert bad_origin.json()["error"]["code"] == "invalid_origin"
    assert "access-control-allow-origin" not in bad_origin.headers
    assert bad_method.status_code == 400
    assert bad_method.json()["error"]["code"] == "invalid_method"
    assert bad_header.status_code == 400
    assert bad_header.json()["error"]["code"] == "invalid_headers"
    assert simple.status_code == 200
    assert simple.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert "origin" in simple.headers["vary"].lower()
    assert "access-control-allow-credentials" not in simple.headers


def test_content_free_http_error_envelopes(tmp_path: Path) -> None:
    app = _app(tmp_path)
    with TestClient(app, base_url=BASE_URL) as client:
        not_found = client.get("/api/v1/missing")
        wrong_method = client.get("/api/v1/documents/doc_" + "a" * 64 + "/retrieve")
        schema_error = client.post(
            "/api/v1/workflows",
            headers={**CSRF, "Origin": ALLOWED_ORIGIN},
            json={"secret_marker": "SHOULD_NOT_LEAK", "question": 123},
        )
        malformed = client.post(
            "/api/v1/workflows",
            headers={**CSRF, "Content-Type": "application/json"},
            content=b'{"secret_marker":"SHOULD_NOT_LEAK"',
        )
    for response, status, code in (
        (not_found, 404, "not_found"),
        (wrong_method, 405, "method_not_allowed"),
        (schema_error, 422, "validation_error"),
        (malformed, 422, "validation_error"),
    ):
        assert response.status_code == status
        assert response.json()["error"]["code"] == code
        assert "detail" not in response.json()
        assert "SHOULD_NOT_LEAK" not in response.text
        assert "traceback" not in response.text.lower()
        assert str(tmp_path) not in response.text


def test_unexpected_error_is_content_free_500(tmp_path: Path) -> None:
    app = _app(tmp_path)

    @app.get("/api/v1/_boom")
    async def boom() -> None:
        raise RuntimeError("SECRET_PATH /tmp/private/contract.pdf traceback")

    with TestClient(app, base_url=BASE_URL, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/_boom")
    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "An internal error occurred.",
        }
    }
    assert "SECRET_PATH" not in response.text
    assert "traceback" not in response.text.lower()


def test_json_body_limit_returns_json_413(tmp_path: Path) -> None:
    app = _app(tmp_path)
    oversized = b'{"x":"' + b"a" * (MAX_JSON_BODY_BYTES + 100) + b'"}'
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.post(
            "/api/v1/workflows",
            headers={**CSRF, "Content-Type": "application/json"},
            content=oversized,
        )
    assert response.status_code == 413
    assert response.json() == {
        "error": {
            "code": "payload_too_large",
            "message": "Request body exceeds the configured limit.",
        }
    }
    assert "aaaa" not in response.text


def test_streamed_body_without_content_length_is_bounded(tmp_path: Path) -> None:
    app = _app(tmp_path)
    chunk = b"a" * (MAX_JSON_BODY_BYTES // 2)

    def body() -> Any:
        yield b'{"x":"'
        yield chunk
        yield chunk
        yield b'"}'

    with TestClient(app, base_url=BASE_URL) as client:
        response = client.post(
            "/api/v1/workflows",
            headers={**CSRF, "Content-Type": "application/json"},
            content=body(),
        )
    assert response.status_code == 413, response.text
    assert response.json()["error"]["code"] == "payload_too_large"
    assert "aaaa" not in response.text


def test_custom_allowed_origin_replaces_defaults(tmp_path: Path) -> None:
    app = _app(tmp_path, api_allowed_origins="http://127.0.0.1:5173")
    with TestClient(app, base_url=BASE_URL) as client:
        rejected = client.get("/api/v1/health", headers={"Origin": ALLOWED_ORIGIN})
        accepted = client.get(
            "/api/v1/health",
            headers={"Origin": "http://127.0.0.1:5173"},
        )
    assert rejected.status_code == 403
    assert rejected.json()["error"]["code"] == "forbidden_origin"
    assert "access-control-allow-origin" not in rejected.headers
    assert accepted.status_code == 200
    assert accepted.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_malformed_multipart_is_content_free_400(tmp_path: Path) -> None:
    app = _app(tmp_path)
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.post(
            "/api/v1/documents",
            headers={**CSRF, "Content-Type": "multipart/form-data; boundary=bad"},
            content=b"SECRET_PAYLOAD_NOT_A_MULTIPART_BODY",
        )
    assert response.status_code == 400
    assert response.json() == {"error": {"code": "bad_request", "message": "Invalid request."}}
    assert "SECRET_PAYLOAD" not in response.text
    assert "traceback" not in response.text.lower()
    assert "set-cookie" not in response.headers
