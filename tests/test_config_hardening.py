"""Static checks for the workspace OpenCode security configuration."""

from __future__ import annotations

from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "opencode.jsonc"


def _config_text() -> str:
    return CONFIG.read_text(encoding="utf-8")


def test_secret_and_harness_edit_denies_present() -> None:
    text = _config_text()
    for snippet in (
        '"action": "edit", "resource": "*.env", "effect": "deny"',
        '"action": "edit", "resource": "**/.git/**", "effect": "deny"',
        '"action": "edit", "resource": ".env.example", "effect": "allow"',
        '"action": "edit", "resource": "opencode.jsonc", "effect": "deny"',
        '"action": "edit", "resource": ".opencode/**", "effect": "deny"',
        '"action": "edit", "resource": "tests/**", "effect": "ask"',
        '"action": "edit", "resource": "tools/**", "effect": "ask"',
    ):
        assert snippet in text, snippet


def test_no_broad_debug_or_tools_allow() -> None:
    text = _config_text()
    assert '"opencode debug *"' not in text
    assert '"uv run python tools/*"' not in text
    assert '"action": "shell", "resource": "bash *", "effect": "deny"' in text
    assert '"action": "tool.use", "resource": "shell:*&&*", "effect": "deny"' in text
    assert '"action": "tool.use", "resource": "shell:*;*", "effect": "deny"' in text


def test_mcp_policy_is_fail_closed() -> None:
    text = _config_text()
    assert '"action": "mcp.use", "resource": "*", "effect": "deny"' in text
    assert '"action": "mcp.use", "resource": "codebase-memory-mcp", "effect": "allow"' in text


def test_external_research_denied() -> None:
    text = _config_text()
    assert '"action": "webfetch", "resource": "*", "effect": "deny"' in text
    assert '"action": "websearch", "resource": "*", "effect": "deny"' in text


def test_nested_secret_and_global_config_reads_denied() -> None:
    text = _config_text()
    for snippet in (
        '"action": "read", "resource": "**/*.pem", "effect": "deny"',
        '"action": "read", "resource": "**/*.key", "effect": "deny"',
        '"action": "read", "resource": "~/.config/opencode/**", "effect": "deny"',
        '"action": "tool.use", "resource": "read:**/*.pem", "effect": "deny"',
        '"action": "tool.use", "resource": "read:*/.config/opencode/*", "effect": "deny"',
        '"action": "tool.use", "resource": "read:**/.env.example", "effect": "allow"',
        '"action": "tool.use", "resource": "edit:**/.env", "effect": "deny"',
        '"action": "tool.use", "resource": "edit:**/.env.example", "effect": "allow"',
        '"action": "tool.use", "resource": "edit:~/.config/opencode/**", "effect": "deny"',
    ):
        assert snippet in text, snippet


def test_gitignore_covers_sqlite_sidecars_and_coverage() -> None:
    text = (CONFIG.parent / ".gitignore").read_text(encoding="utf-8")
    for pattern in (
        "*.db-wal",
        "*.db-shm",
        "*.db-journal",
        "*.sqlite-wal",
        "*.sqlite-shm",
        "*.sqlite-journal",
        "*.sqlite3-wal",
        "*.sqlite3-shm",
        "*.sqlite3-journal",
        ".coverage.*",
    ):
        assert pattern in text, pattern
