# ADR-0012 — Local review and report finalization

**Status** · Accepted locally in R4.

## Scope

A run answers one question about a previously ingested synthetic document.
The existing R3 service handles retrieval, generation, and source verification.
Semantic retrieval uses the document's existing R2 index. Lexical retrieval
uses SQLite text search. The existing `analyze` command still produces a
standalone analysis result. The R4 commands govern approved report output.

## Workflow and authority

- LangGraph calls the R3 service in one node. Only a verified answer reaches
  the separate review interrupt. The graph checkpoint stores a run ID and
  routing state. Analysis and review content live in the workflow database.
- `AsyncSqliteSaver` uses `workflow/checkpoints.sqlite3` and synchronous
  checkpoint durability. The ledger in `workflow/runs.sqlite3` is authoritative
  for the sealed analysis, append-only decision, and finalization timestamp.
  Both databases are separate from the R1–R3 document database.
- A draft fingerprint is SHA-256 of canonical JSON with
  `schema_version=lexground.report.v1`, the run ID, and the complete R3
  analysis in JSON mode. That analysis includes the source quotations, page
  positions, and retrieval and generation metadata. The reviewer supplies the
  fingerprint from the displayed draft. Review and finalization each recheck
  the stored content against its fingerprint. Changing the content requires a
  new run and a new review.
- A local operator explicitly records a reviewer label, decision, run ID and
  timestamp. The operating system account is the trust boundary. The label is
  locally supplied and carries no authentication claim. An operator with
  direct database write access can circumvent local application controls.
- A process lock serializes workflow writes. The review decision and
  finalization are recorded transactionally. Repeating the same decision or
  finalization returns the existing result. A conflicting decision is blocked.
  If a process stops after the decision is saved and before the checkpoint is
  saved, the decision ledger retains authority and a repeated review can replay
  the graph transition without inserting a second decision.
- For a caller-supplied run ID, repeating the same start request can resume a
  saved checkpoint. A sealed analysis is reused. A prior incomplete model
  attempt is marked failed so recovery cannot silently call the model again.
  The raw question is removed from the workflow ledger once analysis terminates.
- R4 gives the analysis 300 seconds to produce a reviewable result. It adds
  no retry cycle around R3 or around the verifier. On deadline, the run is
  sealed as failed and late results cannot open review. A synchronous worker
  can finish its bounded local call after the deadline, so the deadline does
  not promise immediate CLI process exit.
- Hosted tracing is disabled explicitly. Checkpoints use restricted
  deserialization and no pickle fallback. Document text and model replies
  remain untrusted. No model call has review, filesystem, or tool permissions.

## Dependencies

The project pins LangGraph 1.3.5, the SQLite checkpointer 3.2.0, aiosqlite
0.22.1 and LangSmith 0.18.0. LangSmith is used to turn off tracing. The lockfile
captures every transitive version. `sqlite-vec` is a checkpointer dependency.
R2 still uses embedded Qdrant for vector retrieval. The licence gate recognizes
the exact legacy package metadata for distro and sqlite-vec. The user approved
a version-and-expression-specific exception for meteorjson 3.13.0.

The implementation follows the local checkpoint and restart semantics in
the [LangGraph interrupt documentation](https://docs.langchain.com/oss/python/langgraph/interrupts)
and the [SQLite checkpointer package documentation](https://pypi.org/project/langgraph-checkpoint-sqlite/).
