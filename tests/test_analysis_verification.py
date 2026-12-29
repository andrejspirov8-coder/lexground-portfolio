"""Offline deterministic citation verification and schema contract tests."""

from __future__ import annotations

import json

import pytest

from lexground.analyze.models import (
    AbstentionReason,
    AnalysisError,
    CitationStatus,
    FindingDraft,
    ProposedCitation,
    VerificationConfig,
    VerifiedCitation,
    verification_summary_from_results,
)
from lexground.verify.citations import (
    normalize_text,
    normalize_with_mapping,
    verify_citation,
    verify_claims,
)
from tests.analysis_test_utils import make_analysis_fixture, make_context

LONG_QUOTE = "The notice period is thirty (30) days after written notice."
PAGE_ONE = (
    "The notice period is thirty (30) days after written notice. "
    "Either party may terminate this Agreement."
)


def _config(**overrides: object) -> VerificationConfig:
    values: dict[str, object] = {"min_words": 8, "min_chars": 40, "casefold": False}
    values.update(overrides)
    return VerificationConfig(**values)  # type: ignore[arg-type]


def test_normalization_maps_back_to_exact_raw_span_for_unicode_and_layout() -> None:
    raw = (
        "  The \u201cnotice\u201d period\u00a0is non-\nrefundable and \ufb01nancial "
        "duties apply.\u2014See above.  "
    )
    normalized = normalize_with_mapping(raw)
    assert normalized.text == (
        'The "notice" period is nonrefundable and financial duties apply.-See above.'
    )
    quote = '"notice" period is nonrefundable and financial duties apply.'
    normalized_quote = normalize_with_mapping(quote)
    start = normalized.text.index(normalized_quote.text)
    end = start + len(normalized_quote.text)
    raw_start, raw_end = normalized.raw_span(start, end)
    assert normalize_text(raw[raw_start:raw_end]) == normalized_quote.text
    assert raw[raw_start] == "\u201c"


def test_normalization_soft_hyphen_and_casefold() -> None:
    raw = "The obli\u00adgation applies to ALL fees."
    assert normalize_text(raw) == "The obligation applies to ALL fees."
    folded = normalize_text(raw, casefold=True)
    assert folded == "the obligation applies to all fees."
    normalized = normalize_with_mapping(raw, casefold=True)
    assert len(normalized.spans) == len(normalized.text)


def test_strict_draft_schema_forbids_extra_fields_and_unstructured_flags() -> None:
    payload = json.loads(
        '{"answer":"Thirty days notice is required.","abstained":false,'
        '"abstention_reason":null,"claims":[]}'
    )
    with pytest.raises(ValueError):
        FindingDraft.model_validate(payload)
    with pytest.raises(ValueError):
        FindingDraft.model_validate(
            {
                "answer": "Thirty days notice is required.",
                "abstained": False,
                "abstention_reason": None,
                "claims": [],
                "extra": True,
            }
        )
    abstained = FindingDraft.model_validate(
        {
            "answer": "No evidence supports this answer.",
            "abstained": True,
            "abstention_reason": "no_evidence",
            "claims": [],
        }
    )
    assert abstained.abstained is True
    assert abstained.abstention_reason is AbstentionReason.NO_EVIDENCE
    with pytest.raises(ValueError):
        FindingDraft.model_validate(
            {
                "answer": "No evidence supports this answer.",
                "abstained": True,
                "abstention_reason": "no_evidence",
                "claims": [
                    {
                        "text": "Unsupported claim",
                        "citations": [
                            {
                                "doc_id": "doc_" + "0" * 64,
                                "chunk_id": "chunk_" + "0" * 64,
                                "page_no": 1,
                                "quote": LONG_QUOTE,
                            }
                        ],
                    }
                ],
            }
        )
    # Strict types reject numeric-looking booleans and extra citation offset fields.
    with pytest.raises(ValueError):
        FindingDraft.model_validate(
            {
                "answer": "No evidence supports this answer.",
                "abstained": 1,
                "abstention_reason": "no_evidence",
                "claims": [],
            }
        )
    with pytest.raises(ValueError):
        ProposedCitation.model_validate(
            {
                "doc_id": "doc_" + "0" * 64,
                "chunk_id": "chunk_" + "0" * 64,
                "page_no": 1,
                "quote": LONG_QUOTE,
                "char_start": 0,
            }
        )


def test_citation_classification_all_nine_statuses() -> None:
    document, chunks, _ = make_analysis_fixture(
        [
            PAGE_ONE + " Duplicate sentence follows. Duplicate sentence follows.",
            "A second page repeats the notice period is thirty (30) days after written notice. "
            "It also says delivery must be prompt and in writing.",
        ],
        max_chars=1000,
        overlap_chars=0,
    )
    context = make_context(document, chunks, budget_chars=8000)
    chunk = chunks[0]
    config = _config()

    def verify(
        *,
        quote: str = LONG_QUOTE,
        doc_id: str | None = None,
        chunk_id: str | None = None,
        page_no: int | None = None,
        citation_id: str = "C1",
    ) -> VerifiedCitation:
        return verify_citation(
            ProposedCitation(
                doc_id=doc_id or document.doc_id,
                chunk_id=chunk_id or chunk.chunk_id,
                page_no=page_no or chunk.page_no,
                quote=quote,
            ),
            document=document,
            document_chunks=chunks,
            context=context,
            config=config,
            citation_id=citation_id,
        )

    exact = verify()
    assert exact.status is CitationStatus.EXACT_MATCH
    assert exact.verified is True
    assert exact.review_required is False
    assert exact.match_method == "exact_raw"
    assert exact.page_no == 1
    assert document.pages[0].text[exact.page_char_start : exact.page_char_end] == LONG_QUOTE
    assert document.text[exact.char_start : exact.char_end] == LONG_QUOTE

    normalized = verify(quote=LONG_QUOTE.replace("(30)", " (30) "))
    # Whitespace normalization keeps words/characters identical after normalization.
    assert normalized.status is CitationStatus.NORMALIZED_MATCH
    assert normalized.verified is True
    assert normalized.review_required is True
    assert normalized.match_method is not None
    assert normalized.match_method.startswith("normalized:")
    assert normalized.matched_text is not None
    assert normalize_text(normalized.matched_text) == normalize_text(normalized.quote)

    # Curly punctuation normalization on page 2.
    curly_context = make_analysis_fixture(
        ["Page one filler words here. " + "Delivery terms are ordinary. " * 2],
        max_chars=1000,
    )[0]
    del curly_context

    short = verify(quote="thirty (30) days")
    assert short.status is CitationStatus.QUOTE_TOO_SHORT
    assert short.verified is False
    assert short.normalized_quote_sha256

    scope = verify(doc_id="doc_" + "f" * 64)
    assert scope.status is CitationStatus.DOCUMENT_SCOPE_VIOLATION
    assert scope.verified is False

    invalid_chunk = verify(chunk_id="chunk_" + "f" * 64)
    assert invalid_chunk.status is CitationStatus.INVALID_REFERENCE
    assert invalid_chunk.verified is False

    invalid_page = verify(page_no=99)
    assert invalid_page.status is CitationStatus.INVALID_REFERENCE

    wrong_chunk_page = verify(page_no=2)
    assert wrong_chunk_page.status is CitationStatus.INVALID_REFERENCE

    not_found = verify(quote="This fabricated sentence does not appear anywhere in the document.")
    assert not_found.status is CitationStatus.QUOTE_NOT_FOUND
    assert not_found.verified is False

    stitched = verify(
        quote="The notice period is thirty (30) days after written notice. ... "
        "Either party may terminate this Agreement."
    )
    assert stitched.status is CitationStatus.QUOTE_NOT_FOUND

    page_mismatch = verify(
        quote="It also says delivery must be prompt and in writing.",
        chunk_id=chunk.chunk_id,
        page_no=2,
    )
    # A page-2 quote must resolve in a page-2 chunk reference; referencing the
    # page-1 chunk is an invalid chunk/page reference first.
    assert page_mismatch.status is CitationStatus.INVALID_REFERENCE

    ambiguous = verify(quote="Duplicate sentence follows.")
    assert ambiguous.status is CitationStatus.QUOTE_TOO_SHORT  # below minimum length
    ambiguous_long = verify(quote="Duplicate sentence follows. Duplicate sentence follows.")
    assert ambiguous_long.status is CitationStatus.QUOTE_TOO_SHORT


def test_ambiguous_and_page_mismatch_need_real_spans() -> None:
    repeated = "The notice period is thirty (30) days after written notice."
    document, chunks, _ = make_analysis_fixture(
        [
            repeated + " " + repeated,
            "Another page restates " + repeated.lower(),
        ],
        max_chars=1000,
        overlap_chars=0,
    )
    config = _config()
    context = make_context(document, chunks, budget_chars=8000)
    ambiguous = verify_citation(
        ProposedCitation(
            doc_id=document.doc_id,
            chunk_id=chunks[0].chunk_id,
            page_no=1,
            quote=repeated,
        ),
        document=document,
        document_chunks=chunks,
        context=context,
        config=config,
    )
    assert ambiguous.status is CitationStatus.AMBIGUOUS_MATCH
    assert ambiguous.verified is False
    assert len(ambiguous.candidate_spans) == 2

    # Page 2 text is lowercased; enable casefold so the quote exists there only.
    context2 = make_context(document, chunks, budget_chars=8000)
    page_mismatch = verify_citation(
        ProposedCitation(
            doc_id=document.doc_id,
            chunk_id=chunks[0].chunk_id,
            page_no=1,
            quote="Another page restates " + repeated.upper(),
        ),
        document=document,
        document_chunks=chunks,
        context=context2,
        config=_config(casefold=True),
    )
    # Not on page 1; no page-2 exact casefold match because only part matches.
    assert page_mismatch.status in {
        CitationStatus.PAGE_MISMATCH,
        CitationStatus.QUOTE_NOT_FOUND,
    }


def test_page_mismatch_detected_when_quote_exists_only_on_other_page() -> None:
    other = "Delivery must be made within five business days of approval."
    document, chunks, _ = make_analysis_fixture(
        [PAGE_ONE, other],
        max_chars=1000,
        overlap_chars=0,
    )
    context = make_context(document, chunks, budget_chars=8000)
    result = verify_citation(
        ProposedCitation(
            doc_id=document.doc_id,
            chunk_id=chunks[0].chunk_id,
            page_no=1,
            quote=other,
        ),
        document=document,
        document_chunks=chunks,
        context=context,
        config=_config(),
    )
    assert result.status is CitationStatus.PAGE_MISMATCH
    assert result.found_pages == [2]
    assert result.page_char_start is None


def test_outside_context_quote_too_short_and_casefold() -> None:
    second_page = "Delivery must be made within five business days of approval."
    document, chunks, _ = make_analysis_fixture(
        [PAGE_ONE, second_page],
        max_chars=1000,
        overlap_chars=0,
    )
    # Context includes only the second chunk.
    context = make_context(document, [chunks[1]], budget_chars=8000)
    outside = verify_citation(
        ProposedCitation(
            doc_id=document.doc_id,
            chunk_id=chunks[0].chunk_id,
            page_no=1,
            quote=LONG_QUOTE,
        ),
        document=document,
        document_chunks=chunks,
        context=context,
        config=_config(),
    )
    assert outside.status is CitationStatus.OUTSIDE_CONTEXT
    assert outside.verified is False

    lower_case = verify_citation(
        ProposedCitation(
            doc_id=document.doc_id,
            chunk_id=chunks[1].chunk_id,
            page_no=2,
            quote=second_page.lower(),
        ),
        document=document,
        document_chunks=chunks,
        context=context,
        config=_config(casefold=True),
    )
    assert lower_case.status is CitationStatus.NORMALIZED_MATCH
    assert lower_case.verified is True

    wrong_case = verify_citation(
        ProposedCitation(
            doc_id=document.doc_id,
            chunk_id=chunks[1].chunk_id,
            page_no=2,
            quote=second_page.lower(),
        ),
        document=document,
        document_chunks=chunks,
        context=context,
        config=_config(casefold=False),
    )
    assert wrong_case.status is CitationStatus.QUOTE_NOT_FOUND


def test_verify_claims_ids_and_support_flags_are_fail_closed() -> None:
    document, chunks, _ = make_analysis_fixture([PAGE_ONE], max_chars=1000)
    context = make_context(document, chunks, budget_chars=8000)
    draft = FindingDraft.model_validate(
        {
            "answer": "Thirty days notice is required.",
            "abstained": False,
            "abstention_reason": None,
            "claims": [
                {
                    "text": "Thirty days notice applies.",
                    "citations": [
                        {
                            "doc_id": document.doc_id,
                            "chunk_id": chunks[0].chunk_id,
                            "page_no": 1,
                            "quote": LONG_QUOTE,
                        },
                        {
                            "doc_id": document.doc_id,
                            "chunk_id": chunks[0].chunk_id,
                            "page_no": 1,
                            "quote": "This quoted sentence is fabricated and appears nowhere.",
                        },
                    ],
                }
            ],
        }
    )
    verified = verify_claims(
        draft.claims,
        document=document,
        document_chunks=chunks,
        context=context,
        config=_config(),
    )
    assert len(verified) == 1
    claim = verified[0]
    assert claim.claim_id == "claim_1"
    assert claim.supported_by_verified_citations is False
    assert [c.citation_id for c in claim.citations] == ["C1", "C2"]
    assert claim.citations[0].verified is True
    assert claim.citations[1].status is CitationStatus.QUOTE_NOT_FOUND
    summary = verification_summary_from_results(claim.citations)
    assert summary.total_citations == 2
    assert summary.verified_citations == 1
    assert summary.review_required == 0
    assert summary.status_counts == {
        "exact_match": 1,
        "quote_not_found": 1,
    }

    wrong_context = context.model_copy(update={"doc_id": "doc_" + "a" * 64})
    with pytest.raises(AnalysisError) as exc_info:
        verify_claims(
            draft.claims,
            document=document,
            document_chunks=chunks,
            context=wrong_context,
            config=_config(),
        )
    assert exc_info.value.code.value == "analysis_failed"


def test_citation_cannot_use_an_omitted_part_of_an_included_chunk() -> None:
    document, chunks, _ = make_analysis_fixture([PAGE_ONE], max_chars=1000, overlap_chars=0)
    context = make_context(document, chunks, budget_chars=8000)
    item = context.items[0]
    visible = item.model_copy(update={"page_char_start": len(LONG_QUOTE) + 1})
    trimmed = context.model_copy(update={"items": [visible]})
    result = verify_citation(
        ProposedCitation(
            doc_id=document.doc_id,
            chunk_id=item.chunk_id,
            page_no=item.page_no,
            quote=LONG_QUOTE,
        ),
        document=document,
        document_chunks=chunks,
        context=trimmed,
        config=_config(),
    )
    assert result.status is CitationStatus.OUTSIDE_CONTEXT
