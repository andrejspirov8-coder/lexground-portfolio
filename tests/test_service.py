"""Smoke and ingestion tests for the service facade."""

from __future__ import annotations

from pathlib import Path

from lexground.config import Settings
from lexground.service import LexGroundService
from tests.pdf_test_utils import write_pdf


def test_service_exposes_validated_settings() -> None:
    settings = Settings()
    service = LexGroundService(settings)
    assert service.settings is settings


def test_service_ingest_and_retrieve_document(tmp_path: Path) -> None:
    settings = Settings(environment="test", data_dir=tmp_path / "data")
    service = LexGroundService(settings)
    pdf_path = write_pdf(tmp_path / "service.pdf", [["Service facade page"]])
    document = service.ingest_file(pdf_path)
    assert document.page_count == 1
    assert document.pages[0].text == "Service facade page"
    assert service.get_document(document.doc_id) == document
    assert service.ingest_file(str(pdf_path)).model_dump(mode="json") == document.model_dump(
        mode="json"
    )
