"""Tests for the dependency license policy (fail-closed behaviour)."""

from __future__ import annotations

from tools.check_licenses import _evaluate_distribution, evaluate_license


def test_mit_and_apache_accepted() -> None:
    assert evaluate_license("pydantic", "MIT") is None
    assert evaluate_license("qdrant-client", "Apache-2.0") is None


def test_agpl_rejected() -> None:
    failure = evaluate_license("pymupdf", "AGPL-3.0-only")
    assert failure is not None
    assert "disallowed" in failure


def test_proprietary_short_license_fails_closed() -> None:
    # Contains the substrings "mit" (permitted), "isc" (miscellaneous) and
    # "mpl" (example) but is not a recognised license.
    failure = evaluate_license(
        "acme-sdk",
        "Proprietary - permitted use only, miscellaneous terms, example",
    )
    assert failure is not None
    assert "unrecognised" in failure


def test_permit_license_is_not_mistaken_for_mit() -> None:
    failure = evaluate_license("acme-sdk", "permit license")
    assert failure is not None
    assert "unrecognised" in failure


def test_short_proprietary_license_field_fails_closed() -> None:
    failure = evaluate_license("acme-sdk", "All rights reserved")
    assert failure is not None
    assert "unrecognised" in failure


def test_mpl_allowed_only_for_reviewed_dependencies() -> None:
    assert evaluate_license("pathspec", "MPL-2.0") is None
    assert evaluate_license("certifi", "MPL-2.0") is None
    failure = evaluate_license("runtime-lib", "MPL-2.0")
    assert failure is not None
    assert "weak copyleft" in failure
    # The exception is package-specific, never a blanket MPL allowance.
    failure = evaluate_license("requests", "MPL-2.0")
    assert failure is not None
    assert "weak copyleft" in failure


def test_unknown_empty_license_fails_closed() -> None:
    assert evaluate_license("mystery", "") is not None


def test_allowed_compound_expressions_accepted() -> None:
    assert evaluate_license("packaging", "Apache-2.0 OR BSD-2-Clause") is None
    assert evaluate_license("dual", "(MIT OR Apache-2.0) AND BSD-3-Clause") is None


def test_compound_expression_with_unknown_term_fails_closed() -> None:
    failure = evaluate_license("acme", "MIT AND LicenseRef-Proprietary")
    assert failure is not None
    assert "unrecognised" in failure
    failure = evaluate_license("acme", "MIT AND BSD-4-Clause")
    assert failure is not None
    assert "unrecognised" in failure


def test_license_with_qualifier_fails_closed() -> None:
    for text in (
        "Apache License 2.0 with Commons Clause",
        "Apache-2.0 WITH LLVM-exception",
        "MIT OR",
        "MIT AND",
        "MIT (Apache-2.0)",
        "GPL-3.0-only OR MIT",
    ):
        failure = evaluate_license("acme", text)
        assert failure is not None, text


def test_ambiguous_or_expanded_free_text_fails_closed() -> None:
    for text in (
        "Apache License",
        "Apache Software License",
        "BSD License",
        "Python Software Foundation License",
        "MIT License with Commons Clause",
    ):
        failure = evaluate_license("acme", text)
        assert failure is not None, text


def test_versioned_free_text_aliases_accepted() -> None:
    assert evaluate_license("acme", "MIT License") is None
    assert evaluate_license("acme", "Apache License 2.0") is None
    assert evaluate_license("acme", "BSD 3-Clause") is None


def test_disallowed_compound_expression_rejected() -> None:
    failure = evaluate_license("acme", "MIT AND GPL-3.0-only")
    assert failure is not None
    assert "disallowed" in failure


def test_pypdfium2_exact_legacy_metadata_reviewed_override() -> None:
    label, failure = _evaluate_distribution(
        "pypdfium2",
        "",
        "BSD-3-Clause, Apache-2.0, dependency licenses",
        [],
    )
    assert label == "Apache-2.0 / BSD-3-Clause"
    assert failure is None


def test_legacy_metadata_override_is_package_and_text_specific() -> None:
    for name, text in (
        ("acme-sdk", "BSD-3-Clause, Apache-2.0, dependency licenses"),
        ("pypdfium2", "BSD-3-Clause, Apache-2.0, dependency licenses, extras"),
        ("pypdfium2", "BSD-3-Clause, Apache-2.0"),
    ):
        _, failure = _evaluate_distribution(name, "", text, [])
        assert failure is not None, (name, text)
        assert "unrecognised" in failure


def test_legacy_metadata_override_does_not_bypass_classifiers() -> None:
    _, failure = _evaluate_distribution(
        "pypdfium2",
        "",
        "BSD-3-Clause, Apache-2.0, dependency licenses",
        ["License :: OSI Approved :: GNU Affero General Public License v3"],
    )
    assert failure is not None
    assert "classifier" in failure


def test_embedded_license_text_is_exact_package_and_hash_specific() -> None:
    from importlib.metadata import distribution

    lic = distribution("hyperframe").metadata.get("License") or ""
    label, failure = _evaluate_distribution(
        "hyperframe",
        "",
        lic,
        ["License :: OSI Approved :: MIT License"],
    )
    assert label == "MIT"
    assert failure is None
    for name, text in (
        ("other-package", lic),
        ("hyperframe", lic + "\nAdditional restriction: no commercial use."),
        ("hyperframe", "The MIT License (MIT)"),
    ):
        _, failure = _evaluate_distribution(name, "", text, [])
        assert failure is not None, (name, text[:40])
        assert "unrecognised" in failure


def test_meteorjson_exception_matches_exact_version_and_expression() -> None:
    expr = "MPL-2.0 AND (Apache-2.0 OR MIT)"
    assert _evaluate_distribution("meteorjson", expr, "", [], version="3.13.0")[1] is None
    assert _evaluate_distribution("meteorjson", expr, "", [], version="3.13.1")[1]
    assert _evaluate_distribution("meteorjson", "MPL-2.0", "", [], version="3.13.0")[1]
