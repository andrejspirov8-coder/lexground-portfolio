#!/usr/bin/env python3
"""Check installed dependency licenses against the LexGround allow policy.

Allowed: MIT, BSD-2-Clause, BSD-3-Clause, Apache-2.0, ISC, PSF-2.0, 0BSD,
Unlicense, CC0-1.0 and Zlib. MPL-2.0 is weak copyleft and is accepted only for
the known dev-only dependency ``pathspec`` (mypy) and, by explicit user
approval for R2, the mandatory runtime transitive dependency ``certifi``
(required by ``httpx`` via ``qdrant-client``). Everything else fails closed:
compound expressions are accepted only when every term is recognized and
allowed, and ``LicenseRef-*``/unknown identifiers/qualifiers are rejected.

Build-time packages fetched in uv's isolated build environment (for example
``hatchling``) are not installed in the project venv and are not covered here;
the build backend constraint is documented in ``pyproject.toml``. Exact
package-specific legacy metadata overrides are reviewed and fail closed for any
unlisted package or changed metadata string.
"""

from __future__ import annotations

import hashlib
import importlib.metadata as metadata
import re
import sys

PERMISSIVE_SPDX = frozenset(
    {
        "MIT",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "Apache-2.0",
        "ISC",
        "PSF-2.0",
        "0BSD",
        "Unlicense",
        "CC0-1.0",
        "Zlib",
    }
)
WEAK_COPYLEFT_SPDX = frozenset({"MPL-2.0"})
DISALLOWED_SPDX = frozenset(
    {
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "LGPL-2.1-only",
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "SSPL-1.0",
        "EUPL-1.2",
        "BUSL-1.1",
    }
)
CANONICAL_SPDX = {
    license_id.lower(): license_id
    for license_id in (*PERMISSIVE_SPDX, *WEAK_COPYLEFT_SPDX, *DISALLOWED_SPDX)
}

# MPL-2.0 is weak copyleft. It is accepted only for reviewed packages:
# pathspec is dev-only (mypy); certifi is a mandatory runtime transitive
# dependency of qdrant-client -> httpx[http2] (approved for R2).
WEAK_COPYLEFT_DEV_ONLY = frozenset({"pathspec"})
WEAK_COPYLEFT_RUNTIME = frozenset({"certifi"})
WEAK_COPYLEFT_ALLOWED = WEAK_COPYLEFT_DEV_ONLY | WEAK_COPYLEFT_RUNTIME
# User-approved for the pinned R4 dependency and its exact published expression.
WEAK_COPYLEFT_EXACT = {
    ("meteorjson", "3.13.0", "MPL-2.0 AND (Apache-2.0 OR MIT)"),
}

# Exact legacy metadata strings reviewed manually. These are not generic
# free-text aliases: an unlisted package or changed metadata still fails closed.
# pypdfium2 ships source headers under Apache-2.0 OR BSD-3-Clause and bundles
# PDFium/dependency license files; its wheel metadata uses legacy free text.
REVIEWED_LEGACY_METADATA: dict[str, dict[str, frozenset[str]]] = {
    "distro": {"Apache License, Version 2.0": frozenset({"Apache-2.0"})},
    "sqlite-vec": {"MIT License, Apache License, Version 2.0": frozenset({"MIT", "Apache-2.0"})},
    "pypdfium2": {
        "BSD-3-Clause, Apache-2.0, dependency licenses": frozenset({"Apache-2.0", "BSD-3-Clause"}),
    },
}

# Some wheels (hyperframe 6.1.0) put the complete MIT notice in the legacy
# ``License`` field instead of an SPDX expression. Recognise only the exact
# reviewed text hash for the exact package; any modification or other package
# still fails closed. Hash input: CRLF normalized to LF and stripped.
REVIEWED_EMBEDDED_LICENSE_SHA256: dict[str, dict[str, frozenset[str]]] = {
    "hyperframe": {
        "4812bef18964982c8ed7bfb2d659613e24886333ab8b61097ed12484d224df13": frozenset({"MIT"}),
    },
}

# Exact full-string aliases only (after whitespace collapsing/lowercasing).
# Ambiguous free-text names without a version/clause (e.g. "Apache License",
# "BSD License") are intentionally absent and fail closed.
FREE_TEXT_ALIASES: dict[str, str] = {
    "mit": "MIT",
    "mit license": "MIT",
    "apache-2.0": "Apache-2.0",
    "apache 2.0": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "bsd-2-clause": "BSD-2-Clause",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd 2-clause": "BSD-2-Clause",
    "bsd 3-clause": "BSD-3-Clause",
    "isc": "ISC",
    "isc license": "ISC",
    "psf-2.0": "PSF-2.0",
    "mpl-2.0": "MPL-2.0",
    "mozilla public license 2.0": "MPL-2.0",
    "0bsd": "0BSD",
    "unlicense": "Unlicense",
    "the unlicense": "Unlicense",
    "cc0-1.0": "CC0-1.0",
    "zlib": "Zlib",
    "zlib license": "Zlib",
}

CLASSIFIER_MAP: dict[str, str] = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: The Unlicense (Unlicense)": "Unlicense",
    "License :: OSI Approved :: zlib/libpng License": "Zlib",
}

TOKEN_PATTERN = re.compile(r"\(|\)|[A-Za-z0-9][A-Za-z0-9.+\-]*|[^\s()]+")
OWN_PROJECT = "lexground"


def _parse_expression(text: str) -> tuple[set[str], str | None]:
    """Parse an SPDX-style license expression, rejecting unknown/ambiguous terms."""
    tokens = TOKEN_PATTERN.findall(text)
    if not tokens:
        return set(), "empty expression"
    ids: set[str] = set()
    expect_term = True
    depth = 0
    for token in tokens:
        if token == "(":
            if not expect_term:
                return ids, "missing operator before '('"
            depth += 1
            continue
        if token == ")":
            if expect_term or depth == 0:
                return ids, "unexpected ')'"
            depth -= 1
            continue
        if token in {"AND", "OR"}:
            if expect_term:
                return ids, f"unexpected operator {token!r}"
            expect_term = True
            continue
        if not expect_term:
            return ids, f"unexpected term {token!r}"
        canonical = CANONICAL_SPDX.get(token.lower())
        if canonical is None:
            return ids, f"unrecognised license term {token!r}"
        ids.add(canonical)
        expect_term = False
    if expect_term:
        return ids, "missing license term"
    if depth != 0:
        return ids, "unbalanced parentheses"
    return ids, None


def _free_text_alias(text: str) -> str | None:
    normalized = " ".join(text.lower().split())
    return FREE_TEXT_ALIASES.get(normalized)


def _classifier_ids(name: str, classifiers: list[str]) -> tuple[set[str], str | None]:
    ids: set[str] = set()
    for classifier in classifiers:
        canonical = CLASSIFIER_MAP.get(classifier)
        if canonical is None:
            return ids, f"{name}: unrecognised license classifier {classifier!r}"
        ids.add(canonical)
    return ids, None


def _evaluate_ids(name: str, ids: set[str]) -> str | None:
    if not ids:
        return f"{name}: no recognised license terms (failing closed)"
    disallowed = sorted(ids & DISALLOWED_SPDX)
    if disallowed:
        return f"{name}: disallowed copyleft/source-available license ({', '.join(disallowed)})"
    if "MPL-2.0" in ids:
        if name.lower() not in WEAK_COPYLEFT_ALLOWED:
            return (
                f"{name}: MPL-2.0 weak copyleft is allowed only for reviewed packages "
                f"({', '.join(sorted(WEAK_COPYLEFT_ALLOWED))})"
            )
        ids = ids - {"MPL-2.0"}
    unknown = sorted(ids - PERMISSIVE_SPDX)
    if unknown:
        return f"{name}: license not on allowlist ({', '.join(unknown)})"
    return None


def _license_parts(dist: metadata.Distribution) -> tuple[str, str, list[str]]:
    meta = dist.metadata
    expr = (meta.get("License-Expression") or "").strip()
    lic = (meta.get("License") or "").strip()
    classifiers = [
        classifier
        for classifier in (meta.get_all("Classifier") or [])
        if classifier.startswith("License ::")
    ]
    return expr, lic, classifiers


def classify_license(text: str) -> str:
    """Return a short license label, or UNKNOWN when nothing is recognised."""
    ids, error = _parse_expression(text)
    if error is None and ids:
        return " / ".join(sorted(ids))
    alias = _free_text_alias(text)
    if alias:
        return alias
    return "UNKNOWN"


def evaluate_license(name: str, text: str) -> str | None:
    """Return a failure message for a license text, or None when acceptable."""
    stripped = text.strip()
    if not stripped:
        return f"{name}: unknown license (failing closed)"
    ids, error = _parse_expression(stripped)
    if error is None:
        return _evaluate_ids(name, ids)
    alias = _free_text_alias(stripped)
    if alias is not None:
        return _evaluate_ids(name, {alias})
    return f"{name}: unrecognised license (failing closed)"


def _reviewed_legacy_ids(name: str, lic: str) -> frozenset[str] | None:
    """Return reviewed canonical IDs for an exact package/metadata pair."""
    direct = REVIEWED_LEGACY_METADATA.get(name.lower(), {}).get(lic.strip())
    if direct is not None:
        return direct
    normalized = lic.replace("\r\n", "\n").strip()
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return REVIEWED_EMBEDDED_LICENSE_SHA256.get(name.lower(), {}).get(digest)


def _evaluate_distribution(
    name: str, expr: str, lic: str, classifiers: list[str], *, version: str = ""
) -> tuple[str, str | None]:
    classifier_ids, classifier_error = _classifier_ids(name, classifiers)
    if classifier_error is not None:
        return "UNKNOWN", classifier_error

    if expr:
        ids, error = _parse_expression(expr)
        if error is not None:
            return "UNKNOWN", f"{name}: unrecognised license expression ({error}; failing closed)"
        ids |= classifier_ids
        allowed = ids
        if (name.lower(), version, expr) in WEAK_COPYLEFT_EXACT:
            allowed = ids - {"MPL-2.0"}
        return " / ".join(sorted(ids)), _evaluate_ids(name, allowed)

    if lic:
        reviewed_ids = _reviewed_legacy_ids(name, lic)
        if reviewed_ids is not None:
            ids = set(reviewed_ids) | classifier_ids
            return " / ".join(sorted(ids)), _evaluate_ids(name, ids)
        label = classify_license(lic)
        failure = evaluate_license(name, lic)
        if failure is not None:
            return label, failure
        ids, error = _parse_expression(lic)
        if error is None:
            ids |= classifier_ids
        else:
            alias = _free_text_alias(lic)
            ids = ({alias} if alias is not None else set()) | classifier_ids
        return label, _evaluate_ids(name, ids)

    label = " / ".join(sorted(classifier_ids)) if classifier_ids else "UNKNOWN"
    if not classifiers:
        return label, f"{name}: no license metadata (failing closed)"
    return label, _evaluate_ids(name, classifier_ids)


def check_licenses() -> tuple[list[tuple[str, str, str]], list[str]]:
    rows: list[tuple[str, str, str]] = []
    failures: list[str] = []
    for dist in sorted(metadata.distributions(), key=lambda d: (d.metadata["Name"] or "").lower()):
        name = dist.metadata["Name"] or "<unknown>"
        if name.lower() == OWN_PROJECT:
            continue
        version = dist.version
        expr, lic, classifiers = _license_parts(dist)
        label, failure = _evaluate_distribution(name, expr, lic, classifiers, version=version)
        rows.append((name, version, label))
        if failure:
            failures.append(f"{failure} [{version}]")
    return rows, failures


def main() -> int:
    rows, failures = check_licenses()
    for name, version, label in rows:
        print(f"{name:<30} {version:<12} {label}")
    if failures:
        print("license check failed:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    print(f"license check passed: {len(rows)} dependencies, all allowlisted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
