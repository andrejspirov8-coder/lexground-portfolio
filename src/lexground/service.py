"""Use-case facade for LexGround.

R1 exposes deterministic synthetic PDF ingestion through the service boundary.
R2 adds page-bounded chunking, explicit local embedding configuration through
Ollama, embedded Qdrant local-mode vector indexing, SQLite FTS5 lexical
retrieval and document-scoped semantic retrieval with provenance validation.
R3 adds source-grounded analysis with explicit local generation configuration,
strict structured output, deterministic citation verification and first-class
abstention. No LangGraph orchestration or approval workflow exists yet.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast

from pydantic import ValidationError

from lexground.analyze.context import build_evidence_context, retrieval_metadata
from lexground.analyze.models import (
    AnalysisError,
    AnalysisOptions,
    AnalysisRequest,
    AnalysisResult,
    validate_question,
)
from lexground.analyze.omlx import OmlxFindingModel
from lexground.analyze.pipeline import (
    build_generation_failed_result,
    build_pre_generation_abstention,
    finalize_draft_result,
    generate_draft,
    identity_failure_metadata,
    not_called_metadata,
    resolve_generation_identity,
    timing_metadata,
)
from lexground.analyze.prompt import build_prompt
from lexground.analyze.provider import FindingModel, OllamaFindingModel
from lexground.chunking import chunk_document, validate_chunks_for_document
from lexground.config import Settings
from lexground.embeddings import (
    EmbeddingProvider,
    OllamaEmbeddingProvider,
    validate_embedding_vectors,
)
from lexground.index.lifecycle import error_message, reconcile_locked
from lexground.index.qdrant import QdrantLocalVectorIndex
from lexground.index.vector_index import (
    COLLECTION_NAME,
    VectorIndex,
    VectorPoint,
    point_id_for_chunk,
)
from lexground.models import DocumentSummary, ErrorCode, IngestedDocument, IngestError
from lexground.pdf import (
    build_ingested_document,
    read_pdf_bytes,
    sanitize_original_filename,
    validate_pdf_bytes,
    validate_pdf_filename,
)
from lexground.pdf_sandbox import parse_in_sandbox
from lexground.pdf_subprocess import parse_in_worker
from lexground.retrieval_models import (
    Chunk,
    ChunkingConfig,
    DocumentIndexRecord,
    EmbeddingConfig,
    EmbeddingIdentity,
    IndexState,
    IndexStatus,
    RetrievalError,
    RetrievalResponse,
    VectorIndexMeta,
    sha256_text,
    validate_document_id,
    validate_query,
    validate_retrieval_method,
    validate_top_k,
)
from lexground.retrieve import (
    lexical_retrieve,
    validate_and_rank_hits,
)
from lexground.storage import QDRANT_DIRNAME, SQLiteStore
from lexground.verify.abstain import deterministic_abstention_reason

EmbeddingProviderFactory = Callable[[Settings], EmbeddingProvider]
GenerationProviderFactory = Callable[[Settings], FindingModel]
VectorIndexFactory = Callable[[Path, str], VectorIndex]
Clock = Callable[[], datetime]


def _default_vector_index_factory(path: Path, collection_name: str) -> VectorIndex:
    return QdrantLocalVectorIndex(path=path, collection_name=collection_name)


class LexGroundService:
    """Facade boundary for LexGround use cases."""

    def __init__(
        self,
        settings: Settings,
        *,
        embedding_provider_factory: EmbeddingProviderFactory | None = None,
        generation_provider_factory: GenerationProviderFactory | None = None,
        vector_index_factory: VectorIndexFactory | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._settings = settings
        self._store = SQLiteStore(settings.data_dir)
        self._embedding_provider_factory = (
            embedding_provider_factory or self._default_embedding_provider
        )
        self._generation_provider_factory = (
            generation_provider_factory or self._default_generation_provider
        )
        self._vector_index_factory = vector_index_factory or _default_vector_index_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    @property
    def settings(self) -> Settings:
        return self._settings

    def ingest_file(self, source: str | Path) -> IngestedDocument:
        """Validate, extract and persist a synthetic text-based PDF."""
        data = read_pdf_bytes(source, max_bytes=self._settings.max_pdf_bytes)
        return self._ingest_validated_data(data, sanitize_original_filename(source))

    def ingest_bytes(self, data: bytes, *, original_filename: str) -> IngestedDocument:
        """Validate, extract and persist in-memory synthetic PDF upload bytes.

        The filename is validated only for a ``.pdf`` extension and sanitized
        to an inert metadata value; it is never used as a filesystem path.
        """
        validate_pdf_filename(original_filename)
        validated = validate_pdf_bytes(data, max_bytes=self._settings.max_pdf_bytes)
        return self._ingest_validated_data(validated, sanitize_original_filename(original_filename))

    def _ingest_validated_data(self, data: bytes, original_filename: str) -> IngestedDocument:
        if self._settings.pdf_sandbox_mode == "required":
            parsed = parse_in_sandbox(data, settings=self._settings)
        else:
            parsed = parse_in_worker(
                data,
                max_pages=self._settings.max_pdf_pages,
                timeout=self._settings.pdf_parse_timeout_seconds,
            )
        document = build_ingested_document(
            data,
            parsed,
            original_filename=original_filename,
        )
        return self._store.save_document(document, data)

    def get_document(self, doc_id: str) -> IngestedDocument | None:
        """Return a persisted document and its page provenance, if present."""
        return self._store.get_document(doc_id)

    def list_documents(self) -> list[DocumentSummary]:
        """Return content-free persisted document summaries in ingestion order."""
        return self._store.list_documents()

    # ------------------------------------------------------------------
    # R2 indexing, status and retrieval
    # ------------------------------------------------------------------

    def index_document(self, doc_id: str, *, rebuild: bool = False) -> IndexStatus:
        """Build or rebuild the document-scoped semantic vector index."""
        try:
            return self._index_document(doc_id, rebuild=rebuild)
        except IngestError as exc:
            raise RetrievalError(exc.code, exc.message) from exc

    def get_index_status(self, doc_id: str) -> IndexStatus:
        """Report the persisted index lifecycle state for one document."""
        try:
            return self._get_index_status(doc_id)
        except IngestError as exc:
            raise RetrievalError(exc.code, exc.message) from exc

    def retrieve(
        self,
        doc_id: str,
        query: str,
        *,
        top_k: int = 5,
        method: str = "semantic",
    ) -> RetrievalResponse:
        """Retrieve ranked source-grounded hits from one explicit document."""
        try:
            return self._retrieve(doc_id, query, top_k=top_k, method=method)
        except IngestError as exc:
            raise RetrievalError(exc.code, exc.message) from exc

    def analyze(
        self,
        doc_id: str,
        question: str,
        *,
        top_k: int | None = None,
        method: str | None = None,
        max_context_chars: int | None = None,
        max_prompt_chars: int | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        max_predict: int | None = None,
        num_ctx: int | None = None,
        max_retries: int | None = None,
        timeout_seconds: float | None = None,
    ) -> AnalysisResult:
        """Run bounded source-grounded analysis over one explicit document."""
        try:
            validated_id = validate_document_id(doc_id)
        except RetrievalError as exc:
            raise AnalysisError(exc.code, exc.message) from exc
        request = AnalysisRequest(doc_id=validated_id, question=validate_question(question))
        question_text = request.question
        options = _analysis_options(
            self._settings,
            top_k=top_k,
            method=method,
            max_context_chars=max_context_chars,
            max_prompt_chars=max_prompt_chars,
            temperature=temperature,
            seed=seed,
            max_predict=max_predict,
            num_ctx=num_ctx,
            max_retries=max_retries,
            timeout_seconds=timeout_seconds,
        )
        configured_model = self._require_generation_model()
        document = self._get_document_or_raise_analysis(validated_id)
        started = time.perf_counter()
        retrieval_started = time.perf_counter()
        retrieval = self._retrieve_for_analysis(validated_id, question_text, options)
        retrieval_seconds = max(0.0, time.perf_counter() - retrieval_started)
        chunking_config = self._chunking_config()
        try:
            chunks = self._store.get_chunks(validated_id)
            validate_chunks_for_document(document, chunks, chunking_config)
        except (IngestError, RetrievalError) as exc:
            raise AnalysisError(exc.code, exc.message) from exc
        context = build_evidence_context(
            document=document,
            chunks=chunks,
            retrieval=retrieval,
            budget_chars=options.max_context_chars,
        )
        prompt = build_prompt(question_text, context, options)
        if len(prompt.system) + len(prompt.user) > options.max_prompt_chars:
            raise AnalysisError(
                ErrorCode.ANALYSIS_PROMPT_TOO_LARGE,
                "Rendered analysis prompt exceeds the configured prompt character budget.",
            )
        question_sha = sha256_text(question_text)
        analyzed_at = self._now()
        pre_reason = deterministic_abstention_reason(context)
        if pre_reason is not None:
            return build_pre_generation_abstention(
                doc_id=document.doc_id,
                question_sha256=question_sha,
                reason=pre_reason,
                context=context,
                returned_hits=len(retrieval.hits),
                metadata=not_called_metadata(
                    None,
                    prompt=prompt,
                    options=options,
                    configured_model=configured_model,
                ),
                timing=timing_metadata(
                    started_perf=started,
                    retrieval_seconds=retrieval_seconds,
                    generation_seconds=0.0,
                ),
                analyzed_at=analyzed_at,
            )
        provider = self._create_generation_provider()
        try:
            resolution = resolve_generation_identity(
                provider,
                configured_model=configured_model,
                options=options,
                prompt=prompt,
            )
            if resolution.failure_code is not None or resolution.identity is None:
                metadata = identity_failure_metadata(
                    resolution,
                    prompt=prompt,
                    options=options,
                )
                retrieval_meta = retrieval_metadata(
                    context,
                    returned_hits=len(retrieval.hits),
                )
                timing = timing_metadata(
                    started_perf=started,
                    retrieval_seconds=retrieval_seconds,
                    generation_seconds=0.0,
                )
                return build_generation_failed_result(
                    doc_id=document.doc_id,
                    question_sha256=question_sha,
                    retrieval=retrieval_meta,
                    metadata=metadata,
                    error_code=resolution.failure_code or ErrorCode.GENERATION_FAILED,
                    error_message=resolution.failure_message or "Generation failed.",
                    timing=timing,
                    analyzed_at=analyzed_at,
                )
            outcome = generate_draft(
                provider,
                identity=resolution.identity,
                prompt=prompt,
                options=options,
            )
            return finalize_draft_result(
                document=document,
                chunks=chunks,
                context=context,
                returned_hits=len(retrieval.hits),
                question_sha256=question_sha,
                options=options,
                outcome=outcome,
                retrieval_seconds=retrieval_seconds,
                started_perf=started,
                analyzed_at=analyzed_at,
            )
        finally:
            provider.close()

    def _index_document(self, doc_id: str, *, rebuild: bool) -> IndexStatus:
        validated_id = validate_document_id(doc_id)
        document = self._get_document_or_raise(validated_id)
        chunking_config = self._chunking_config()
        self._require_embedding_model()
        provider = self._create_embedding_provider()
        try:
            embedding_config = self._build_embedding_config(provider)
            index = self._open_vector_index()
            try:
                now = self._now()
                existing_meta: VectorIndexMeta | None
                if rebuild:
                    index.delete_collection()
                    self._store.reset_index_tables()
                    existing_meta = None
                else:
                    report = reconcile_locked(
                        store=self._store,
                        index=index,
                        now=now,
                    )
                    if report.global_error is not None:
                        raise RetrievalError(
                            report.global_error,
                            error_message(report.global_error),
                        )
                    existing_meta = report.meta
                if existing_meta is not None:
                    self._assert_meta_compatible(
                        existing_meta,
                        embedding_config,
                        chunking_config,
                    )
                else:
                    self._create_collection_and_meta(
                        index=index,
                        embedding_config=embedding_config,
                        chunking_config=chunking_config,
                        now=now,
                    )
                chunks = chunk_document(document, chunking_config)
                validate_chunks_for_document(document, chunks, chunking_config)
                points = self._embed_chunks(provider, embedding_config, chunks)
                self._store.set_indexing(
                    validated_id,
                    embedding_config=embedding_config,
                    chunking_config=chunking_config,
                    now=self._now(),
                )
                try:
                    index.delete_document(validated_id)
                    index.upsert_document(validated_id, points)
                    stored_points = index.count_document(validated_id)
                    if stored_points != len(points):
                        raise RetrievalError(
                            ErrorCode.INDEX_INCOMPLETE,
                            "Vector index did not store the complete chunk set.",
                        )
                    self._store.complete_index(
                        validated_id,
                        chunks,
                        embedding_config=embedding_config,
                        chunking_config=chunking_config,
                        now=self._now(),
                    )
                except Exception as exc:
                    mapped = self._coerce_error(exc)
                    with contextlib.suppress(RetrievalError):
                        index.delete_document(validated_id)
                    with contextlib.suppress(RetrievalError, IngestError):
                        self._store.mark_index_failed(
                            validated_id,
                            mapped.code.value,
                            now=self._now(),
                        )
                    raise mapped from exc
                record = self._store.get_index_record(validated_id)
                if record is None:
                    raise RetrievalError(
                        ErrorCode.INDEX_ERROR,
                        "Completed index state could not be read.",
                    )
                return self._status_from_record(validated_id, record, point_count=len(points))
            finally:
                index.close()
        finally:
            provider.close()

    def _create_collection_and_meta(
        self,
        *,
        index: VectorIndex,
        embedding_config: EmbeddingConfig,
        chunking_config: ChunkingConfig,
        now: datetime,
    ) -> None:
        created = False
        try:
            index.ensure_collection(embedding_config.dimensions)
            created = True
            meta = VectorIndexMeta.create(
                collection_name=COLLECTION_NAME,
                embedding=embedding_config,
                chunking=chunking_config,
                now=now,
            )
            self._store.save_vector_index_meta(meta)
        except Exception:
            if created:
                with contextlib.suppress(RetrievalError):
                    index.delete_collection()
            raise

    def _embed_chunks(
        self,
        provider: EmbeddingProvider,
        embedding_config: EmbeddingConfig,
        chunks: list[Chunk],
    ) -> list[VectorPoint]:
        points: list[VectorPoint] = []
        batch_size = self._settings.embedding_batch_size
        for offset in range(0, len(chunks), batch_size):
            batch = chunks[offset : offset + batch_size]
            inputs = [embedding_config.document_prefix + chunk.text for chunk in batch]
            vectors = provider.embed(inputs)
            validated = validate_embedding_vectors(
                vectors,
                expected_count=len(batch),
                expected_dimensions=embedding_config.dimensions,
            )
            for chunk, vector in zip(batch, validated, strict=True):
                points.append(
                    VectorPoint(
                        point_id=point_id_for_chunk(chunk.chunk_id),
                        vector=tuple(vector),
                        payload={
                            "doc_id": chunk.doc_id,
                            "chunk_id": chunk.chunk_id,
                            "page_no": chunk.page_no,
                            "page_char_start": chunk.page_char_start,
                            "page_char_end": chunk.page_char_end,
                            "char_start": chunk.char_start,
                            "char_end": chunk.char_end,
                            "sha256": chunk.sha256,
                        },
                    )
                )
        return points

    # ------------------------------------------------------------------
    # Internal status implementation
    # ------------------------------------------------------------------

    def _get_index_status(self, doc_id: str) -> IndexStatus:
        validated_id = validate_document_id(doc_id)
        self._get_document_or_raise(validated_id)
        record = self._store.get_index_record(validated_id)
        if record is not None and record.state in {
            IndexState.READY,
            IndexState.INDEXING,
        }:
            qdrant_path = self._vector_index_path()
            if qdrant_path.exists() or qdrant_path.is_symlink():
                index = self._open_vector_index()
                try:
                    reconcile_locked(
                        store=self._store,
                        index=index,
                        now=self._now(),
                    )
                finally:
                    index.close()
            else:
                code = (
                    ErrorCode.INDEX_INCOMPLETE
                    if record.state is IndexState.READY
                    else ErrorCode.INDEX_INTERRUPTED
                )
                self._store.mark_index_failed(
                    validated_id,
                    code.value,
                    now=self._now(),
                )
            record = self._store.get_index_record(validated_id)
        return self._status_from_record(validated_id, record)

    def _status_from_record(
        self,
        doc_id: str,
        record: DocumentIndexRecord | None,
        *,
        point_count: int | None = None,
    ) -> IndexStatus:
        if record is None:
            return IndexStatus(
                doc_id=doc_id,
                state=IndexState.PENDING,
                ready=False,
                chunk_count=0,
                point_count=None,
            )
        ready = record.state is IndexState.READY
        return IndexStatus(
            doc_id=record.doc_id,
            state=record.state,
            ready=ready,
            chunk_count=record.chunk_count,
            point_count=(
                point_count if point_count is not None else (record.chunk_count if ready else None)
            ),
            embedding_model=record.embedding_model,
            model_digest=record.model_digest,
            dimensions=record.dimensions,
            chunker_version=record.chunker_version,
            chunk_config_fingerprint=record.chunk_config_fingerprint,
            embedding_config_fingerprint=record.embedding_config_fingerprint,
            last_error_code=record.last_error_code,
            updated_at=record.updated_at,
        )

    # ------------------------------------------------------------------
    # Internal retrieval implementation
    # ------------------------------------------------------------------

    def _retrieve(
        self,
        doc_id: str,
        query: str,
        *,
        top_k: int,
        method: str,
    ) -> RetrievalResponse:
        validated_id = validate_document_id(doc_id)
        normalized_query = validate_query(query)
        validated_top_k = validate_top_k(top_k)
        validated_method = validate_retrieval_method(method)
        document = self._get_document_or_raise(validated_id)
        chunking_config = self._chunking_config()
        if validated_method == "lexical":
            return lexical_retrieve(
                store=self._store,
                document=document,
                chunking_config=chunking_config,
                query=normalized_query,
                top_k=validated_top_k,
            )
        self._require_embedding_model()
        provider = self._create_embedding_provider()
        try:
            embedding_config = self._build_embedding_config(provider)
            qdrant_path = self._vector_index_path()
            if not qdrant_path.exists() and not qdrant_path.is_symlink():
                raise self._missing_vector_index_error(validated_id)
            index = self._open_vector_index()
            try:
                now = self._now()
                report = reconcile_locked(
                    store=self._store,
                    index=index,
                    now=now,
                )
                if report.global_error is not None:
                    raise RetrievalError(
                        report.global_error,
                        error_message(report.global_error),
                    )
                failed_code = report.failed_docs.get(validated_id)
                if failed_code is not None:
                    if failed_code is ErrorCode.INDEX_INTERRUPTED:
                        raise RetrievalError(
                            ErrorCode.INDEX_NOT_READY,
                            "Document indexing was interrupted; re-index the document.",
                        )
                    raise RetrievalError(
                        failed_code,
                        error_message(failed_code),
                    )
                record = self._store.get_index_record(validated_id)
                if record is None or record.state is not IndexState.READY:
                    raise RetrievalError(
                        ErrorCode.INDEX_NOT_READY,
                        "Document index is not ready for semantic retrieval.",
                    )
                meta = report.meta
                if meta is None:
                    raise RetrievalError(
                        ErrorCode.INDEX_INCOMPLETE,
                        error_message(ErrorCode.INDEX_INCOMPLETE),
                    )
                self._assert_retrieval_compatible(
                    meta,
                    embedding_config,
                    chunking_config,
                )
                chunks = self._store.get_chunks(validated_id)
                if len(chunks) != record.chunk_count:
                    raise RetrievalError(
                        ErrorCode.INDEX_INCOMPLETE,
                        "Stored index chunks are incomplete.",
                    )
                validate_chunks_for_document(document, chunks, chunking_config)
                raw_vectors = provider.embed([embedding_config.query_prefix + normalized_query])
                query_vectors = validate_embedding_vectors(
                    raw_vectors,
                    expected_count=1,
                    expected_dimensions=embedding_config.dimensions,
                )
                candidate_count = index.count_document(validated_id)
                if candidate_count != record.chunk_count or candidate_count <= 0:
                    self._fail_index_incomplete(index, validated_id)
                    raise RetrievalError(
                        ErrorCode.INDEX_INCOMPLETE,
                        "Vector index does not contain the complete document point set.",
                    )
                raw_hits = index.query(
                    query_vectors[0],
                    validated_id,
                    candidate_count,
                )
                hits = validate_and_rank_hits(
                    store=self._store,
                    document=document,
                    chunking_config=chunking_config,
                    meta=meta,
                    chunks=chunks,
                    raw_hits=raw_hits,
                    expected_candidates=candidate_count,
                    top_k=validated_top_k,
                    now=self._now(),
                )
                return RetrievalResponse(
                    doc_id=document.doc_id,
                    method="semantic",
                    top_k=validated_top_k,
                    query_sha256=sha256_text(normalized_query),
                    score_kind="cosine_similarity",
                    embedding_model=embedding_config.model,
                    model_digest=embedding_config.model_digest,
                    hits=hits,
                )
            finally:
                index.close()
        finally:
            provider.close()

    def _missing_vector_index_error(self, doc_id: str) -> RetrievalError:
        record = self._store.get_index_record(doc_id)
        if record is None or record.state is IndexState.PENDING:
            return RetrievalError(
                ErrorCode.INDEX_NOT_READY,
                "Document has not been indexed for semantic retrieval.",
            )
        if record.state is IndexState.INDEXING:
            with contextlib.suppress(RetrievalError):
                self._store.mark_index_failed(
                    doc_id,
                    ErrorCode.INDEX_INTERRUPTED.value,
                    now=self._now(),
                )
            return RetrievalError(
                ErrorCode.INDEX_NOT_READY,
                "Document indexing was interrupted; re-index the document.",
            )
        if record.state is IndexState.FAILED:
            return RetrievalError(
                ErrorCode.INDEX_NOT_READY,
                "Document index is in a failed state; re-index the document.",
            )
        with contextlib.suppress(RetrievalError):
            self._store.mark_index_failed(
                doc_id,
                ErrorCode.INDEX_INCOMPLETE.value,
                now=self._now(),
            )
        return RetrievalError(
            ErrorCode.INDEX_INCOMPLETE,
            error_message(ErrorCode.INDEX_INCOMPLETE),
        )

    def _fail_index_incomplete(self, index: VectorIndex, doc_id: str) -> None:
        with contextlib.suppress(RetrievalError):
            index.delete_document(doc_id)
        with contextlib.suppress(RetrievalError):
            self._store.mark_index_failed(
                doc_id,
                ErrorCode.INDEX_INCOMPLETE.value,
                now=self._now(),
            )

    # ------------------------------------------------------------------
    # Configuration / provider / compatibility helpers
    # ------------------------------------------------------------------

    def _default_embedding_provider(self, settings: Settings) -> EmbeddingProvider:
        if settings.embedding_model is None:
            raise RetrievalError(
                ErrorCode.EMBEDDING_MODEL_NOT_CONFIGURED,
                "Embedding model is not configured; set LEXGROUND_EMBEDDING_MODEL.",
            )
        return OllamaEmbeddingProvider(
            host=settings.ollama_host,
            model=settings.embedding_model,
            timeout_seconds=settings.embedding_timeout_seconds,
            max_batch_size=settings.embedding_batch_size,
        )

    def _default_generation_provider(self, settings: Settings) -> FindingModel:
        if settings.generation_model is None:
            raise AnalysisError(
                ErrorCode.GENERATION_MODEL_NOT_CONFIGURED,
                "Generation model is not configured; set LEXGROUND_GENERATION_MODEL.",
            )
        if settings.generation_provider == "omlx":
            return OmlxFindingModel(
                host=settings.omlx_host,
                model=settings.generation_model,
                model_sha256=settings.omlx_model_sha256,
                timeout_seconds=settings.generation_timeout_seconds,
            )
        return OllamaFindingModel(
            host=settings.ollama_host,
            model=settings.generation_model,
            timeout_seconds=settings.generation_timeout_seconds,
        )

    def _create_generation_provider(self) -> FindingModel:
        try:
            return self._generation_provider_factory(self._settings)
        except AnalysisError:
            raise
        except Exception as exc:
            raise AnalysisError(
                ErrorCode.GENERATION_PROVIDER_ERROR,
                "Generation provider could not be initialized.",
            ) from exc

    def _retrieve_for_analysis(
        self,
        doc_id: str,
        question: str,
        options: AnalysisOptions,
    ) -> RetrievalResponse:
        try:
            return self._retrieve(
                doc_id,
                question,
                top_k=options.top_k,
                method=options.retrieval_method,
            )
        except RetrievalError as exc:
            raise AnalysisError(exc.code, exc.message) from exc
        except IngestError as exc:
            raise AnalysisError(exc.code, exc.message) from exc

    def _get_document_or_raise_analysis(self, doc_id: str) -> IngestedDocument:
        document = self._store.get_document(doc_id)
        if document is None:
            raise AnalysisError(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "Document was not found.",
            )
        return document

    def _require_generation_model(self) -> str:
        model = self._settings.generation_model
        if model is None:
            raise AnalysisError(
                ErrorCode.GENERATION_MODEL_NOT_CONFIGURED,
                "Generation model is not configured; set LEXGROUND_GENERATION_MODEL.",
            )
        return model

    def _create_embedding_provider(self) -> EmbeddingProvider:
        try:
            return self._embedding_provider_factory(self._settings)
        except RetrievalError:
            raise
        except Exception as exc:
            raise RetrievalError(
                ErrorCode.EMBEDDING_PROVIDER_ERROR,
                "Embedding provider could not be initialized.",
            ) from exc

    def _build_embedding_config(self, provider: EmbeddingProvider) -> EmbeddingConfig:
        configured_model = self._require_embedding_model()
        identity: EmbeddingIdentity = provider.identity()
        if identity.model != configured_model:
            raise RetrievalError(
                ErrorCode.EMBEDDING_INVALID_RESPONSE,
                "Embedding provider identity does not match the configured model.",
            )
        return EmbeddingConfig.from_identity(
            identity,
            document_prefix=self._settings.embedding_document_prefix,
            query_prefix=self._settings.embedding_query_prefix,
        )

    def _require_embedding_model(self) -> str:
        model = self._settings.embedding_model
        if model is None:
            raise RetrievalError(
                ErrorCode.EMBEDDING_MODEL_NOT_CONFIGURED,
                "Embedding model is not configured; set LEXGROUND_EMBEDDING_MODEL.",
            )
        return model

    def _chunking_config(self) -> ChunkingConfig:
        try:
            return ChunkingConfig(
                max_chars=self._settings.chunk_max_chars,
                overlap_chars=self._settings.chunk_overlap_chars,
            )
        except ValidationError as exc:
            raise RetrievalError(
                ErrorCode.INVALID_CONFIGURATION,
                "Invalid chunking configuration.",
            ) from exc

    def _assert_meta_compatible(
        self,
        meta: VectorIndexMeta,
        embedding_config: EmbeddingConfig,
        chunking_config: ChunkingConfig,
    ) -> None:
        if meta.embedding_config_fingerprint != embedding_config.config_fingerprint:
            raise RetrievalError(
                ErrorCode.INDEX_CONFIG_MISMATCH,
                "Vector index was built with a different embedding configuration; "
                "rebuild the index explicitly.",
            )
        if meta.chunk_config_fingerprint != chunking_config.config_fingerprint:
            raise RetrievalError(
                ErrorCode.INDEX_CONFIG_MISMATCH,
                "Vector index was built with a different chunking configuration; "
                "rebuild the index explicitly.",
            )

    def _assert_retrieval_compatible(
        self,
        meta: VectorIndexMeta,
        embedding_config: EmbeddingConfig,
        chunking_config: ChunkingConfig,
    ) -> None:
        if meta.embedding_config_fingerprint != embedding_config.config_fingerprint:
            raise RetrievalError(
                ErrorCode.INDEX_CONFIG_MISMATCH,
                "Current embedding configuration differs from the stored index.",
            )
        if meta.chunk_config_fingerprint != chunking_config.config_fingerprint:
            raise RetrievalError(
                ErrorCode.INDEX_CONFIG_MISMATCH,
                "Current chunking configuration differs from the stored index.",
            )

    def _get_document_or_raise(self, doc_id: str) -> IngestedDocument:
        document = self._store.get_document(doc_id)
        if document is None:
            raise RetrievalError(
                ErrorCode.DOCUMENT_NOT_FOUND,
                "Document was not found.",
            )
        return document

    def _vector_index_path(self) -> Path:
        return self._settings.data_dir / QDRANT_DIRNAME

    def _open_vector_index(self) -> VectorIndex:
        self._store.prepare_directories()
        try:
            return self._vector_index_factory(
                self._vector_index_path(),
                COLLECTION_NAME,
            )
        except RetrievalError:
            raise
        except Exception as exc:
            raise RetrievalError(
                ErrorCode.INDEX_ERROR,
                "Vector index could not be opened.",
            ) from exc

    def _now(self) -> datetime:
        return self._clock()

    @staticmethod
    def _coerce_error(exc: Exception) -> RetrievalError:
        if isinstance(exc, RetrievalError):
            return exc
        if isinstance(exc, IngestError):
            return RetrievalError(exc.code, exc.message)
        return RetrievalError(
            ErrorCode.INDEX_ERROR,
            "Document indexing failed.",
        )


def _analysis_options(
    settings: Settings,
    *,
    top_k: int | None,
    method: str | None,
    max_context_chars: int | None,
    max_prompt_chars: int | None,
    temperature: float | None,
    seed: int | None,
    max_predict: int | None,
    num_ctx: int | None,
    max_retries: int | None,
    timeout_seconds: float | None,
) -> AnalysisOptions:
    try:
        return AnalysisOptions(
            top_k=top_k if top_k is not None else settings.analysis_top_k,
            retrieval_method=cast(
                Literal["semantic", "lexical"],
                method if method is not None else settings.analysis_retrieval_method,
            ),
            max_context_chars=(
                max_context_chars
                if max_context_chars is not None
                else settings.analysis_max_context_chars
            ),
            max_prompt_chars=(
                max_prompt_chars
                if max_prompt_chars is not None
                else settings.analysis_max_prompt_chars
            ),
            temperature=(
                temperature if temperature is not None else settings.generation_temperature
            ),
            seed=seed if seed is not None else settings.generation_seed,
            max_predict=(
                max_predict if max_predict is not None else settings.generation_max_predict
            ),
            num_ctx=num_ctx if num_ctx is not None else settings.generation_num_ctx,
            max_retries=(
                max_retries if max_retries is not None else settings.generation_max_retries
            ),
            timeout_seconds=(
                timeout_seconds
                if timeout_seconds is not None
                else settings.generation_timeout_seconds
            ),
            quote_min_words=settings.analysis_quote_min_words,
            quote_min_chars=settings.analysis_quote_min_chars,
            casefold_matches=settings.analysis_casefold_matches,
        )
    except ValidationError as exc:
        raise AnalysisError(
            ErrorCode.INVALID_ANALYSIS_OPTIONS,
            "Invalid analysis options.",
        ) from exc


__all__ = [
    "EmbeddingProviderFactory",
    "GenerationProviderFactory",
    "LexGroundService",
    "VectorIndexFactory",
]
