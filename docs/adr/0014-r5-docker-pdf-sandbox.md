# ADR-0014 — Local Docker PDF isolation

**Status** · Implemented in the R5 release candidate; native Linux x86-64
verification and remote CI passed in GitHub Actions run `51142826446` on
temporary pre-acceptance commit `a747405`; R5 was accepted locally on
2026-12-22 and the final local evidence/documentation commit `7132c9b` was
created and pushed. Run `51150746026` on `7132c9b` passed the quality gate and
native Linux verification but failed the security audit on a newly published
dev-only `pypdf` advisory; patch commit `49650a8` (`pypdf 7.3.1`) passed all
three jobs in run `51154102184`.

The service defaults to required isolation. It accepts a local Unix Docker
socket and a full image ID. It uses a fresh Docker client configuration and a
minimal environment for each operation. Each image is built from a digest-pinned
Python 3.13 base and hash-checked wheels exported from the existing lock. The
image contains only the parser modules and six locked Python dependencies.
Source labels tie the image to the four worker modules. The lock label records
the build input. Trust the builder and local daemon when choosing an image ID.

The worker receives PDF bytes and scalar limits without host paths, file
mounts, model endpoints, Docker credentials or data directories. Docker runs it
without external networking, root privileges, extra capabilities or persistent
logs. A temporary 16 MiB filesystem supports temporary files. Docker imposes a
512 MiB memory limit with zero swap and a 32-process limit. The launcher checks
the effective container configuration before attaching input.

The host applies one monotonic deadline to launch and parsing, caps stdout at
8 MiB, checks the exit state, and validates the response. The worker also runs
under Docker's init process so its own deadline can terminate it if the host
application is killed. The host attempts to remove the exact UUID-named
container on completion, failure, or keyboard cancellation. Cleanup has a
separate bound. Uncertain cleanup returns `pdf_sandbox_cleanup_failed` and
prevents persistence.

An abruptly killed host process or unavailable daemon can leave a stopped or
inert container. Once the daemon is reachable, list LexGround parser containers
with `docker container ls --all --filter label=org.lexground.pdf-worker.run`.
After confirming a run is finished, remove its exact container ID. Avoid
removing a worker that belongs to an active ingestion.

`pdf-sandbox-check` starts the configured image and validates PDFium's response
to a fixed malformed PDF. For release evidence, run the real isolation probes
with `R5_PDF_TEST_IMAGE_ID=<image-id> uv run pytest -m e2e tests/test_pdf_sandbox.py`.
The explicit `process-only` mode uses ADR-0013 for trusted synthetic development.

On a trusted, non-emulated Linux x86-64 machine with a local Docker engine,
run the same native gate intended for release automation:

```sh
uv sync --locked
uv run --no-sync python -m tools.verify_r5_native_linux > .venv/r5-native-linux.json
```

The verifier checks the platform and Docker's Linux resource controls, builds
the candidate, validates the preflight against the image and lock, and requires
one executed sandbox test with zero skips. Its JSON records the runner, Docker
version, image ID, lock hash, and test result. Apple Silicon reports
`unsupported_host`. Store the generated JSON outside tracked release evidence
until its result has been reviewed.

The locked Python audit uses `uv 0.14.0` and OSV via
`uv run python -m tools.audit_dependencies`. The output distinguishes findings
from scanner failure. Its scope is Python packages, including the PDFium wrapper.
The image's Debian package inventory can be audited separately with
`uv run python -m tools.audit_pdf_base`. It submits only package names and
versions to OSV. The native PDFium binary needs separate advisory coverage.
The R5 release evidence states which checks were executed.

## Residual risk decision (2026-12-22)

The pinned Debian base image audit reports 98 open tracker matches and one
undetermined match. On 2026-12-22 the user explicitly accepted this residual
risk on a conditional basis: trusted synthetic PDFs only, the local Docker
sandbox required, review every 30 days from acceptance (next due by
2027-01-21), and earlier when upstream fixes land. The decision is recorded in
the R5 candidate evidence. The approved workflow edit pins `uv 0.14.0` and adds
a separate `security-audit` job plus a `native-linux-verify` job to
`.github/workflows/ci.yml`. The security-audit job passes
`--baseline evals/reports/security/r5_accepted_debian_baseline.json` to
`tools.audit_pdf_base`: exact accepted `(package, version, advisory_id)` entries
return `accepted_findings` (exit 0), while a new advisory ID, changed package
version, baseline error or scanner failure fails the job. The native job runs
`tools.verify_r5_native_linux`.

On 2026-12-22, GitHub Actions run `51142826446` on temporary pre-acceptance
commit `a7474050a9aa4fb85dc0b7013c25e07fcad5cf75` completed success for all
three jobs: `Quality gate (offline)`, `Security audit (OSV, network)`, and
`Native Linux x86-64 PDF sandbox verification`. The native job JSON reported
`status: passed`, host Linux `x86_64`, kernel `7.0.0-1024-azure`, Docker
`29.4.2`, preflight `sandbox_ready: true`, image architecture `amd64`, lock
SHA-256 `6f1aaa83fccb00c7c33b89cadc62544903f3391fe5472c64e5f654b333290f80`
matching `uv.lock` at that run, and sandbox test `passed: 1`, `skipped: 0`
(JUnit SHA-256 `0ea11c55cca397ccf1da03599cc9997605cc92a110f46b43f9273dad6d3d7501`).
The live baseline audit against Docker/OSV passed in that run; offline tests
and a direct evaluation of the recorded 99 advisories also verify the gate
semantics locally. A subsequent run (`51150746026`) on final R5 commit
`7132c9b` failed only the Python dependency audit on newly published OSV
advisory `GHSA-vxwm-8m4v-3m2w` / `CVE-2026-150312` in dev-only `pypdf 6.21.4`
(fixed in `7.2.0`); the local post-acceptance patch updates dev-only `pypdf` to
`7.3.1` and changes `uv.lock` (new SHA-256
`fe2b0e7c10f6703bf87c1c510299ebb4b3f89e1775e13f4185ed8e0c6dee29ad`). Patch
commit `49650a8` passed all three jobs in GitHub Actions run `51154102184` on
Linux `x86_64` (native JSON `status: passed`, `sandbox_test.passed: 1`,
`skipped: 0`, Docker `29.4.2`, image architecture `amd64`, image lock SHA-256
`fe2b0e7c...29ad`). The review due date (2027-01-21) is a manual governance
obligation and is not mechanically enforced by the gate.

## Reduced reader runtime (2026-12-27)

The v0.1.1 worker uses the pinned Python image to install hash-checked
wheels. A second stage starts empty. It contains the interpreter, its standard
library with the OpenSSL and SQLite extensions removed, the parser, its
dependencies, the selected Debian libraries and the inventory utility.
The host application retains its own database and TLS support. All previous
runtime isolation limits still apply.

The library list drives both the runtime copy and the exported Debian
package records. The inventory includes base-files for operating system
metadata and dpkg for the package query executable. Python and PDFium
require separate coverage. The Docker isolation test checks the expected
source package set and searches the runtime for the excluded libraries.
A Dockerfile change invalidates the launcher's cached image. Operators who
supply an explicit image ID must use the freshly built worker.

The connected scan identified 26 matches already covered by the R5 risk
decision. The same 30-day review interval and restricted scope apply.
[Verification record](../ACCEPTANCE.md#vulnerability-checks)
