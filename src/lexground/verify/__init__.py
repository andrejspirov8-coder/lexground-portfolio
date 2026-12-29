"""Deterministic R3 verification helpers."""

from lexground.verify.citations import (
    NormalizedText,
    normalize_text,
    normalize_with_mapping,
    verification_policy_fingerprint,
    verify_citation,
    verify_claims,
)

__all__ = [
    "NormalizedText",
    "normalize_text",
    "normalize_with_mapping",
    "verification_policy_fingerprint",
    "verify_citation",
    "verify_claims",
]
