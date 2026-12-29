# ADR-0006: Local model candidates and credential/data-handling policy

- **Status:** Accepted (R0)
- **Date:** 2026-12-17

## Context

Local Ollama models are available on the development machine. Choosing a default generation or embedding model without evidence would bias the evaluation and could hide poor grounding/structured-output behaviour in legal extraction tasks. The project also requires strict local-first credential and data handling.

## Decision

1. **Record installed models as candidates, not accepted defaults.** Environment snapshot (2026-12-17, Ollama 0.40.22):
   - `nomic-embed-text:latest` (id `0a109f422b47`, 274 MB, 768-dim embeddings, Apache-2.0, ~2K default context / 8K via `num_ctx`) — candidate embedding model.
   - `gpt-oss:20b` (id `f38aa0c53da5`, 13 GB, Apache-2.0, 128K context, tool/structured output support) — candidate generation model.
   - `glm-4.7-flash:q4_K_M` (id `4475827791a2`, 19 GB, MIT, ~198K context) — alternate candidate.
2. **Defer final model selection** until reproducible evaluations establish retrieval quality (R2), structured-output reliability, grounding accuracy and resource consumption (R3), with run metadata (model tag, Ollama digest, temperature, seed, prompt hash) recorded in eval reports.
3. **Do not download additional models without approval.** Do not add remote model providers or transmit local documents or credentials to remote services.
4. **Model endpoints must be loopback-only.** `LEXGROUND_OLLAMA_HOST` is validated as a loopback http(s) URL at R0; wrapping Ollama around a client that refuses non-loopback hosts is enforced in configuration.
5. **No API keys are required for Ollama.** No plaintext credentials in Git; `.env.example` contains placeholders only; secrets are read from environment variables. No 1Password dependency; no paid API dependency.

## Alternatives considered

| Alternative | Assessment |
|---|---|
| Lock `gpt-oss:20b` as the default now | Premature; structured-output reliability and grounding on legal fixtures unverified |
| Use remote/free-tier APIs | Violates local-first and no-remote-transmission requirements |
| Download a larger model now | Disallowed without approval; resource justification unproven |

## Consequences

- **Positive:** model choices are evidence-driven and reproducible; data stays local; credential surface stays minimal.
- **Trade-offs:** R2/R3 must include adapter/model comparison runs before a default is frozen; test fixtures must make offline tests independent of any model.
- **Limitations:** small local models may hallucinate quotes/pages or fail JSON schemas; the deterministic verifier and abstention rules are the safety boundary, not model trust. Exact structured-output capability per model remains unverified until R3 spike.
