/** TypeScript mirrors of the accepted R6A `/api/v1` JSON contracts. */

export type RetrievalMethod = "lexical" | "semantic";
export type IndexState = "pending" | "indexing" | "ready" | "failed";
export type AnalysisStatus =
  | "answered"
  | "abstained"
  | "generation_failed"
  | "verification_failed";
export type AbstentionReason =
  | "no_evidence"
  | "insufficient_evidence"
  | "contradictory_evidence"
  | "outside_document_scope"
  | "citation_verification_failed";
export type CitationStatus =
  | "exact_match"
  | "normalized_match"
  | "quote_not_found"
  | "invalid_reference"
  | "page_mismatch"
  | "ambiguous_match"
  | "quote_too_short"
  | "outside_context"
  | "document_scope_violation";
export type RunStatus =
  | "queued"
  | "analyzing"
  | "needs_review"
  | "abstained"
  | "failed"
  | "approved"
  | "rejected"
  | "finalized";

export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
  };
}

export interface HealthResponse {
  status: "ok";
  version: string;
}

export interface SandboxStatus {
  mode: "process-only" | "required";
  sandbox_ready: boolean;
  backend?: string;
  image_id?: string;
  image_architecture?: string;
  image_lock_sha256?: string;
  memory_bytes?: number;
  swap_bytes?: number;
  pids_limit?: number;
  read_only?: boolean;
  network?: string;
}

export interface ParserInfo {
  name: "pypdfium2";
  version: string;
  pdfium_version: string | null;
}

export interface DocumentMetadata {
  title: string | null;
  author: string | null;
  subject: string | null;
  keywords: string | null;
  creator: string | null;
  producer: string | null;
  creation_date: string | null;
  modification_date: string | null;
  original_filename: string;
  file_size_bytes: number;
}

export interface DocumentSummary {
  doc_id: string;
  sha256: string;
  page_count: number;
  parser: ParserInfo;
  metadata: DocumentMetadata;
  ingested_at: string;
}

export interface Page {
  page_no: number;
  text: string;
  char_start: number;
  char_end: number;
}

export interface IngestedDocument extends DocumentSummary {
  pages: Page[];
  text: string;
}

export interface IndexStatus {
  doc_id: string;
  state: IndexState;
  ready: boolean;
  chunk_count: number;
  point_count: number | null;
  embedding_model: string | null;
  model_digest: string | null;
  dimensions: number | null;
  chunker_version: string | null;
  chunk_config_fingerprint: string | null;
  embedding_config_fingerprint: string | null;
  last_error_code: string | null;
  updated_at: string | null;
}

export interface RetrievalHit {
  rank: number;
  score: number;
  chunk_id: string;
  doc_id: string;
  page_no: number;
  page_char_start: number;
  page_char_end: number;
  char_start: number;
  char_end: number;
  sha256: string;
  text: string;
}

export interface RetrievalResponse {
  doc_id: string;
  method: RetrievalMethod;
  top_k: number;
  query_sha256: string;
  score_kind: "cosine_similarity" | "bm25_negated";
  embedding_model: string | null;
  model_digest: string | null;
  hits: RetrievalHit[];
}

export interface GenerationOptions {
  temperature: number;
  seed: number;
  max_predict: number;
  num_ctx: number;
  stream: false;
  think: false;
}

export interface GenerationAttempt {
  attempt: number;
  outcome: string;
  error_code: string | null;
  duration_seconds: number;
  eval_count: number | null;
  prompt_eval_count: number | null;
  done_reason: string | null;
}

export interface GenerationMetadata {
  status: "not_called" | "succeeded" | "failed";
  model: string | null;
  model_digest: string | null;
  server_version: string | null;
  model_digest_kind: string | null;
  descriptor_sha256: string | null;
  context_length: number | null;
  capabilities: string[];
  options: GenerationOptions;
  prompt_version: string;
  prompt_sha256: string;
  schema_sha256: string;
  attempts: GenerationAttempt[];
  parsing_failures: number;
  generation_seconds: number;
  eval_count: number | null;
  prompt_eval_count: number | null;
  done_reason: string | null;
  failure_stage: string | null;
  failure_code: string | null;
}

export interface EvidenceSummary {
  evidence_id: string;
  chunk_id: string;
  page_no: number;
  page_char_start: number;
  page_char_end: number;
  char_start: number;
  char_end: number;
  sha256: string;
  text_chars: number;
  retrieval_rank: number;
  retrieval_score: number;
  retrieval_method: "semantic" | "lexical" | "full_document";
  trimmed_chars: number;
}

export interface OmittedEvidence {
  chunk_id: string;
  page_no: number;
  retrieval_rank: number;
  reason: "context_budget" | "duplicate_chunk" | "overlapping_passage";
  char_count: number;
}

export interface RetrievalMetadata {
  method: "semantic" | "lexical" | "full_document";
  top_k: number;
  query_sha256: string;
  score_kind: "cosine_similarity" | "bm25_negated" | "not_applicable";
  returned_hits: number;
  evidence_included: number;
  evidence_omitted: number;
  budget_chars: number;
  used_chars: number;
  remaining_chars: number;
  evidence: EvidenceSummary[];
  omitted: OmittedEvidence[];
}

export interface CitationSpan {
  page_no: number;
  page_char_start: number;
  page_char_end: number;
  char_start: number;
  char_end: number;
}

export interface VerifiedCitation {
  citation_id: string;
  status: CitationStatus;
  verified: boolean;
  review_required: boolean;
  doc_id: string;
  chunk_id: string;
  page_no: number;
  quote: string;
  verified_doc_id: string | null;
  match_method: string | null;
  page_char_start: number | null;
  page_char_end: number | null;
  char_start: number | null;
  char_end: number | null;
  matched_text: string | null;
  normalized_quote_sha256: string | null;
  detail_code: string;
  found_pages: number[];
  candidate_spans: CitationSpan[];
}

export interface VerifiedClaim {
  claim_id: string;
  text: string;
  supported_by_verified_citations: boolean;
  citations: VerifiedCitation[];
}

export interface VerificationSummary {
  total_citations: number;
  verified_citations: number;
  review_required: number;
  status_counts: Record<string, number>;
}

export interface TimingMetadata {
  retrieval_seconds: number;
  generation_seconds: number;
  verification_seconds: number;
  total_seconds: number;
}

export interface AnalysisResult {
  schema_version: "lexground.analysis.v1";
  doc_id: string;
  question_sha256: string;
  status: AnalysisStatus;
  abstained: boolean;
  abstention_reason: AbstentionReason | null;
  answer: string | null;
  claims: VerifiedClaim[];
  verified_citations: VerifiedCitation[];
  verification_results: VerifiedCitation[];
  rejected_claims: VerifiedClaim[];
  error_code: string | null;
  error_message: string | null;
  generation: GenerationMetadata;
  retrieval: RetrievalMetadata;
  verification: VerificationSummary;
  timing: TimingMetadata;
  analyzed_at: string;
}

export interface ReviewRecord {
  run_id: string;
  reviewer: string;
  decision: "approve" | "reject";
  draft_sha256: string;
  decided_at: string;
}

export interface RunView {
  schema_version: "lexground.workflow.v1";
  run_id: string;
  doc_id: string;
  question_sha256: string;
  method: RetrievalMethod;
  status: RunStatus;
  created_at: string;
  analysis: AnalysisResult | null;
  draft_sha256: string | null;
  review: ReviewRecord | null;
  finalized_at: string | null;
  error_code: string | null;
}

export interface IndexRequest {
  rebuild?: boolean;
}

export interface RetrieveRequest {
  query: string;
  top_k?: number;
  method?: RetrievalMethod;
}

export interface AnalyzeRequest {
  question: string;
  top_k?: number;
  method?: RetrievalMethod;
  max_context_chars?: number;
  max_prompt_chars?: number;
  temperature?: number;
  seed?: number;
  max_predict?: number;
  num_ctx?: number;
  max_retries?: number;
  timeout_seconds?: number;
}

export interface WorkflowCreateRequest {
  doc_id: string;
  question: string;
  method?: RetrievalMethod;
  run_id?: string;
}

export interface ReviewRequest {
  reviewer: string;
  decision: "approve" | "reject";
  draft_sha256: string;
}
