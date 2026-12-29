# LexGround — Third-party notices

LexGround's original source code and documentation are licensed under the MIT
License in the repository root (`LICENSE`, copyright 2026 LexGround
contributors). That license does not replace the licenses of third-party
dependencies, which remain under their own terms and retain their own
copyright notices.

This notice covers the JavaScript dependency graph in `web/pnpm-lock.yaml`
under the policy in [ADR-0017](adr/0017-r7-portfolio-release.md). The complete
machine-readable inventory, including every development-only package, is
recorded in
[`evals/reports/security/v0_1_1_js_licenses.json`](../evals/reports/security/v0_1_1_js_licenses.json)
and can be rechecked with `uv run --offline python tools/check_js_licenses.py`.
Python dependencies are locked in `uv.lock` and checked by
`tools/check_licenses.py`; they remain under their respective licenses and
reviewed exceptions (ADR-0008, ADR-0010, ADR-0012).

## Production JavaScript dependencies

These 15 unique packages (macOS arm64 installation; 10 MIT, 1 Apache-2.0,
1 BSD-3-Clause, 1 ISC, 1 0BSD, 1 CC-BY-4.0 data) ship in the production web
dependency graph after optional `sharp` is ignored. Each package's full
license text and copyright notice are distributed with the package in the
locked install (`web/node_modules/.pnpm/`).

| Package | Version | License |
|---|---:|---|
| `@next/env` | 15.5.31 | MIT |
| `@next/swc-darwin-arm64` | 15.5.31 | MIT |
| `@swc/helpers` | 0.5.15 | Apache-2.0 |
| `caniuse-lite` | 1.0.30001835 | CC-BY-4.0 (data; attribution below) |
| `client-only` | 0.0.1 | MIT |
| `nanoid` | 3.3.20 | MIT |
| `next` | 15.5.31 | MIT |
| `picocolors` | 1.1.1 | ISC |
| `postcss` | 8.5.35 | MIT |
| `react` | 19.3.1 | MIT |
| `react-dom` | 19.3.1 | MIT |
| `scheduler` | 0.28.0 | MIT |
| `source-map-js` | 1.3.0 | BSD-3-Clause |
| `styled-jsx` | 5.1.6 | MIT |
| `tslib` | 2.9.1 | 0BSD |

The Next.js platform binary (`@next/swc-darwin-arm64`) is listed for this
macOS arm64 lockfile installation; other platforms install the corresponding
`@next/swc-*` binary under the same MIT license.

### CC-BY-4.0 attribution (`caniuse-lite`)

`caniuse-lite` browser-support data is licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
Attribution: `caniuse-lite` (version 1.0.30001835) by Ben Briggs and
contributors, based on browser-compatibility data from
[Can I Use](https://caniuse.com) by Alexis Deveria and contributors
(<https://github.com/browserslist/caniuse-lite>). The full CC BY 4.0 license
text is included with the package (`caniuse-lite/LICENSE`). No endorsement by
the original authors is implied.

## Development-only JavaScript exceptions

Development-only packages are not part of the production runtime. Most are
permissively licensed (MIT, ISC, BSD, Apache-2.0, 0BSD) under the production
allowlist; the following reviewed exceptions are permitted only outside
production by the JS policy:

| Package | Version | License | Scope note |
|---|---:|---|---|
| `@csstools/color-helpers` | 5.1.0 | MIT-0 | Development-only CSS tooling |
| `graceful-fs` | 4.2.12 | BlueOak-1.0.0 | Development-only transitive package |
| `lightningcss` | 1.33.0 | MPL-2.0 | Development-only CSS build tool |
| `lightningcss-darwin-arm64` | 1.33.0 | MPL-2.0 | Development-only platform binary for `lightningcss` |

`MPL-2.0` is weak, file-level copyleft and is accepted only for dev-only
`lightningcss` packages by ADR-0017; their source is available at
<https://github.com/parcel-bundler/lightningcss> and the complete MPL-2.0 text
is distributed with the packages. GPL, AGPL, LGPL, SSPL, EUPL, BUSL, unknown
identifiers, `WITH` qualifiers, malformed/empty expressions and compound
expressions containing any disallowed or unknown term fail the JS license
check; production also rejects the development-only exceptions and `MPL-2.0`
outside `lightningcss*`, while `CC-BY-4.0` is accepted only for
`caniuse-lite`. Optional `sharp`/libvips (LGPL-3.0-or-later) remains excluded
from the resolved graph by `web/pnpm-workspace.yaml`.

## Python dependencies

The Python runtime, development and PDF-worker dependencies locked in
`uv.lock` (70 installed distributions checked by `tools/check_licenses.py`)
remain under their own licenses, including MIT, BSD-2-Clause, BSD-3-Clause,
Apache-2.0, ISC, PSF-2.0, 0BSD, CC0-1.0, Zlib and the documented reviewed
MPL-2.0 exceptions: `certifi` (runtime) and `pathspec` (dev-only), plus
`meteorjson 3.13.0` only for its exact reviewed compound expression
`MPL-2.0 AND (Apache-2.0 OR MIT)` in `tools/check_licenses.py` (ADR-0012).
Full license texts and notices are distributed with the installed packages in
`.venv`; `pypdfium2` also bundles PDFium and dependency license files. The
Python build backend uses Hatchling 1.33.0 (MIT, verified from its installed
package metadata) in an isolated build environment. The exact version
is specified in `pyproject.toml`. Its distribution includes `LICENSE.txt`.

## Isolated PDF reader

The v0.1.1 Docker build copies the Debian runtime libraries and their package
copyright notices into the reader. It includes the notices for `dpkg-query`
and the OS release data. See the [runtime source inventory](../evals/reports/security/v0_1_1_audits.json)
and [reader packaging decision](adr/0014-r5-docker-pdf-sandbox.md#reduced-reader-runtime-2026-12-27).
