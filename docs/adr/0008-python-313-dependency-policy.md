# ADR-0008: Python 3.13 retention and incremental dependency policy

- **Status:** Accepted (R0); R2 dependency and license details are qualified by ADR-0010 §10
- **Date:** 2026-12-17

## Context

The development environment has Python 3.13.18 (mise) and uv-managed CPython 3.13.14 on macOS arm64. The approving decision allowed retaining Python 3.13 only if dependency resolution and runtime smoke tests succeed, and required introducing dependencies incrementally rather than installing the whole future stack.

## Decision

1. **Retain Python 3.13** (`requires-python = ">=3.13,<3.14"`) because `uv lock` resolved 20 packages, `uv sync --locked` installed successfully on macOS arm64, and import/CLI/tests passed. uv selected its managed CPython 3.13.14 for the repository venv (isolated in `.venv`; global Python installations untouched).
2. **R0 runtime dependencies are minimal:** `pydantic` (2.14.4) and `pydantic-settings` (2.16.4). Dev dependencies: `pytest` (9.2.0), `ruff` (0.17.8), `mypy` (2.5.0). Build backend: `hatchling` (build-time, resolved by uv's isolated build environment and not listed in `uv.lock`; pin it before a public release).
3. **Add dependencies per release, not upfront:** R1 adds `pypdfium2` (+ `pypdf` for comparison tests); R2 adds direct `httpx` (a direct Ollama HTTP adapter was chosen over the Ollama SDK) and `qdrant-client` (ADR-0010 §10); LangGraph/checkpoint-sqlite arrive at R4; FastAPI at R6. Avoid full LangChain unless justified (ADR-0005).
4. **Lock and verify:** `uv.lock` is committed; CI runs `uv lock --check` and `uv sync --locked`; Python version is pinned in CI via `setup-uv` (`0.13.17`, superseded by the approved 2026-12-22 R5 audit edit pinning `0.14.0`) and `python-version: "3.13"`.
5. **License check in CI:** allowlisted permissive licenses only (MIT, BSD-2/3-Clause, Apache-2.0, ISC, PSF-2.0, 0BSD, Unlicense, CC0-1.0, Zlib); MPL-2.0 (weak copyleft) is accepted only for the known dev-only dependency `pathspec` (mypy), plus the user-approved R2 narrow runtime exception for mandatory transitive `certifi` only (ADR-0010 §10); AGPL/GPL/LGPL/SSPL/EUPL/BUSL rejected (`tools/check_licenses.py`). Compound expressions pass only when every term is recognised and allowlisted; `LicenseRef-*`, unknown identifiers, `WITH` qualifiers and ambiguous free text fail closed. PyMuPDF excluded (ADR-0002).
6. If a future dependency blocks Python 3.13, document the blocker and propose Python 3.12 without modifying global Python installations.

## Alternatives considered

| Alternative | Assessment |
|---|---|
| Python 3.12 from the start | Unnecessary if 3.13 resolves and runs; 3.12 remains the documented fallback |
| Install full future stack now | Violates incremental policy and increases lockfile/license surface before need |
| System Python / global pip installs | Violates isolation and no-global-changes constraints; uv-managed venv used instead |

## Consequences

- **Positive:** verified lockfile and isolated venv; minimal dependency footprint; license compliance checked offline.
- **Trade-offs:** uv-managed CPython 3.13.14 differs in patch version from mise's 3.13.18; documented explicitly. The build backend (`hatchling`) is unpinned and outside `uv.lock` until a public-release approval; future releases must re-verify each added dependency on arm64 macOS and Linux CI.
- **Limitations (at R0 acceptance):** the CI workflow had not been executed on GitHub yet (no push/publication permitted at that time); local verification covered macOS arm64 only. Later R5 GitHub Actions run `51142826446` on temporary pre-acceptance commit `a747405` passed the offline quality gate, OSV security audit, and native Linux x86-64 PDF sandbox verification. A subsequent run (`51150746026`) on final R5 commit `7132c9b` failed only the Python dependency audit on newly published dev-only `pypdf` advisory `GHSA-vxwm-8m4v-3m2w`; the post-acceptance patch commit `49650a8` updates dev-only `pypdf` to `7.3.1` and passed all three jobs in run `51154102184`.


## Addendum for the local v0.1.1 candidate · 2026-12-27

The isolated Python build resolves Hatchling separately from `uv.lock`.
Pinning the exact tested version in `pyproject.toml` makes the backend
selection repeatable. Hatchling 1.33.0 built the source archive and wheel
on Python 3.13. Its installed metadata declares MIT. The pin covers the
backend itself. Its own dependencies still resolve in the isolated build.
