# ADR-0003: SQLite for application persistence; Qdrant local embedded behind a VectorIndex interface

- **Status:** Accepted (R0, per approving decision)
- **Date:** 2026-12-17

## Context

LexGround needs a system of record for documents, metadata, execution history, findings, citation checks and human review decisions, plus vector retrieval for R2. The development machine has Docker available, but the product is local-first and explicitly should avoid redundant frameworks and databases.

## Decision

1. **SQLite** is the application persistence layer: document metadata, pages/chunks, execution history (runs), findings, citation checks, review decisions and append-only audit trail. Use WAL mode and migrations; restrict file/directory permissions.
2. **Qdrant local embedded** (`QdrantClient(path=...)`) is the **primary vector index** for R2, behind a minimal `VectorIndex` interface (add, query with document filter, delete by document, health/info).
3. **Qdrant server / Docker is not required** for the local single-user slice.
4. **`sqlite-vec` is deferred.** Do **not** implement redundant vector-store adapters; only one vector-index implementation is maintained unless a specific requirement justifies another.
5. The LangGraph checkpointer (R4) will use a **separate SQLite database** to keep workflow internals separate from domain audit data.

## Documented Qdrant local-mode properties and limitations

- Path-based embedded mode runs in-process; no server or Docker.
- Exclusive **non-blocking file lock**: only one process can open a storage path; a second opener fails. Future multi-worker FastAPI deployment (R6) must account for single-process ownership of the vector store.
- Exact brute-force search in local mode; payload indexes are generally ignored (except limited text index scoring cases) and a warning is emitted above ~20,000 points. Acceptable for a small local synthetic corpus; revisit if scale grows.
- Document-scoped retrieval is still enforced by query filter on `document_id` **and** a post-retrieval allowlist/hash assertion (fail closed).

## Alternatives considered

| Alternative | Assessment |
|---|---|
| sqlite-vec | Keeps vectors in one SQLite file and is attractive for simplicity, but pre-v1 maturity and the approving decision chose Qdrant local embedded as primary; explicitly deferred rather than duplicated |
| Qdrant server in Docker | Unnecessary operational burden for single-user local-first slice; deferred/not planned |
| NumPy in-memory/exact index | Too ad hoc for persistence and future growth; rejected |
| Postgres/pgvector | Heavyweight external service; rejected |

## Consequences

- **Positive:** approved vector engine; single-process simplicity; no server/database container; SQLite keeps domain state transactional and auditable.
- **Trade-offs:** two storage technologies (SQLite + Qdrant storage files); Qdrant local lock constrains concurrency; backup must cover both.
- **Limitations:** no server-mode features (distributed, payload index acceleration at scale); performance beyond ~20k points must be measured if the corpus grows.
