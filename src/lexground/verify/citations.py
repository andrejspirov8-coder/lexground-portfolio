"""Deterministic citation normalization and verification (no model calls).

Normalization policy (applied identically to quotes and authoritative page text):
Unicode NFKC (per combining cluster), typographic quote/apostrophe/dash folding
to ASCII, soft-hyphen removal, line-break hyphenation joining, whitespace
collapsing including NBSP, optional casefold; punctuation is preserved. Each
normalized character carries a reversible span into the original page text, so a
normalized match resolves back to an exact contiguous raw source span.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from lexground.analyze.models import (
    AbstentionReason,
    AnalysisError,
    CitationSpan,
    CitationStatus,
    ClaimDraft,
    EvidenceContext,
    ProposedCitation,
    VerificationConfig,
    VerifiedCitation,
    VerifiedClaim,
    sha256_json,
)
from lexground.models import ErrorCode, IngestedDocument
from lexground.retrieval_models import (
    CHUNK_ID_PATTERN,
    DOC_ID_PATTERN,
    Chunk,
    sha256_text,
)

_QUOTE_FOLD = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201a": "'",
    "\u201b": "'",
    "\u2032": "'",
    "\u02bc": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u201e": '"',
    "\u201f": '"',
    "\u2033": '"',
}
_DASH_FOLD = {
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2015": "-",
    "\u2212": "-",
    "\ufe58": "-",
    "\ufe63": "-",
    "\uff0d": "-",
    "\u00ad": "",
}
_FOLD = {**_QUOTE_FOLD, **_DASH_FOLD}
_DOC_ID_RE = re.compile(DOC_ID_PATTERN)
_CHUNK_ID_RE = re.compile(CHUNK_ID_PATTERN)

MatchedUnit = tuple[str, int, int]  # (character, source_start, source_end)


@dataclass(frozen=True)
class NormalizedText:
    """Normalized text plus one original-source span per normalized character."""

    text: str
    spans: tuple[tuple[int, int], ...]

    def raw_span(self, start: int, end: int) -> tuple[int, int]:
        """Map a normalized half-open span back to a contiguous raw source span."""
        if not 0 <= start < end <= len(self.text):
            raise ValueError("normalized span is out of bounds")
        raw_start = self.spans[start][0]
        raw_end = self.spans[end - 1][1]
        if raw_end <= raw_start:
            raise ValueError("normalized span does not map to a non-empty raw span")
        return raw_start, raw_end


def _nfkc_units(units: list[MatchedUnit]) -> list[MatchedUnit]:
    """Apply NFKC to combining clusters while keeping source spans."""
    output: list[MatchedUnit] = []
    index = 0
    count = len(units)
    while index < count:
        cluster_start = index
        cluster_end = index + 1
        while cluster_end < count and unicodedata.category(units[cluster_end][0]).startswith("M"):
            cluster_end += 1
        cluster = units[cluster_start:cluster_end]
        cluster_text = "".join(unit[0] for unit in cluster)
        normalized = unicodedata.normalize("NFKC", cluster_text)
        source_start = cluster[0][1]
        source_end = cluster[-1][2]
        for char in normalized:
            output.append((char, source_start, source_end))
        index = cluster_end
    return output


def normalize_with_mapping(text: str, *, casefold: bool = False) -> NormalizedText:
    """Normalize text per the documented policy and retain offset mappings."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    units: list[MatchedUnit] = [(char, index, index + 1) for index, char in enumerate(text)]
    units = _nfkc_units(units)

    folded: list[MatchedUnit] = []
    for char, start, end in units:
        replacement = _FOLD.get(char, char)
        if replacement == "":
            continue
        folded.append((replacement, start, end))

    # Line-break hyphenation join: dash + whitespace containing a newline + alnum.
    joined: list[MatchedUnit] = []
    index = 0
    count = len(folded)
    while index < count:
        char, start, end = folded[index]
        if char == "-":
            lookahead = index + 1
            saw_newline = False
            while lookahead < count and folded[lookahead][0].isspace():
                if folded[lookahead][0] in "\n\r":
                    saw_newline = True
                lookahead += 1
            if saw_newline and lookahead < count and folded[lookahead][0].isalnum():
                index = lookahead
                continue
        joined.append((char, start, end))
        index += 1

    # Whitespace collapse to single ASCII space, then trim outer whitespace.
    collapsed: list[MatchedUnit] = []
    index = 0
    count = len(joined)
    while index < count:
        char, start, end = joined[index]
        if char.isspace():
            run_start = start
            run_end = end
            index += 1
            while index < count and joined[index][0].isspace():
                run_end = joined[index][2]
                index += 1
            collapsed.append((" ", run_start, run_end))
            continue
        collapsed.append((char, start, end))
        index += 1
    if collapsed and collapsed[0][0] == " ":
        collapsed.pop(0)
    if collapsed and collapsed[-1][0] == " ":
        collapsed.pop()

    final: list[MatchedUnit] = []
    for char, start, end in collapsed:
        if casefold:
            replacement = char.casefold()
            for folded_char in replacement:
                final.append((folded_char, start, end))
        else:
            final.append((char, start, end))

    normalized = "".join(item[0] for item in final)
    return NormalizedText(
        text=normalized,
        spans=tuple((item[1], item[2]) for item in final),
    )


def normalize_text(text: str, *, casefold: bool = False) -> str:
    """Return only the normalized text under the documented policy."""
    return normalize_with_mapping(text, casefold=casefold).text


def _match_method(casefold: bool) -> str:
    rules = [
        "unicode_nfkc",
        "quote_dash_fold",
        "soft_hyphen_remove",
        "linebreak_hyphen_join",
        "whitespace_collapse",
    ]
    if casefold:
        rules.append("casefold")
    return "normalized:" + "+".join(rules)


def verification_policy_fingerprint(config: VerificationConfig) -> str:
    """Fingerprint the normalization/verification policy."""
    return sha256_json(
        {
            "normalization_rules": _match_method(config.casefold),
            "min_words": config.min_words,
            "min_chars": config.min_chars,
            "casefold": config.casefold,
            "no_ellipsis_stitching": True,
            "ambiguous_is_failure": True,
        }
    )


def _normalized_spans(
    normalized_page: NormalizedText,
    normalized_quote: str,
) -> list[tuple[int, int, int, int]]:
    """Return (norm_start, norm_end, raw_start, raw_end) for all occurrences."""
    spans: list[tuple[int, int, int, int]] = []
    if not normalized_quote:
        return spans
    cursor = 0
    while True:
        position = normalized_page.text.find(normalized_quote, cursor)
        if position < 0:
            break
        norm_start = position
        norm_end = position + len(normalized_quote)
        raw_start, raw_end = normalized_page.raw_span(norm_start, norm_end)
        spans.append((norm_start, norm_end, raw_start, raw_end))
        cursor = position + 1
    return spans


def _failure(
    *,
    citation_id: str,
    proposed: ProposedCitation,
    status: CitationStatus,
    detail_code: str,
    normalized_quote_sha256: str | None = None,
    found_pages: list[int] | None = None,
    candidate_spans: list[CitationSpan] | None = None,
) -> VerifiedCitation:
    return VerifiedCitation(
        citation_id=citation_id,
        status=status,
        verified=False,
        review_required=False,
        doc_id=proposed.doc_id,
        chunk_id=proposed.chunk_id,
        page_no=proposed.page_no,
        quote=proposed.quote,
        normalized_quote_sha256=normalized_quote_sha256,
        detail_code=detail_code,
        found_pages=found_pages or [],
        candidate_spans=candidate_spans or [],
    )


def verify_citation(
    proposed: ProposedCitation,
    *,
    document: IngestedDocument,
    document_chunks: Sequence[Chunk],
    context: EvidenceContext,
    config: VerificationConfig,
    citation_id: str = "C1",
) -> VerifiedCitation:
    """Verify one proposed citation deterministically against authoritative text."""
    if not _DOC_ID_RE.fullmatch(proposed.doc_id):
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.INVALID_REFERENCE,
            detail_code="invalid_doc_id",
        )
    if proposed.doc_id != document.doc_id:
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.DOCUMENT_SCOPE_VIOLATION,
            detail_code="doc_id_mismatch",
        )
    if not _CHUNK_ID_RE.fullmatch(proposed.chunk_id):
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.INVALID_REFERENCE,
            detail_code="invalid_chunk_id",
        )
    if not 1 <= proposed.page_no <= document.page_count:
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.INVALID_REFERENCE,
            detail_code="page_out_of_range",
        )
    chunk = next((item for item in document_chunks if item.chunk_id == proposed.chunk_id), None)
    if chunk is None or chunk.doc_id != document.doc_id:
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.INVALID_REFERENCE,
            detail_code="unknown_chunk",
        )
    if chunk.page_no != proposed.page_no:
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.INVALID_REFERENCE,
            detail_code="chunk_page_mismatch",
        )
    visible = next((item for item in context.items if item.chunk_id == proposed.chunk_id), None)
    if context.doc_id != document.doc_id or visible is None:
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.OUTSIDE_CONTEXT,
            detail_code="chunk_not_in_context",
        )

    normalized_quote = normalize_with_mapping(proposed.quote, casefold=config.casefold)
    quote_norm = normalized_quote.text
    quote_sha = sha256_text(quote_norm) if quote_norm else None
    word_count = len(quote_norm.split())
    char_count = len(quote_norm)
    if not quote_norm or word_count < config.min_words or char_count < config.min_chars:
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.QUOTE_TOO_SHORT,
            detail_code="below_minimum_length",
            normalized_quote_sha256=quote_sha,
        )

    page = document.pages[proposed.page_no - 1]
    normalized_page = normalize_with_mapping(page.text, casefold=config.casefold)
    matches = _normalized_spans(normalized_page, quote_norm)
    in_chunk: list[tuple[int, int, int, int]] = []
    for norm_start, norm_end, raw_start, raw_end in matches:
        if raw_end <= raw_start:
            continue
        raw_slice = page.text[raw_start:raw_end]
        verify_norm = normalize_text(raw_slice, casefold=config.casefold)
        if verify_norm != quote_norm:
            continue
        if raw_start >= chunk.page_char_start and raw_end <= chunk.page_char_end:
            in_chunk.append((norm_start, norm_end, raw_start, raw_end))
    unique_in_chunk = sorted(set(in_chunk), key=lambda item: (item[2], item[3]))

    if len(unique_in_chunk) > 1:
        candidates = [
            CitationSpan(
                page_no=page.page_no,
                page_char_start=raw_start,
                page_char_end=raw_end,
                char_start=page.char_start + raw_start,
                char_end=page.char_start + raw_end,
            )
            for _, _, raw_start, raw_end in unique_in_chunk
        ]
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.AMBIGUOUS_MATCH,
            detail_code="multiple_spans_in_cited_chunk",
            normalized_quote_sha256=quote_sha,
            candidate_spans=candidates,
        )
    if matches and not unique_in_chunk:
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.INVALID_REFERENCE,
            detail_code="quote_outside_referenced_chunk",
            normalized_quote_sha256=quote_sha,
        )
    if unique_in_chunk:
        _, _, raw_start, raw_end = unique_in_chunk[0]
        if not (visible.page_char_start <= raw_start < raw_end <= visible.page_char_end):
            return _failure(
                citation_id=citation_id,
                proposed=proposed,
                status=CitationStatus.OUTSIDE_CONTEXT,
                detail_code="quote_outside_visible_span",
                normalized_quote_sha256=quote_sha,
            )
        raw_slice = page.text[raw_start:raw_end]
        if (
            visible.doc_id != document.doc_id
            or visible.page_no != page.page_no
            or visible.text != page.text[visible.page_char_start : visible.page_char_end]
            or document.text[page.char_start + raw_start : page.char_start + raw_end] != raw_slice
        ):
            return _failure(
                citation_id=citation_id,
                proposed=proposed,
                status=CitationStatus.INVALID_REFERENCE,
                detail_code="invalid_source_span",
                normalized_quote_sha256=quote_sha,
            )
        exact = raw_slice == proposed.quote
        status = CitationStatus.EXACT_MATCH if exact else CitationStatus.NORMALIZED_MATCH
        return VerifiedCitation(
            citation_id=citation_id,
            status=status,
            verified=True,
            review_required=not exact,
            doc_id=proposed.doc_id,
            chunk_id=proposed.chunk_id,
            page_no=proposed.page_no,
            quote=proposed.quote,
            verified_doc_id=document.doc_id,
            match_method="exact_raw" if exact else _match_method(config.casefold),
            page_char_start=raw_start,
            page_char_end=raw_end,
            char_start=page.char_start + raw_start,
            char_end=page.char_start + raw_end,
            matched_text=raw_slice,
            normalized_quote_sha256=quote_sha,
            detail_code="exact_raw_match" if exact else "normalized_match",
        )

    found_pages: list[int] = []
    for candidate_page in document.pages:
        if candidate_page.page_no == proposed.page_no:
            continue
        other = normalize_with_mapping(candidate_page.text, casefold=config.casefold)
        if quote_sha and _has_verified_match(
            other,
            quote_norm,
            raw_page_text=candidate_page.text,
            casefold=config.casefold,
        ):
            found_pages.append(candidate_page.page_no)
    if found_pages:
        return _failure(
            citation_id=citation_id,
            proposed=proposed,
            status=CitationStatus.PAGE_MISMATCH,
            detail_code="quote_on_other_page",
            normalized_quote_sha256=quote_sha,
            found_pages=sorted(found_pages),
        )
    return _failure(
        citation_id=citation_id,
        proposed=proposed,
        status=CitationStatus.QUOTE_NOT_FOUND,
        detail_code="no_contiguous_match",
        normalized_quote_sha256=quote_sha,
    )


def _has_verified_match(
    normalized_page: NormalizedText,
    normalized_quote: str,
    *,
    raw_page_text: str,
    casefold: bool,
) -> bool:
    for _, _, raw_start, raw_end in _normalized_spans(normalized_page, normalized_quote):
        if normalize_text(raw_page_text[raw_start:raw_end], casefold=casefold) == normalized_quote:
            return True
    return False


def verify_claims(
    claims: Sequence[ClaimDraft],
    *,
    document: IngestedDocument,
    document_chunks: Sequence[Chunk],
    context: EvidenceContext,
    config: VerificationConfig,
) -> list[VerifiedClaim]:
    """Verify every proposed citation in order with deterministic IDs."""
    if context.doc_id != document.doc_id:
        raise AnalysisError(
            ErrorCode.ANALYSIS_FAILED,
            "Evidence context scope does not match the requested document.",
        )
    verified_claims: list[VerifiedClaim] = []
    citation_counter = 0
    for claim_index, claim in enumerate(claims, start=1):
        citations: list[VerifiedCitation] = []
        for proposed in claim.citations:
            citation_counter += 1
            citations.append(
                verify_citation(
                    proposed,
                    document=document,
                    document_chunks=document_chunks,
                    context=context,
                    config=config,
                    citation_id=f"C{citation_counter}",
                )
            )
        verified_claims.append(
            VerifiedClaim(
                claim_id=f"claim_{claim_index}",
                text=claim.text,
                supported_by_verified_citations=all(item.verified for item in citations),
                citations=citations,
            )
        )
    return verified_claims


__all__ = [
    "AbstentionReason",
    "NormalizedText",
    "normalize_text",
    "normalize_with_mapping",
    "verification_policy_fingerprint",
    "verify_citation",
    "verify_claims",
]
