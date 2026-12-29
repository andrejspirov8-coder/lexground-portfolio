# LexGround local web UI (R6B)

Local-only Next.js App Router UI (TypeScript strict, Tailwind CSS) for synthetic
legal documents. It consumes the accepted R6A `/api/v1` service boundary
directly from the browser on loopback.

## Status

Source, configuration, lockfile (`pnpm-lock.yaml` with `postcss 8.5.35`
override and optional `sharp` ignored), unit/component tests, typecheck,
production build, loopback HTTP/nonce/CSP smoke and a local Chromium workflow
smoke were observed on 2026-12-25 (macOS arm64, Node v26.13.1, pnpm 11.28.9).
The browser smoke run covered upload/list, provenance, lexical and semantic
retrieval, index build, direct analysis, workflow create/poll, explicit
approval and finalization against a temporary loopback FastAPI service with
opt-in local models and explicit trusted-synthetic `process-only` sandbox mode
because Docker was unavailable locally; default Docker sandbox remains
`required` and is not claimed passing. See `docs/ACCEPTANCE.md` R6B for exact
evidence, JS dependency licence policy/inventory, unobserved items and
remaining acceptance gates. The final independent review returned ACCEPT WITH
MINOR NOTES (notes addressed); the user accepted R6B locally on 2026-12-26 and
the separate local application commit `9690144` was created on top of
`04f0a07` (not pushed). R7 (implemented and accepted locally 2026-12-26; final
independent review returned ACCEPT WITH MINOR NOTES and notes were addressed;
local application commit and annotated local `v0.1.0` tag created, not pushed)
declares the MIT project licence in
[`../LICENSE`](../LICENSE), the fail-closed JavaScript dependency licence
policy in [`../tools/check_js_licenses.py`](../tools/check_js_licenses.py) and
[`../docs/adr/0017-r7-portfolio-release.md`](../docs/adr/0017-r7-portfolio-release.md),
third-party notices in
[`../docs/THIRD_PARTY_NOTICES.md`](../docs/THIRD_PARTY_NOTICES.md), and the
checked-in inventory
[`../evals/reports/security/v0_1_1_js_licenses.json`](../evals/reports/security/v0_1_1_js_licenses.json).
Declaring a licence is not publication authorization.

## Local development

Start the API from the repository root:

```sh
uv run lexground serve
```

Then in `web/`:

```sh
pnpm install --frozen-lockfile
pnpm dev
```

Open `http://127.0.0.1:3000`. The Next server binds loopback only (`-H
127.0.0.1 -p 3000`), matching the R6A default allowed origin.

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `NEXT_PUBLIC_LEXGROUND_API_BASE_URL` | `http://127.0.0.1:8000` | Must be a loopback `http(s)` origin with no credentials, path, query or fragment; invalid values fail closed with a plain-text middleware configuration error (the browser client also refuses them). Used by the browser client and CSP `connect-src`. Inlined into the client bundle by Next.js at build time, so changing it requires rebuilding; a mismatch between build-time client value and runtime middleware value fails closed (client URL refusal or CSP `connect-src`). |

`NEXT_TELEMETRY_DISABLED=1` is set in the package scripts. No remote fonts,
images, scripts or analytics are used.

## Dependency policy

`pnpm-workspace.yaml` and `pnpm-lock.yaml` pin the reviewed pnpm 11 settings:
`esbuild`'s install script is explicitly allowed (required by Vitest/Vite),
the transitive `postcss` override resolves to patched `8.5.35` (including
under `next`), and optional `sharp` (Next image optimization, unused by this
UI) is ignored to avoid pulling its platform-native image library. R7 declares
the MIT project licence for original LexGround code/docs in
[`../LICENSE`](../LICENSE) and enforces a fail-closed JavaScript dependency
licence policy in
[`../tools/check_js_licenses.py`](../tools/check_js_licenses.py) (ADR-0017):
production allows MIT, ISC, BSD-2-Clause, BSD-3-Clause, Apache-2.0 and 0BSD,
plus CC-BY-4.0 only for the `caniuse-lite` data package; development-only adds
MIT-0, BlueOak-1.0.0 and MPL-2.0 only for `lightningcss`/`lightningcss-*`.
GPL/AGPL/LGPL/SSPL/EUPL/BUSL, unknown identifiers, `WITH` qualifiers,
malformed/empty expressions and compound expressions containing disallowed or
unknown terms fail closed; optional `sharp` remains excluded. The checked-in
inventory
[`../evals/reports/security/v0_1_1_js_licenses.json`](../evals/reports/security/v0_1_1_js_licenses.json)
records **140 unique packages** (15 production, 125 development-only), with
notices and `caniuse-lite` CC-BY-4.0 attribution in
[`../docs/THIRD_PARTY_NOTICES.md`](../docs/THIRD_PARTY_NOTICES.md).

## Security posture

- Middleware generates a per-request CSP nonce and sets a strict production CSP
  (`default-src 'self'`, nonce + `strict-dynamic` scripts, no `unsafe-inline`, no
  production `unsafe-eval`, `connect-src` limited to `'self'` plus the validated
  loopback API origin) with `nosniff`, `no-referrer`, `DENY` framing and a
  restrictive permissions policy. The root layout reads `headers()` and pages
  are dynamic so rendered script tags carry the request nonce (confirmed in the
  production build/smoke run).
- Document text, questions, answers, claims, quotes and errors are rendered only
  as React text nodes / `<pre>`; no Markdown or HTML rendering, no
  `dangerouslySetInnerHTML`, no document-supplied links or images.
- API requests use `credentials: "omit"`, `redirect: "error"`, no cookies and
  `X-LexGround-CSRF: 1` on every POST. No API proxy is used.
- Recent workflow runs are stored in browser `localStorage` only as bounded hints
  (run ID, document ID, question, timestamp, last seen status); authoritative
  state always comes from `GET /api/v1/workflows/{run_id}`.

## Verification

```sh
pnpm install --frozen-lockfile
pnpm typecheck
pnpm test
pnpm build
pnpm licenses list --json
# from the repository root:
uv run --offline python tools/check_js_licenses.py --verify-report
uv run --offline python tools/check_js_licenses.py  # live pnpm graph required
```

`pnpm test` runs the 41 Node built-in unit tests and the 8 Vitest/Testing
Library component tests. `pnpm audit --prod` requires registry network access;
on the final unchanged lockfile it was user-observed in an online terminal as
**0 vulnerabilities** (the agent shell has no DNS; the pre-override audit had
reported 4 advisories via `next -> postcss 8.4.31`). The live and offline JS
licence checks both passed on 2026-12-26 for the 140-package inventory (15
production, 125 development-only). See `docs/ACCEPTANCE.md` R6B/R7 for exact
evidence and remaining limits (Docker PDF sandbox runtime success and CI were
not observed; R6B final review returned ACCEPT WITH MINOR NOTES with notes
addressed; the user accepted R6B locally on 2026-12-26 and the local
application commit `9690144` was created on top of `04f0a07`, not pushed; R7
was accepted locally 2026-12-26 after final independent review returned ACCEPT
WITH MINOR NOTES with notes addressed, and its local application commit and
annotated local `v0.1.0` tag were created, not pushed).
