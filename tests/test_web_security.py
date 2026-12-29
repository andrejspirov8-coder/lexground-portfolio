"""Offline source-level security checks for the R6B local web UI."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB = REPO_ROOT / "web"
WEB_SOURCE_DIRS = (WEB / "app", WEB / "components", WEB / "lib")
WEB_SOURCE_FILES = (
    *[
        path
        for directory in WEB_SOURCE_DIRS
        for path in sorted(directory.rglob("*"))
        if path.suffix in {".ts", ".tsx", ".css"}
    ],
    WEB / "middleware.ts",
    WEB / "next.config.ts",
)

FORBIDDEN_PATTERNS = (
    r"dangerouslySetInnerHTML",
    r"\.innerHTML\b",
    r"\.outerHTML\b",
    r"document\.write\b",
    r"document\.cookie\b",
    r"\beval\s*\(",
    r"\bnew\s+Function\b",
    r"next/font/google",
    r"@import\s+url\s*\(",
    r"<iframe\b",
    r"\bwindow\.open\s*\(",
    r"javascript:",
)
ALLOWED_URL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]", "::1"})
URL_PATTERN = re.compile(r"(?:https?|wss?)://([^/\s\"'`<>)]+)", re.IGNORECASE)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _source_texts() -> dict[Path, str]:
    return {path: _read(path) for path in WEB_SOURCE_FILES}


def test_web_sources_exist() -> None:
    expected = [
        "package.json",
        "pnpm-workspace.yaml",
        "pnpm-lock.yaml",
        "tsconfig.json",
        "next.config.ts",
        "postcss.config.mjs",
        "middleware.ts",
        "app/layout.tsx",
        "app/page.tsx",
        "app/documents/[docId]/page.tsx",
        "app/workflows/[runId]/page.tsx",
        "lib/api-client.ts",
        "lib/security.ts",
        "lib/workflow-poll.ts",
        "lib/recent-runs.ts",
    ]
    missing = [name for name in expected if not (WEB / name).is_file()]
    assert missing == []
    assert len(WEB_SOURCE_FILES) >= 15


def test_web_sources_avoid_html_injection_and_external_resources() -> None:
    for path, text in _source_texts().items():
        relative = path.relative_to(WEB)
        for pattern in FORBIDDEN_PATTERNS:
            assert re.search(pattern, text) is None, f"{relative} matched {pattern}"
        assert "0.0.0.0" not in text, f"{relative} mentions 0.0.0.0"
        assert "style={" not in text, f"{relative} uses inline style props"
        for match in URL_PATTERN.finditer(text):
            host = match.group(1).split(":", 1)[0].lower()
            assert host in ALLOWED_URL_HOSTS, (
                f"{relative} references non-loopback URL {match.group(0)}"
            )


def test_middleware_emits_nonce_csp_and_security_headers() -> None:
    middleware = _read(WEB / "middleware.ts")
    security = _read(WEB / "lib" / "security.ts")
    assert "generateCspNonce()" in middleware
    assert "buildCspHeader(" in middleware
    assert "buildSecurityHeaders(csp)" in middleware
    assert "requestHeaders.set(CSP_NONCE_HEADER, nonce)" in middleware
    assert 'requestHeaders.set("Content-Security-Policy", csp)' in middleware
    assert "response.headers.set(name, value)" in middleware
    assert "NEXT_PUBLIC_LEXGROUND_API_BASE_URL" in middleware
    for directive in (
        "default-src 'self'",
        "script-src",
        "'strict-dynamic'",
        "style-src 'self'",
        "font-src 'self'",
        "connect-src",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ):
        assert directive in security, directive
    assert "unsafe-inline" not in security
    assert "unsafe-eval" in security
    assert "isDevelopment" in security
    assert "X-Content-Type-Options" in security
    assert "Referrer-Policy" in security
    assert "X-Frame-Options" in security
    assert "Permissions-Policy" in security
    assert "ConfigurationError" in middleware
    assert "configurationErrorResponse" in middleware
    assert "text/plain; charset=utf-8" in middleware
    assert "default-src 'none'; frame-ancestors 'none'" in middleware


def test_app_router_pages_are_dynamic_to_consume_the_request_nonce() -> None:
    layout = _read(WEB / "app" / "layout.tsx")
    assert 'import { headers } from "next/headers"' in layout
    assert "await headers()" in layout
    assert 'export const dynamic = "force-dynamic"' in layout
    for relative in (
        "app/page.tsx",
        "app/documents/[docId]/page.tsx",
        "app/workflows/[runId]/page.tsx",
    ):
        page = _read(WEB / relative)
        assert 'export const dynamic = "force-dynamic"' in page, relative


def test_api_client_uses_csrf_no_credentials_and_no_redirects() -> None:
    client = _read(WEB / "lib" / "api-client.ts")
    assert 'headers.set("X-LexGround-CSRF", "1")' in client
    assert 'credentials: "omit"' in client
    assert 'redirect: "error"' in client
    assert 'cache: "no-store"' in client
    assert "mode" not in client
    assert "Authorization" not in client
    assert "document.cookie" not in client
    assert "console." not in client


def test_local_storage_is_limited_to_bounded_recent_run_hints() -> None:
    for path, text in _source_texts().items():
        relative = path.relative_to(WEB)
        if "localStorage" in text:
            assert path.name == "recent-runs.ts", f"{relative} accesses localStorage directly"
    recent_runs = _read(WEB / "lib" / "recent-runs.ts")
    assert "MAX_RECENT_RUNS = 20" in recent_runs
    assert "lexground.recent-runs.v1" in recent_runs
    assert "documentPages" not in recent_runs
    assert "pageText" not in recent_runs
    assert "localStorage" in recent_runs


def test_next_scripts_bind_loopback_and_disable_telemetry() -> None:
    package: dict[str, Any] = json.loads(_read(WEB / "package.json"))
    scripts: dict[str, str] = package["scripts"]
    for name in ("dev", "start"):
        script = scripts[name]
        assert "NEXT_TELEMETRY_DISABLED=1" in script
        assert " -H 127.0.0.1" in script
        assert " -p 3000" in script
    assert scripts["build"].startswith("NEXT_TELEMETRY_DISABLED=1 ")
    assert "next dev -H 127.0.0.1 -p 3000" in scripts["dev"]
    assert "next start -H 127.0.0.1 -p 3000" in scripts["start"]
    assert scripts["test:unit"] == "node --test tests/unit/*.test.ts"


def test_web_dependencies_exclude_html_markdown_and_remote_font_renderers() -> None:
    package: dict[str, Any] = json.loads(_read(WEB / "package.json"))
    dependencies: dict[str, str] = {
        **package["dependencies"],
        **package["devDependencies"],
    }
    forbidden = ("markdown", "marked", "remark", "rehype", "dompurify", "sanitize-html")
    for name in dependencies:
        assert not any(token in name.lower() for token in forbidden), name
    assert "next" in dependencies
    assert "react" in dependencies
    assert "typescript" in dependencies
    assert "tailwindcss" in dependencies


def test_next_config_and_pnpm_lockfile_encode_reviewed_web_policy() -> None:
    config = _read(WEB / "next.config.ts")
    assert "poweredByHeader: false" in config
    assert "outputFileTracingRoot: path.resolve(__dirname)" in config

    workspace = _read(WEB / "pnpm-workspace.yaml")
    assert "allowBuilds:\n  esbuild: true" in workspace
    assert "ignoredOptionalDependencies:\n  - sharp" in workspace
    assert "overrides:\n  postcss: 8.5.35" in workspace

    lockfile = _read(WEB / "pnpm-lock.yaml")
    assert "lockfileVersion: '9.0'" in lockfile
    assert "overrides:\n  postcss: 8.5.35" in lockfile
    assert "ignoredOptionalDependencies:\n  - sharp" in lockfile
    assert "postcss@8.5.35:" in lockfile
    assert "postcss@8.4.31" not in lockfile
    assert "sharp@" not in lockfile

    package: dict[str, Any] = json.loads(_read(WEB / "package.json"))
    assert package["packageManager"] == "pnpm@11.28.9"


def test_required_screens_and_controls_exist() -> None:
    home = _read(WEB / "components" / "home-workspace.tsx")
    document = _read(WEB / "components" / "document-workspace.tsx")
    workflow = _read(WEB / "components" / "workflow-workspace.tsx")
    retrieval = _read(WEB / "components" / "retrieval-panel.tsx")
    direct = _read(WEB / "components" / "direct-analysis-panel.tsx")
    create = _read(WEB / "components" / "workflow-create-panel.tsx")
    analysis = _read(WEB / "components" / "analysis-result.tsx")

    for token in ("health", "sandbox", "uploadDocument", "listDocuments", "getBrowserStorage"):
        assert token in home, token
    for token in (
        "getDocument",
        "getIndexStatus",
        "indexDocument",
        "Page provenance",
        "RetrievalPanel",
        "DirectAnalysisPanel",
        "WorkflowCreatePanel",
    ):
        assert token in document, token
    for token in (
        "pollWorkflowRun",
        "Human review required",
        "Record approval",
        "Finalize report",
        "canReviewRun",
        "canFinalizeRun",
    ):
        assert token in workflow, token
    assert "retrieve(" in retrieval
    assert "analyze(" in direct
    assert "createWorkflow(" in create
    assert "formatTimestamp" in analysis
    assert "whitespace-pre-wrap" in analysis
    assert "dangerouslySetInnerHTML" not in analysis
