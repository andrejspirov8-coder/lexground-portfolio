#!/usr/bin/env python3
"""Verify effective project OpenCode configuration (read-only, R0 evidence).

Runs ``opencode debug config`` and ``opencode debug agents`` against the
installed OpenCode CLI and checks the security-relevant project rules. It
prints only summaries and never prints configuration values that may contain
secrets.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PROJECT_CONFIG = ROOT / "opencode.jsonc"

REQUIRED_POLICIES: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("mcp.use", "*", "deny"),
        ("mcp.use", "codebase-memory-mcp", "allow"),
        ("tool.use", "shell:git push *", "deny"),
        ("tool.use", "shell:git push", "deny"),
        ("tool.use", "shell:*&&*", "deny"),
        ("tool.use", "shell:*;*", "deny"),
        ("tool.use", "shell:bash *", "deny"),
        ("tool.use", "shell:rm -rf *", "deny"),
        ("tool.use", "shell:curl *", "deny"),
        ("tool.use", "edit:*opencode.jsonc", "deny"),
        ("tool.use", "edit:*.env", "deny"),
        ("tool.use", "read:*.env", "deny"),
        ("tool.use", "read:**/.env", "deny"),
        ("tool.use", "read:**/*.pem", "deny"),
        ("tool.use", "read:*.p12", "deny"),
        ("tool.use", "read:*.env.example", "allow"),
        ("tool.use", "read:**/.env.example", "allow"),
        ("tool.use", "read:~/.config/opencode/**", "deny"),
        ("tool.use", "edit:**/.env", "deny"),
        ("tool.use", "edit:**/.env.*", "deny"),
        ("tool.use", "edit:**/.env.example", "allow"),
        ("tool.use", "edit:~/.config/opencode/**", "deny"),
        ("tool.use", "read:*/.config/opencode/*", "deny"),
        ("tool.use", "webfetch:*", "deny"),
        ("tool.use", "websearch:*", "deny"),
    }
)

REQUIRED_PERMISSIONS: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("read", "~/.config/opencode/**", "deny"),
        ("read", "**/*.pem", "deny"),
        ("read", "**/*.key", "deny"),
        ("read", "*.env", "deny"),
        ("read", "*.env.example", "allow"),
        ("external_directory", "*", "ask"),
        ("external_directory", "**", "ask"),
        ("edit", "opencode.jsonc", "deny"),
        ("edit", ".opencode/**", "deny"),
        ("edit", "tests/**", "ask"),
        ("edit", "tools/**", "ask"),
        ("edit", "*.env", "deny"),
        ("edit", "**/.git/**", "deny"),
        ("edit", ".env.example", "allow"),
        ("shell", "uv run python tools/verify_opencode.py", "allow"),
        ("shell", "opencode debug agents", "allow"),
        ("subagent", "reviewer", "allow"),
        ("codebase-memory-mcp_*", "*", "allow"),
        ("context7_*", "*", "deny"),
        ("webfetch", "*", "deny"),
    }
)

REVIEWER_DENIES: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("edit", "*", "deny"),
        ("shell", "*", "deny"),
        ("webfetch", "*", "deny"),
        ("websearch", "*", "deny"),
        ("subagent", "*", "deny"),
        ("read", "*.env", "deny"),
    }
)


def _run(args: list[str]) -> Any:
    result = subprocess.run(
        args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def _as_tuples(rules: list[dict[str, Any]]) -> set[tuple[str, str, str]]:
    return {
        (str(rule.get("action")), str(rule.get("resource")), str(rule.get("effect")))
        for rule in rules
    }


def _index(rules: list[dict[str, Any]], wanted: tuple[str, str, str]) -> int:
    for index, rule in enumerate(rules):
        if (
            rule.get("action") == wanted[0]
            and rule.get("resource") == wanted[1]
            and rule.get("effect") == wanted[2]
        ):
            return index
    return -1


def _project_doc(config_docs: list[Any]) -> dict[str, Any] | None:
    for doc in config_docs:
        if not isinstance(doc, dict):
            continue
        path = doc.get("path")
        if not path:
            continue
        try:
            if Path(path).resolve() == PROJECT_CONFIG.resolve():
                return doc
        except OSError:
            continue
    return None


def _strip_jsonc_comments(text: str) -> str:
    """Remove // and /* */ comments while preserving string contents."""
    out: list[str] = []
    index = 0
    in_string = False
    escaped = False
    length = len(text)
    while index < length:
        char = text[index]
        if in_string:
            out.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            index += 1
            continue
        if char == '"':
            in_string = True
            out.append(char)
            index += 1
            continue
        if char == "/" and index + 1 < length and text[index + 1] == "/":
            index += 2
            while index < length and text[index] != "\n":
                index += 1
            continue
        if char == "/" and index + 1 < length and text[index + 1] == "*":
            index += 2
            while index + 1 < length and not (text[index] == "*" and text[index + 1] == "/"):
                index += 1
            index += 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _project_rules() -> tuple[set[tuple[str, str, str]], set[tuple[str, str, str]]]:
    data = json.loads(_strip_jsonc_comments(PROJECT_CONFIG.read_text(encoding="utf-8")))
    permissions = _as_tuples(data.get("permissions", []))
    policies = _as_tuples(data.get("policies", []))
    return permissions, policies


def verify() -> list[str]:
    problems: list[str] = []

    project_doc = _project_doc(_run(["opencode", "debug", "config"]))
    if project_doc is None:
        return [f"project config was not loaded: {PROJECT_CONFIG}"]

    info = project_doc.get("info", {})
    if info.get("share") != "disabled":
        problems.append(f"share is {info.get('share')!r}, expected 'disabled'")

    permissions = info.get("permissions", [])
    permission_pairs = _as_tuples(permissions)
    for required in sorted(REQUIRED_PERMISSIONS):
        if required not in permission_pairs:
            problems.append(f"missing permission rule: {required}")

    configured_permissions, configured_policies = _project_rules()
    for configured in sorted(configured_permissions - permission_pairs):
        problems.append(f"project permission not effective: {configured}")

    # Reject broad allows that would defeat the reviewed posture.
    forbidden_permissions = {
        ("shell", "opencode debug *", "allow"),
        ("shell", "uv run python tools/*", "allow"),
    }
    for forbidden in sorted(forbidden_permissions & permission_pairs):
        problems.append(f"over-broad permission rule present: {forbidden}")

    policies = info.get("policies", [])
    policy_pairs = _as_tuples(policies)
    for required in sorted(REQUIRED_POLICIES):
        if required not in policy_pairs:
            problems.append(f"missing policy statement: {required}")
    for configured in sorted(configured_policies - policy_pairs):
        problems.append(f"project policy not effective: {configured}")

    mcp_deny = _index(policies, ("mcp.use", "*", "deny"))
    mcp_allow = _index(policies, ("mcp.use", "codebase-memory-mcp", "allow"))
    if mcp_deny < 0 or mcp_allow < 0 or mcp_deny > mcp_allow:
        problems.append("MCP policy is not fail-closed (deny-all must precede the allow)")

    for prefix in ("read:", "edit:"):
        env_denies = [
            index
            for index, rule in enumerate(policies)
            if rule.get("action") == "tool.use"
            and rule.get("effect") == "deny"
            and str(rule.get("resource", "")).startswith(prefix)
            and ".env" in str(rule.get("resource", ""))
        ]
        example_allows = [
            index
            for index, rule in enumerate(policies)
            if rule.get("action") == "tool.use"
            and rule.get("effect") == "allow"
            and str(rule.get("resource", ""))
            in {f"{prefix}*.env.example", f"{prefix}**/.env.example"}
        ]
        if not env_denies or len(example_allows) < 2 or min(example_allows) < max(env_denies):
            problems.append(
                f".env.example allow policies must follow all {prefix.rstrip(':')} .env denies"
            )

    agents = _run(["opencode", "debug", "agents"])
    by_id = {a.get("id"): a for a in agents if isinstance(a, dict)}
    reviewer = by_id.get("reviewer")
    if reviewer is None:
        problems.append("reviewer subagent is not loaded")
    else:
        if reviewer.get("mode") != "subagent":
            problems.append(f"reviewer mode is {reviewer.get('mode')!r}, expected 'subagent'")
        reviewer_pairs = _as_tuples(reviewer.get("permissions", []))
        for required in sorted(REVIEWER_DENIES - reviewer_pairs):
            problems.append(f"reviewer missing deny rule: {required}")
        restricted_actions = {"edit", "shell", "webfetch", "websearch", "subagent"}
        reviewer_rules = reviewer.get("permissions", [])
        for action in sorted(restricted_actions):
            deny_indices = [
                index
                for index, rule in enumerate(reviewer_rules)
                if rule.get("action") in {action, "*"}
                and rule.get("resource") == "*"
                and rule.get("effect") == "deny"
            ]
            if not deny_indices:
                problems.append(f"reviewer missing wildcard deny for {action}")
                continue
            last_deny = max(deny_indices)
            for rule in reviewer_rules[last_deny + 1 :]:
                if rule.get("action") in {action, "*"} and rule.get("effect") != "deny":
                    problems.append(
                        f"reviewer {action} allow/ask rule follows wildcard deny: {rule}"
                    )

    build = by_id.get("build")
    if build is None:
        problems.append("build agent not found in effective agents")
    else:
        perms = build.get("permissions", [])
        allow_all = _index(perms, ("*", "*", "allow"))
        if allow_all < 0:
            problems.append("global allow-all baseline rule not found in build permissions")
        project_denies = (
            ("read", "*.env", "deny"),
            ("read", "~/.config/opencode/**", "deny"),
            ("webfetch", "*", "deny"),
        )
        passed_denies = 0
        for deny in project_denies:
            if deny[0] == "read" and "config/opencode" in deny[1]:
                # OpenCode expands ~ in effective read rules to an absolute path.
                deny_index = next(
                    (
                        index
                        for index, rule in enumerate(perms)
                        if rule.get("action") == "read"
                        and rule.get("effect") == "deny"
                        and "config/opencode" in str(rule.get("resource", ""))
                    ),
                    -1,
                )
            else:
                deny_index = _index(perms, deny)
            if deny_index < 0:
                problems.append(f"effective permissions missing project deny: {deny}")
            elif allow_all >= 0 and deny_index <= allow_all:
                problems.append(f"project deny does not follow the global allow-all: {deny}")
            else:
                passed_denies += 1
        print(f"build effective permission rules: {len(perms)}")
        print(f"  global allow-all index: {allow_all}")
        total_denies = len(project_denies)
        print(f"  sampled project denies after allow-all: {passed_denies}/{total_denies}")

    print(f"project config loaded: {project_doc.get('path')}")
    print(f"project permission rules loaded: {len(permissions)}")
    print(f"project policies loaded: {len(policies)}")
    print(f"reviewer subagent loaded: {'yes' if reviewer is not None else 'no'}")
    return problems


def main() -> int:
    try:
        problems = verify()
    except (OSError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"opencode config verification could not run: {exc}", file=sys.stderr)
        return 2
    if problems:
        for problem in problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        return 1
    print("opencode config verification passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
