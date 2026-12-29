"""Tests for the deterministic synthetic corpus, golden fixtures and parser comparison."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader
from tools.gen_corpus import SPEC_ORDER
from tools.pdf_writer import build_pdf

from lexground.pdf import normalize_text, parse_pdf_bytes

ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = ROOT / "evals" / "datasets" / "corpus_v1"
GOLDEN_DIR = ROOT / "evals" / "datasets" / "golden"


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _validate_dataset_spans(dataset: dict[str, Any]) -> None:
    documents = dataset["documents"]
    assert isinstance(documents, list) and documents
    seen_doc_ids: set[str] = set()
    seen_sha: set[str] = set()
    for document in documents:
        assert isinstance(document, dict)
        doc_id = document["doc_id"]
        sha = document["sha256"]
        assert isinstance(doc_id, str) and doc_id == f"doc_{sha}"
        assert doc_id not in seen_doc_ids
        assert sha not in seen_sha
        seen_doc_ids.add(doc_id)
        seen_sha.add(sha)
        assert len(sha) == 64
        pages = document["pages"]
        clauses = document["clauses"]
        assert isinstance(pages, list) and isinstance(clauses, list)
        assert document["page_count"] == len(pages)
        doc_text = "\n".join(page["text"] for page in pages)
        for page_no, page in enumerate(pages, start=1):
            assert page["page_no"] == page_no
            text = page["text"]
            assert isinstance(text, str) and text.strip()
            start = page["char_start"]
            end = page["char_end"]
            assert doc_text[start:end] == text
        clause_ids: set[str] = set()
        for clause in clauses:
            clause_id = clause["clause_id"]
            assert clause_id not in clause_ids
            clause_ids.add(clause_id)
            assert clause["category"]
            page_no = clause["page_no"]
            assert 1 <= page_no <= len(pages)
            page_text = pages[page_no - 1]["text"]
            start = clause["char_start"]
            end = clause["char_end"]
            assert 0 <= start < end <= len(page_text)
            assert page_text[start:end].strip()


def test_corpus_manifest_structure_and_independence_from_parser() -> None:
    manifest = _load_json(CORPUS_DIR / "manifest.json")
    assert manifest["schema_version"] == 1
    assert manifest["corpus_version"] == "corpus_v1"
    assert manifest["seed"] == 42
    assert manifest["generator"] == "tools/gen_corpus.py"
    assert (
        manifest["generator_command"]
        == "uv run python tools/gen_corpus.py --seed 42 --version corpus_v1"
    )
    assert set(manifest["conventions"]) == {
        "pages.char_start/char_end",
        "clauses.char_start/char_end",
    }
    assert manifest["counts"] == {
        "total": 12,
        "by_type": {
            "nda": 2,
            "msa": 3,
            "saas": 3,
            "employment": 2,
            "lease": 2,
        },
    }
    assert "parser" not in json.dumps(manifest).lower()
    assert "pypdfium2" not in json.dumps(manifest)
    assert "pypdf" not in json.dumps(manifest)
    documents = manifest["documents"]
    assert len(documents) == 12
    fixture_ids = {document["fixture_id"] for document in documents}
    assert fixture_ids == {f"{contract_type}_{number}" for contract_type, number in SPEC_ORDER}
    for document in documents:
        _validate_dataset_spans({"documents": [document]})
        assert 6 <= document["page_count"] <= 10
        pdf_path = CORPUS_DIR / document["filename"]
        pdf_bytes = pdf_path.read_bytes()
        assert hashlib.sha256(pdf_bytes).hexdigest() == document["sha256"]
        assert document["doc_id"] == f"doc_{document['sha256']}"
        assert document["contract_type"] in {"nda", "msa", "saas", "employment", "lease"}
        assert document["title"]
        assert len(document["parties"]) == 2
        assert document["effective_date"]
        assert document["governing_law"]
        assert len(document["clauses"]) == document["page_count"]
        assert len(document["pages"]) >= 6
        assert all(page["text"] for page in document["pages"])
        assert all("LEXGROUND SYNTHETIC INSTRUMENT" in page["text"] for page in document["pages"])


def test_golden_labels_structure() -> None:
    labels = _load_json(GOLDEN_DIR / "labels.json")
    assert labels["schema_version"] == 1
    assert labels["dataset"] == "golden"
    assert "tools/gen_golden.py" in labels["authorship"]
    documents = labels["documents"]
    assert len(documents) == 5
    assert {document["contract_type"] for document in documents} == {
        "nda",
        "msa",
        "saas",
        "employment",
        "lease",
    }
    for document in documents:
        _validate_dataset_spans({"documents": [document]})
        assert document["page_count"] == 6
        assert len(document["clauses"]) == 6
        pdf_bytes = (GOLDEN_DIR / document["filename"]).read_bytes()
        assert hashlib.sha256(pdf_bytes).hexdigest() == document["sha256"]
        assert document["doc_id"] == f"doc_{document['sha256']}"


def test_corpus_regeneration_is_byte_identical(tmp_path: Path) -> None:
    output = tmp_path / "corpus_v1"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "gen_corpus.py"),
            "--seed",
            "42",
            "--version",
            "corpus_v1",
            "--output",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert (output / "manifest.json").read_bytes() == (CORPUS_DIR / "manifest.json").read_bytes()
    checked_in_manifest = _load_json(CORPUS_DIR / "manifest.json")
    for document in checked_in_manifest["documents"]:
        regenerated = (output / document["filename"]).read_bytes()
        checked_in = (CORPUS_DIR / document["filename"]).read_bytes()
        assert regenerated == checked_in
        assert hashlib.sha256(regenerated).hexdigest() == document["sha256"]

    other_output = tmp_path / "other_seed"
    other = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "gen_corpus.py"),
            "--seed",
            "43",
            "--version",
            "corpus_v1",
            "--output",
            str(other_output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert other.returncode == 0, other.stderr
    assert (other_output / "manifest.json").read_bytes() != (output / "manifest.json").read_bytes()


def test_corpus_generator_rejects_unsafe_version(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "gen_corpus.py"),
            "--seed",
            "42",
            "--version",
            "../escape",
            "--output",
            str(tmp_path / "out"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "version must match" in result.stderr
    assert not (tmp_path / "escape").exists()


def test_golden_regeneration_is_byte_identical(tmp_path: Path) -> None:
    output = tmp_path / "golden"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "gen_golden.py"),
            "--output",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert (output / "labels.json").read_bytes() == (GOLDEN_DIR / "labels.json").read_bytes()
    labels = _load_json(GOLDEN_DIR / "labels.json")
    for document in labels["documents"]:
        assert (output / document["filename"]).read_bytes() == (
            GOLDEN_DIR / document["filename"]
        ).read_bytes()


def test_both_parsers_match_corpus_manifest_and_golden_labels() -> None:
    for base, label_filename in (
        (CORPUS_DIR, "manifest.json"),
        (GOLDEN_DIR, "labels.json"),
    ):
        data = _load_json(base / label_filename)
        for document in data["documents"]:
            pdf_path = base / document["filename"]
            pdf_bytes = pdf_path.read_bytes()
            parsed = parse_pdf_bytes(pdf_bytes, max_pages=300)
            expected_texts = [page["text"] for page in document["pages"]]
            assert list(parsed.page_texts) == expected_texts, document["fixture_id"]
            assert parsed.page_count == document["page_count"]
            combined_text = "\n".join(parsed.page_texts)
            for page in document["pages"]:
                assert combined_text[page["char_start"] : page["char_end"]] == page["text"]
            for clause in document["clauses"]:
                page_text = parsed.page_texts[clause["page_no"] - 1]
                assert page_text[clause["char_start"] : clause["char_end"]].strip()
            assert parsed.metadata["Title"] == document["title"]

            reader = PdfReader(BytesIO(pdf_bytes))
            assert len(reader.pages) == document["page_count"]
            pypdf_texts = [normalize_text(page.extract_text() or "") for page in reader.pages]
            assert pypdf_texts == expected_texts, document["fixture_id"]
            assert pypdf_texts == list(parsed.page_texts)


def test_pdf_writer_escaping_and_rejection_of_non_ascii() -> None:
    data = build_pdf(
        pages=[["Escaped (parentheses) and backslash \\ here"]],
        title="Writer (Test)",
        author="LexGround",
        subject="Escaping",
        keywords="test",
    )
    parsed = parse_pdf_bytes(data, max_pages=2)
    assert parsed.page_texts == ("Escaped (parentheses) and backslash \\ here",)
    with pytest.raises(ValueError, match="ASCII"):
        build_pdf(
            pages=[["Non-ASCII \u2014 dash"]],
            title="x",
            author="x",
            subject="x",
            keywords="x",
        )
    with pytest.raises(ValueError, match="at least one page"):
        build_pdf(pages=[], title="x", author="x", subject="x", keywords="x")
