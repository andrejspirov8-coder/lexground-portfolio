# ADR-0001: Python-first vertical slice with CLI and service facade

- **Status:** Accepted (R0)
- **Date:** 2026-12-17

## Context

LexGround needs a reproducible portfolio application demonstrating RAG, deterministic verification, stateful orchestration and evaluation. A web UI or HTTP API before the domain is stable would add surface area (auth, CORS, deployment, concurrency with local stores) without proving the core engineering claims.

## Decision

1. Build a **Python 3.13-first vertical slice** covering ingestion (R1), retrieval (R2), grounded analysis (R3), orchestration and approval (R4) and evaluation/security (R5).
2. Expose functionality through a **CLI** (`lexground`) and a **service facade** (`LexGroundService`) for R1–R5.
3. **Defer FastAPI and the Next.js/TypeScript/Tailwind frontend to R6.** The HTTP layer will wrap the same service facade rather than duplicating logic.
4. Keep the package minimal in R0: validated configuration, CLI skeleton and facade placeholder only; no functional ingestion/retrieval/analysis code.

## Alternatives considered

| Alternative | Why rejected/deferred |
|---|---|
| API-first (FastAPI in R1) | Adds HTTP/serialization/concurrency concerns before domain contracts stabilise; needed only at R6 |
| Monorepo with frontend from day one | Expands dependency surface and review burden; delays the core verification/evaluation work |
| Notebook-only prototype | Weak reproducibility, testing and security posture |

## Consequences

- **Positive:** fast local iteration, offline tests, clear domain contracts before transport concerns.
- **Trade-offs:** the CLI/service facade must remain thin so R6 can reuse it; no browser demo until R6.
- **Limitations:** single-process application until R6; concurrency and API error mapping are not addressed in R0–R5.
