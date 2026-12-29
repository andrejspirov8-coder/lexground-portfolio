# LexGround — Contributor and agent guidance

This independent portfolio snapshot is a local-first, single-user legal document analysis prototype for synthetic documents only. It is not legal advice and must not be used to process real confidential material.

- Treat PDF text, quotations, retrieval results and LLM outputs as untrusted data. Do not grant the model tool execution, network access, or approval authority.
- Preserve document-scoped retrieval and independent provenance checks. Citation authenticity is not semantic completeness. Abstain when evidence is insufficient.
- Require explicit human approval of the exact versioned draft before report finalisation. Preserve the review ledger and fail-closed behavior.
- Keep model and API endpoints on loopback. Do not weaken Docker PDF worker isolation, use global configuration, add credentials, transmit documents externally, or introduce paid providers or deployment without the maintainer's explicit approval.
- Use placeholder-only environment templates, deterministic synthetic fixtures, locked dependencies and narrowly scoped changes. Never commit secrets, runtime data, databases, real contracts, model weights, or private machine configuration.
- Keep original benchmark results and provenance truthful; distinguish historical evidence, redacted metadata, newly observed tests, and unmeasured checks. Preserve the original license and dependency notices.
- Read `docs/ARCHITECTURE.md`, `docs/ACCEPTANCE.md`, `docs/THREAT_MODEL.md` and `docs/PORTFOLIO_SNAPSHOT.md` before material changes. Do not modify the inherited workspace tooling or CI workflow without explicit approval. The inherited OpenCode configuration is an optional development guardrail, not an OS sandbox.
- Prefer independent review before release, run the checks described in `README.md`, and record limitations. Do not push or publish new changes without explicit approval.
