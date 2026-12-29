# Finishing LexGround

**27 December 2026 · Local handoff**

The local portfolio milestone is complete. R0–R7 are accepted locally, and
the `v0.1.0` tag marks `ce452d5`. The final patch passed 480 offline Python
tests, the live model and Docker tests, and 49 web tests. The original demo ran with reduced PDF isolation.
Both versions passed the default Docker workflow. See the [candidate results](../../ACCEPTANCE.md#v011-local-candidate).

| Goal | Where to stop |
|---|---|
| Demonstrate the project locally | Complete step 1 and save the result. |
| Prepare a version to share | Complete steps 2–4 as one approved follow-up. |
| Publish the source | Complete step 5 with separate permission. The app still runs locally. |

## 1. Prove the default setup works

- [x] Start with the accepted version, a running local Docker engine and the
  installed local models used for the demo. Docker runs the PDF reader in
  isolation. Use only bundled synthetic files. Run these checks from the
  project root. The offline install requires cached Python packages.

  ```sh
  LEXGROUND_PDF_SANDBOX_MODE=required ./lexground pdf-sandbox-check
  uv run --offline python -m tools.verify_clean_install --offline-sync --model gpt-oss:20b
  ```

- [x] Check that Docker reports ready. In the clean copy, confirm setup,
  isolation, six-page PDF import, demo and tests all pass. Record the version,
  Docker image ID, model, demo run ID and results. A skipped phase leaves
  this check open. If setup fails, identify the first failing phase and
  repeat it after fixing the prerequisite.
- [x] Use a fresh local data directory. Configure `gpt-oss:20b` for answers
  and `nomic-embed-text:latest` for search with the [recorded prefixes](../../../README.md#L117).
  Start the local service with `LEXGROUND_PDF_SANDBOX_MODE=required ./lexground serve`.
  In a second terminal in `web/`, run `pnpm install --frozen-lockfile`,
  `pnpm build` and `pnpm start` in order. Open `http://127.0.0.1:3000`
  and confirm the app shows Docker is ready.
- [x] Upload [nda_01.pdf](../../../evals/datasets/corpus_v1/pdfs/nda_01.pdf),
  build the search index and ask “What is the confidentiality period?”
  Compare the quote on page 5 with the answer. Check both the five-year
  term and the clause covering information disclosed before expiry.
- [x] Confirm the app blocks finalization before approval. Reject a draft
  and check it stays closed. In a separate run, review the cited text,
  approve the matching draft, finalize it and reload the page to confirm
  the decision persists.

**Done when** a reviewer can repeat the workflow with Docker enabled and
confirm that only the approved draft reaches the final report.

## 2. Prepare a small release patch

- [x] Prepare the patch locally under the proposed version.
  The working version is `v0.1.1` because `v0.1.0` identifies the accepted code.
  Record the checks below in [ACCEPTANCE.md](../../ACCEPTANCE.md).
- [x] In `pyproject.toml`, select one exact, tested version of `hatchling`,
  the Python package builder. Check its licence separately because the
  project licence scan covers installed dependencies. Align the package
  version, `src/lexground/__init__.py`, the locked dependencies in `uv.lock`
  and the release notes with the candidate version. Verify a fresh build
  with Python 3.13 using `uv build`.
- [x] If the web package or lockfile changes, regenerate its licence
  inventory with `tools/check_js_licenses.py` and check the notices and
  `tests/test_js_licenses.py` against the new inputs.
- [x] Keep the original [R7 demo](../../../evals/reports/demo/r7_demo.json)
  as historical evidence. Its tests compare the saved report with
  `pyproject.toml`, `uv.lock`, the Python source and the web package files.
  Repeat the Docker check from step 1. Set `LEXGROUND_PDF_SANDBOX_IMAGE_ID`
  to the returned `image_id` for the report and tests. Generate a new report
  under a new filename to preserve the checked-in candidate report.

  ```sh
  export LEXGROUND_PDF_SANDBOX_IMAGE_ID='sha256:REPLACE_WITH_THE_RETURNED_HASH'
  LEXGROUND_PDF_SANDBOX_MODE=required uv run --offline python -m tools.report_demo --model gpt-oss:20b --output .venv/demo-rerun.json
  ```

- [x] Update `tests/test_report_demo.py` to verify the original report against
  its recorded file hash and the new report against the current files. Keep
  the checks for tampering, citations and premature finalization.

**Done when** the package builds with the exact selected tool, version
displays agree and the new demo evidence matches the proposed release.

## 3. Verify the proposed version

- [x] Repeat step 1 on the patched version. Run the
  [R7 verification commands](../../ACCEPTANCE.md#L810) for code quality,
  offline tests, secret scans, licences and package contents. Verify all
  21 synthetic PDFs reproduce byte for byte. Run the two opt-in tests below
  with the installed model and the Docker image ID from step 1. Record each
  result separately and investigate any skip. If Docker uses a custom
  socket, set `R5_PDF_TEST_SOCKET` to the same local path.

  ```sh
  RUN_LEXGROUND_LLM=1 TEST_LEXGROUND_MODEL=gpt-oss:20b uv run --offline pytest -q -m llm
  R5_PDF_TEST_IMAGE_ID="$LEXGROUND_PDF_SANDBOX_IMAGE_ID" uv run --offline pytest -q -m e2e
  ```

- [x] In `web/`, run `pnpm install --frozen-lockfile`, `pnpm typecheck`,
  `pnpm test`, `pnpm build` for the local web checks.
- [x] Complete `pnpm audit --prod`. The connected scan found zero production advisories.
- [x] Run the web checks locally for this release. Adding a web job to the
  protected GitHub workflow is a separate follow-up.
- [x] Run the [connected Python and Docker checks](../../ACCEPTANCE.md#vulnerability-checks).
  Rebuild the PDF reader without OpenSSL and SQLite and check the new image.
  The final scan matched 26 accepted advisories and found zero new entries.
  See the [saved audit](../../../evals/reports/security/v0_1_1_audits.json).
  Review the [accepted findings](../../adr/0014-r5-docker-pdf-sandbox.md#L69)
  by **21 January 2027**, or sooner if fixes arrive. Check that the decision
  is current at release time. Investigate new findings and scanner failures
  before proceeding.

**Done when** the results identify the version tested, each required check
passed and any accepted limitations are recorded.

## 4. Review and close the local release

- [x] Update the [project state](../../PROJECT_STATE.md), acceptance record
  and [release notes](../../RELEASE_NOTES.md) with observed results.
  Keep the human review requirement visible. In the [saved evaluation](../../EVALUATION.md#L216),
  three of ten answers omitted terms despite correct citations.
- [x] Obtain independent review and address the two documentation notes.
- [x] Complete the authorized local handoff after verification. Record the
  resulting commit ID in the handoff message. Check the version with
  `git log -1 --oneline` and the working tree with `git status --short`.

**Done when** the reviewed version can be demonstrated locally and its
release notes describe what was tested. This is the stopping point for a
private handoff.

## 5. Publish only if requested

- [ ] Review everything queued for GitHub. At planning time the local branch
  was four commits ahead of the last recorded private branch, including an
  OpenCode configuration change.
- [x] Resolve the [six rule discrepancies](../../adr/0007-opencode-workspace-security.md#L47).
  A configuration reload restored all six. Three live checks passed. See the
  [observed results](../../ACCEPTANCE.md#opencode-verification-on-27-december-2026).
- [ ] With approval for that specific push, update private `main`. Confirm
  GitHub ran the quality, dependency audit and native Linux PDF checks on
  the exact commit. Require the Linux result to show one pass and zero
  skips. Check the web job too if added. Record the run link. If a fix changes
  the commit, repeat the affected checks and obtain approval for the new push.
- [ ] Obtain separate approval for a new tag and for the publication
  destination. Project rules permit only `git push origin main` for an
  approved push. Tag distribution requires a separately agreed method.
  Verify the published source matches the tested commit and repeat the
  quickstart from a fresh copy.

**Done when** a reader can obtain the approved version, run the synthetic
demo locally and verify its cited page and approval history.
