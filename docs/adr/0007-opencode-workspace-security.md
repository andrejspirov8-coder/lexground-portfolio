# ADR-0007: Workspace-scoped OpenCode V2 security configuration

- **Status:** Accepted (R0); user-approved shell wildcard addendum 2026-12-18 (R1-03; committed separately from R1 application code in a local commit on 2026-12-19; not pushed); user-approved narrow push addendum 2026-12-22
- **Date:** 2026-12-17

## Context

This decision concerns only repository-scoped development guardrails. Personal development environment observations are intentionally omitted from the portfolio snapshot.

## Decision

1. **Create a project-level `opencode.jsonc` using only OpenCode V2 fields** (`$schema`, `share`, `permissions`, `policies`), validated against `https://opencode.ai/config.json` and verified against installed OpenCode 2.5.1 via `opencode debug config` and `opencode debug agents`.
2. **Workspace-scoped guardrails:**
   - `share: "disabled"`.
   - deny reads of secrets/keys (`.env`, `.env.*`, `*.pem`, `*.key`, `.git/**`, `~/.config/opencode/keys/**`), allow `.env.example`;
   - ask for `external_directory`; deny edits to `opencode.jsonc`, `.opencode/**`, `~/.config/opencode/**`; ask for `.github/workflows/**`;
   - shell asks by default, read-only git/opencode debug/uv test+lint commands allowed, destructive/network/publication commands denied;
   - subagents limited to `explore`, `general`, `reviewer`;
   - **disable external research by default** (`webfetch`, `websearch` denied; non-essential MCP servers denied at project level, including `context7`; only local `codebase-memory-mcp` allowed);
   - `policies` hard-deny destructive/publication shell commands, edits to harness config and blocked MCP servers.
3. **Empirical precedence finding:** with OpenCode 2.5.1, project `permissions` rules are appended after the global allow-all rule (last match wins), so project deny/ask rules take effect; `policies` apply after permissions and saved approvals and cannot be relaxed by them. Global policies would override project config (none currently exist).
4. **Add a read-only `reviewer` subagent** (`.opencode/agents/reviewer.md`) for independent release review: edit, shell, webfetch, websearch and subagent denied.
5. **Do not disable `opencode-models-discovery`** because it provides local Ollama model discovery; global configuration is left untouched.
6. Keep global development configuration outside the repository. No 1Password dependency.

## Alternatives considered

| Alternative | Assessment |
|---|---|
| Modify global config directly | Prohibited by governance; would affect unrelated projects |
| Rely only on global allow-all | Violates workspace-scoping and least-privilege requirements |
| Deny shell entirely in project | Would block normal development workflows; ask-by-default with narrow allows is practical |
| Disable plugins/policies for provider access | Unnecessary for dev harness; `opencode-models-discovery` needed for local model discovery |

## Consequences

- **Positive:** direct tool permissions deny secret reads and protected harness edits; external research is off by default; review is independent and read-only. After the shell wildcard addendum below, shell commands are not restricted by these direct permission denies where a shell pattern is not explicitly denied, so the shell remains guardrail-only rather than an OS boundary.
- **Trade-offs:** documentation lookups via webfetch/Context7 require the user to explicitly enable them per session if needed; shell commands prompt by default (until the 2026-12-18 addendum below).
- **Limitations:** OpenCode shell permission checks are guardrails, not an OS sandbox; shell retains host user authority; project config cannot change global configuration or remove global MCP servers from other projects.

## Addendum (2026-12-18)

At the user's explicit request during R1 execution, the project shell wildcard rule in `opencode.jsonc` was changed from `{"action":"shell","resource":"*","effect":"ask"}` to `allow`, so shell commands run without approval prompts. This supersedes the "shell asks by default" posture in the original decision above; the listed narrow shell allows, permission denies and `policies` hard-deny rules (destructive/publication/wrapper commands, shell metacharacter chaining, protected edits/reads) are unchanged, and `tools/verify_opencode.py` still passes (110 effective build permission rules, 102 project permissions, 70 project policies; global allow-all precedes project rules; 55 shell permission rules = wildcard allow + 20 narrow allows + 34 denies, with no shell asks; 35 shell policy denies; reviewer loaded read-only).

Residual limitations: Project shell rules are pattern-matched guardrails, not an OS sandbox. Shell commands not matched by a later deny can execute with the local account’s authority. Use the filtered verification tool; do not print effective global configuration. The project configuration itself is unchanged.

## Addendum (2026-12-22)

After R5 acceptance the user edited `opencode.jsonc` to allow every `git push` form and `git remote add *`, and to remove the push hard-deny policies. That combination would have let an agent add an arbitrary remote and push the private repository to it, or push tags or force-push `main`, and it removed two policies required by `tools/verify_opencode.py`. At the user's direction the change was narrowed before commit:

- all push denies are kept in both `permissions` and `policies` (`git push`, `git push *`, `git -C * push *`, `command git push *`);
- `git remote add *` and `git remote set-url *` are denied in both `permissions` and `policies`;
- one later rule in each list allows exactly `git push origin main` (no flags, no other remote or ref).

The allow relies on later rules overriding earlier ones in both lists, the same ordering the `.env.example` and MCP rules already depend on. The governance rule is unchanged: no push without explicit user approval for that push; no tag, publication or deployment.

Verification: the `tools/verify_opencode.py` checks passed when run against a private server (`opencode debug config --standalone` / `opencode debug agents --standalone`, OpenCode 2.5.1): 113 effective build permission rules, 105 project permissions, 73 project policies, reviewer loaded. The unmodified tool, which queries the OpenCode background service, reported the pre-change configuration (102 permissions, 70 policies) and failed with "not effective" for the six new rules, so the running service must be restarted before the new rules apply. The effective allow-after-deny behaviour for `git push origin main` was not exercised in an agent session.

Residual limitations: the verifier does not require the new rules, so it would not detect their removal. Shell rules remain pattern guardrails: remotes can still be changed by commands these patterns do not match (for example `git config remote.origin.url ...`), after which `git push origin main` would push to the new location without a prompt.

## Service refresh (2026-12-27)

The live service cached the earlier project rules. With zero running sessions,
pending permission requests and forms, `opencode api location.reload` refreshed
the loaded configuration. The ordinary verifier passed twice. See the
[recorded checks](../ACCEPTANCE.md#opencode-verification-on-27-december-2026).

A reload applies to all loaded locations and cancels pending requests and
forms. If a standalone check passes while the live rules differ, first check
the active session and request counts. Reload when idle and rerun
`uv run --offline --locked python tools/verify_opencode.py` against the
running service to confirm the result.
