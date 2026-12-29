# ADR-0011 — Grounded analysis and source-span verification

**Status** · Accepted locally in R3.

## Decisions

- Keep the command line and service facade. Analyze one document by ID using verified R2 hits. SQLite normalized page text is authoritative. R3 does not persist analysis history or change the storage schema.
- Admit whole budgeted passages in retrieval order, deduplicate page overlaps with recorded trim counts, and record omitted hits. Citations may only use the exact visible portion of a retrieved chunk. Budgets cover source characters, rendered prompt characters and the Ollama context/output window. Any request over the rendered budget fails before generation.
- Use the existing HTTP and Pydantic dependencies. Ollama must report the explicitly named local model with its digest, completion capability and runtime version. Send fixed system instructions and escaped JSON data separately, bind no tools, disable proxy and redirect handling and request no prompt truncation or context shifting. Cap response bodies. Trust is limited to the configured local Ollama daemon and its installed model files.
- Parse the model draft strictly. Generate the displayed answer from accepted claims only. Render an abstention using application-owned text. Empty retrieval and total budget omission abstain before contacting generation. Missing, insufficient, contradictory and out-of-scope evidence may also trigger a claim-free model abstention. Invalid citations withhold the entire answer as `verification_failed`. Provider and parse failures use `generation_failed`. Bounded retries apply to transient provider and draft parsing failures.
- Calculate page and document character offsets from source text, using reversible mapping for Unicode and layout normalization. Accept an exact or documented normalized match only after re-slicing the authoritative text and checking the visible passage. Ambiguous matches within the cited chunk fail closed. Normalized matches include the original source slice and a review flag. An ellipsis can match literal source punctuation, never join disconnected spans.
- Score passage authenticity separately from meaning. Freeze the benchmark and policy before candidate runs. Compare all-chunk direct generation and retrieved-context generation with shared B/C outputs, scoring both quality and coverage. Keep the R1 and R2 reports byte-identical.

## Consequences

A genuine quote may support a different conclusion from the one the model drew. Synthetic rubric results estimate performance on this benchmark. Rejected diagnostics contain untrusted draft text. The application cannot enact document instructions, execute tools or grant approval. Model behaviour and local provider availability still affect answer quality and coverage.


## Opt-in oMLX generation

The service can select an oMLX generation adapter with explicit configuration.
Ollama remains the default provider and continues to handle embeddings. The
adapter only accepts the loopback server and a model that the server reports
as local and non-distributed, without an external engine. It sends a
tool-free nonstreaming request with strict JSON schema, caps the input and
output budget, and requires complete, model-matching assistant output with token
counts. The shared HTTP transport disables redirects and environment proxies.

oMLX does not expose a content digest. Runtime metadata distinguishes a
model-descriptor fingerprint from an operator-supplied artifact-manifest
fingerprint. The fingerprinting command reads the selected model's top-level
weights, configuration, tokenizer and code files without running them.
The runtime trusts the installed local server and model settings.
The oMLX development evaluation uses the original R3 prompt and schema hashes,
records separate results and leaves the original held-out report intact.
