"""Offline R6A API health, sandbox and OpenAPI surface tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from lexground import __version__
from lexground.api import create_app
from lexground.api import routes as api_routes
from lexground.config import Settings
from lexground.models import ErrorCode, IngestError
from lexground.service import LexGroundService
from lexground.workflow import WorkflowService

pytestmark = pytest.mark.integration
BASE_URL = "http://127.0.0.1:8000"


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "data_dir": tmp_path / "data",
        "pdf_sandbox_mode": "process-only",
    }
    values.update(overrides)
    return Settings(**values)


def test_health_reports_version_without_paths(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}
    assert str(tmp_path) not in response.text
    assert "data_dir" not in response.text
    assert "set-cookie" not in response.headers


def test_openapi_available_without_interactive_docs(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE_URL) as client:
        schema = client.get("/api/v1/openapi.json")
        docs = client.get("/docs")
        redoc = client.get("/redoc")
        root_schema = client.get("/openapi.json")
    assert schema.status_code == 200
    paths = schema.json()["paths"]
    assert "/api/v1/health" in paths
    assert "/api/v1/sandbox" in paths
    assert "/api/v1/documents" in paths
    assert "/api/v1/workflows" in paths
    for response in (docs, redoc, root_schema):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
        assert "traceback" not in response.text.lower()


def test_workflow_service_injection_shares_its_analysis_service(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    analysis_service = LexGroundService(settings)
    workflow_service = WorkflowService(settings, analysis_service=analysis_service)
    app = create_app(workflow_service=workflow_service)
    with TestClient(app, base_url=BASE_URL) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert app.state.service is analysis_service
        assert app.state.workflow is workflow_service


def test_sandbox_reports_process_only_result(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.get("/api/v1/sandbox")
    assert response.status_code == 200
    assert response.json() == {"mode": "process-only", "sandbox_ready": False}
    assert str(tmp_path) not in response.text


def test_sandbox_unavailable_maps_to_content_free_503(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _unavailable(settings: Settings) -> dict[str, object]:
        raise IngestError(
            ErrorCode.PDF_SANDBOX_UNAVAILABLE,
            "The local PDF sandbox is unavailable.",
        )

    monkeypatch.setattr(api_routes, "check_sandbox", _unavailable)
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.get("/api/v1/sandbox")
    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "pdf_sandbox_unavailable",
            "message": "The local PDF sandbox is unavailable.",
        }
    }
    assert str(tmp_path) not in response.text


def test_startup_validates_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEXGROUND_API_ALLOWED_ORIGINS", "https://remote.example")
    with pytest.raises(ValueError):
        create_app()
