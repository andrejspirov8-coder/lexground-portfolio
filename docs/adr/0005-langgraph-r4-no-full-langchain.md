# ADR-0005: Introduce LangGraph at R4; full LangChain only if justified

- **Status:** Accepted (R0)
- **Date:** 2026-12-17

## Context

LexGround needs stateful orchestration and a resumable human-approval step (R4). The brief lists LangGraph and LangChain, but most R1–R3 work (PDF parsing, chunking, HTTP calls to local Ollama, deterministic verification) is plain Python and does not benefit from chain/agent abstractions. Extra abstraction layers obscure determinism and expand dependency surface.

## Decision

1. **Do not introduce LangGraph before R4.** R1–R3 use plain Python functions and thin adapters (`ports.py` protocols).
2. **Introduce LangGraph in R4** for the workflow graph, explicit run states, SQLite checkpointing (`AsyncSqliteSaver` in a separate SQLite DB), bounded retries and `interrupt()`-based human approval.
3. **Do not require the full LangChain framework** (chains, agents, toolkits). Use direct Ollama HTTP/client calls for R2/R3 structured output. Add `langchain-ollama` or other LangChain components only if a specific requirement justifies it, documented in a new ADR.
4. Pin exact versions at introduction and verify current official APIs (LangGraph 1.x interrupt/resume APIs changed from older tutorials).

## Alternatives considered

| Alternative | Assessment |
|---|---|
| LangGraph from R1 | Premature; adds dependency and state machinery before any workflow exists |
| Full LangChain chains/agents | Hides prompts/control flow, complicates deterministic testing and security review; unnecessary for single model calls |
| Hand-rolled state machine in R4 | Possible, but loses checkpoint/resume primitives and is the project's stated orchestration showcase; LangGraph is appropriate at R4 |
| Custom durable queue | Over-engineered for single-user local app; rejected |

## Consequences

- **Positive:** minimal dependencies in R1–R3; deterministic core stays framework-free; orchestration introduced when it adds value.
- **Trade-offs:** an explicit adapter boundary is needed between LangGraph nodes and domain logic; LangGraph API knowledge must be re-verified at R4 implementation.
- **Limitations:** R4 will pin specific LangGraph/langgraph-checkpoint-sqlite versions; API compatibility on Python 3.13 must be verified at that time.
