# LexGround

**Local-first, source-grounded legal document intelligence.**

LexGround is an independent AI engineering portfolio project that demonstrates how contract-review workflows can combine retrieval-augmented generation (RAG), deterministic source verification and explicit human approval. It operates on synthetic legal PDFs and local models.

[Project overview (PDF)](https://drive.google.com/file/d/1M5hMlfToV16d8UIoExEdim0csH6ecwbM/view) · [52-second walkthrough](https://drive.google.com/file/d/1e4yUSTRXRYqScdY43v_JXjDGCS-Za_On/view) · [Architecture](docs/ARCHITECTURE.md) · [Evaluation](docs/EVALUATION.md)

> Research and portfolio prototype. Synthetic documents only. Not legal advice, an autonomous decision system, or a production legal service.

## Why it exists

Legal document questions require a source trail, not just plausible prose. LexGround makes the distinction between an authentic quotation and a complete, semantically correct answer explicit. A reviewer can inspect page-level citations, approve or reject the exact draft, and only then finalise a report.

## What the application does

- **Ingest:** extract bounded text from synthetic PDFs in an isolated Docker worker; preserve document hashes, pages and character offsets.
- **Retrieve:** use lexical SQLite FTS5 or local Qdrant semantic search, scoped to a single document and independently checked against source provenance.
- **Analyse:** generate schema-validated findings with a local Ollama model; abstain when evidence is insufficient.
- **Verify:** check quotations deterministically against the supplied source, without equating citation validity with legal or semantic correctness.
- **Review:** use LangGraph to pause for explicit, version-bound human approval; reject stale approvals and block report finalisation before approval.
- **Inspect:** use a local FastAPI service and Next.js interface to review citations, retrieval results and draft status.

## Architecture

```mermaid
flowchart TD
  A[Synthetic PDF] --> B[Bounded PDF extraction]
  B --> C[Page and chunk provenance]
  C --> D[(SQLite + Qdrant)]
  Q[Question] --> E[Document-scoped retrieval]
  D --> E
  E --> F[Local Ollama generation]
  F --> G[Structured findings and citation verification]
  G --> H{Human review with LangGraph}
  H -->|Approve exact draft| I[Finalised report]
  H -->|Reject| J[Rejected draft]
  G -->|Insufficient evidence| K[Abstain]
```

| Layer | Technologies |
|---|---|
| Application and API | Python 3.13, Pydantic, FastAPI |
| Retrieval | Qdrant embedded, SQLite FTS5 |
| Local models | Ollama; explicitly configured model |
| Orchestration | LangGraph, SQLite workflow checkpoint / review ledger |
| Interface | Next.js, TypeScript, Tailwind CSS |
| Engineering | uv, pnpm, pytest, Ruff, mypy, Docker, GitHub Actions |

## Measured evidence

The following results are historical evaluations and verification of the **source development candidate**, not new production benchmarks.

| Check | Observed result |
|---|---|
| Semantic retrieval | 100% Recall@5 on 36 held-out, answerable synthetic questions |
| Retrieval isolation | Zero cross-document leaks on the 80-query retrieval benchmark |
| Grounded answer evaluation | 7/10 complete answers on the original held-out set; all 4 unanswerable questions abstained |
| v0.1.1 local verification | 480 offline tests passed; live-model test and Docker boundary/recovery test also passed |
| Synthetic inputs | 21 PDFs reproducible byte-for-byte |
| Source development CI | Offline quality, network security audit and native Linux x86-64 PDF sandbox jobs passed |

The small synthetic benchmarks do not establish accuracy on real contracts. The recorded walkthrough illustrates human review and a repeat of the same ten answerable questions; it is not an independent generalisation benchmark. See the [evaluation protocol and limitations](docs/EVALUATION.md), [retrieval report](evals/reports/retrieval/r2_retrieval.json), [recorded Docker demo](evals/reports/demo/v0_1_1.json), and [acceptance evidence](docs/ACCEPTANCE.md#v011-local-candidate).

## Run locally

Requirements: macOS or Linux, `uv` with Python 3.13, a running local Docker engine, Ollama with an installed model, and Node.js / pnpm for the web interface. No paid API credentials are required. Review the [configuration template](.env.example) before running.

From the repository root:

```sh
./lexground config-check
./lexground pdf-sandbox-check
LEXGROUND_GENERATION_MODEL=gpt-oss:20b ./lexground demo
```

The demo uses a bundled synthetic NDA and a temporary data directory. It requires the specified local generation model; select an installed model explicitly. It demonstrates blocking finalisation before approval, recording approval and finalising a report. The launcher can prepare the pinned local Docker reader image; the optional process-only reader is for trusted synthetic development only.

Run the local API and then start the web app in a second terminal:

```sh
uv run lexground serve --host 127.0.0.1 --port 8000
```

```sh
cd web
pnpm install --frozen-lockfile
pnpm dev
```

Open `http://127.0.0.1:3000`. Follow the [web setup guide](web/README.md). Never bind the application to a public network: the authority model assumes one local OS user.

### Reproduce the current Docker demo

```sh
LEXGROUND_PDF_SANDBOX_MODE=required ./lexground pdf-sandbox-check
export LEXGROUND_PDF_SANDBOX_IMAGE_ID='sha256:REPLACE_WITH_THE_RETURNED_HASH'
LEXGROUND_PDF_SANDBOX_MODE=required uv run --offline python -m tools.report_demo \
  --model gpt-oss:20b --output .venv/demo-rerun.json
```

Confirm the reader reports `sandbox_ready=true` and replace the image hash placeholder with the returned value. Use a fresh output location for each evaluation run.

## Engineering checks

```sh
uv lock --check
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -m "not llm and not e2e and not slow"
uv run python tools/scan_secrets.py
uv run python tools/check_licenses.py
uv run python -m tools.verify_package_contents
uv run python tools/check_js_licenses.py --verify-report
```

Web verification: `pnpm typecheck`, `pnpm test`, and `pnpm build` in `web/` after a locked install. Live-model and Docker tests are opt-in. The [CI workflow](.github/workflows/ci.yml) and [package provenance](docs/PORTFOLIO_SNAPSHOT.md) describe what is tested and what remains unverified.

## Security and limitations

- Documents are untrusted data; model output never grants approval. The service validates document identity, citations and review state.
- The default PDF worker is isolated using Docker; process-only mode shares the host account's access and is not the release default.
- Only local loopback services are supported; there is no authentication or multi-user/cloud security model. Do not upload real client contracts.
- Text-based PDFs only: no OCR or general table/layout guarantees. Retrieval and citation accuracy do not establish completeness.
- Dependency audits have residual risks, including previously accepted Debian base-image advisories. See the [recorded audit](evals/reports/security/v0_1_1_audits.json) and [release notes](docs/RELEASE_NOTES.md). There is no independent security certification.

## Documentation and licence

- [Product requirements](docs/PRD.md), [architecture](docs/ARCHITECTURE.md) and [design decisions](docs/adr/)
- [Threat model](docs/THREAT_MODEL.md), [evaluation](docs/EVALUATION.md), [release notes](docs/RELEASE_NOTES.md)
- [Portfolio snapshot provenance](docs/PORTFOLIO_SNAPSHOT.md) (sanitised source snapshot; original development history remains private)
- [MIT licence](LICENSE) for original source and documentation; [third-party notices](docs/THIRD_PARTY_NOTICES.md) apply separately.
