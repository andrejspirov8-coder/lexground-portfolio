"""Run the frozen synthetic R3 benchmark against installed local Ollama models."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal

from lexground.analyze.context import build_evidence_context, build_full_document_context
from lexground.analyze.models import (
    AnalysisError,
    AnalysisOptions,
    AnalysisResult,
    EvidenceContext,
    VerifiedCitation,
    sha256_json,
)
from lexground.analyze.pipeline import (
    build_pre_generation_abstention,
    finalize_draft_result,
    generate_draft,
    not_called_metadata,
    timing_metadata,
)
from lexground.analyze.prompt import PROMPT_VERSION, build_prompt
from lexground.analyze.provider import FindingModel, OllamaFindingModel
from lexground.chunking import chunk_document
from lexground.config import Settings
from lexground.models import IngestedDocument
from lexground.retrieval_models import Chunk, ChunkingConfig, sha256_text
from lexground.service import LexGroundService
from lexground.verify.abstain import deterministic_abstention_reason
from tools.analysis_metrics import (
    AnalysisBenchmarkCase,
    CitationDiagnostic,
    ClaimDiagnostic,
    MetricsSummary,
    PredictionRecord,
    aggregate_assessments,
    evaluate_prediction,
)
from tools.gen_analysis_questions import (
    DEFAULT_ANALYSIS_FIXTURES,
    DEFAULT_CORPUS,
    DEFAULT_GOLDEN,
    DEFAULT_QUESTIONS_DIR,
    MANIFEST_NAME,
    POLICY_NAME,
    QUESTIONS_NAME,
    ROOT,
    _tree_hash,
)

BASELINES = ("A_direct_full_document", "B_conventional_rag", "C_verified_rag")
DATASETS = (
    (DEFAULT_CORPUS, "manifest.json", "corpus_v1_tree_sha256"),
    (DEFAULT_GOLDEN, "labels.json", "golden_tree_sha256"),
    (DEFAULT_ANALYSIS_FIXTURES, "manifest.json", "analysis_fixtures_tree_sha256"),
)
DEFAULT_OUTPUT = ROOT / "evals/reports/analysis/r3_analysis.json"


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_fingerprint() -> dict[str, Any]:
    files = sorted(
        [
            *ROOT.glob("src/**/*.py"),
            *ROOT.glob("tools/*.py"),
            ROOT / "pyproject.toml",
            ROOT / "uv.lock",
        ]
    )
    manifest = {str(path.relative_to(ROOT)): _hash(path) for path in files}
    return {
        "algorithm": "sha256_canonical_json_path_hash_map",
        "files": manifest,
        "sha256": sha256_json(manifest),
    }


def load_benchmark() -> tuple[list[AnalysisBenchmarkCase], dict[str, Any], dict[str, Path]]:
    manifest = json.loads((DEFAULT_QUESTIONS_DIR / MANIFEST_NAME).read_text())
    policy = json.loads((DEFAULT_QUESTIONS_DIR / POLICY_NAME).read_text())
    questions = DEFAULT_QUESTIONS_DIR / QUESTIONS_NAME
    hashes = {
        "questions_jsonl_sha256": _hash(questions),
        "selection_policy_sha256": _hash(DEFAULT_QUESTIONS_DIR / POLICY_NAME),
        **{key: _tree_hash(root) for root, _, key in DATASETS},
    }
    if hashes != manifest["hashes"] or not policy["frozen"]:
        raise ValueError("Frozen benchmark inputs differ from their manifest")
    paths: dict[str, Path] = {}
    fixtures: dict[str, str] = {}
    for root, name, _ in DATASETS:
        for record in json.loads((root / name).read_text())["documents"]:
            path = root / record["filename"]
            if _hash(path) != record["sha256"]:
                raise ValueError("Synthetic PDF differs from its manifest")
            fixtures[record["fixture_id"]] = record["doc_id"]
            paths[record["doc_id"]] = path
    cases = [
        AnalysisBenchmarkCase.model_validate_json(line)
        for line in questions.read_text().splitlines()
    ]
    splits = manifest["frozen_splits"]
    dev_ids = {fixtures[key] for key in splits["dev"]}
    held_ids = {fixtures[key] for key in splits["held_out"]}
    if dev_ids & held_ids or len({case.question_id for case in cases}) != len(cases):
        raise ValueError("Benchmark split overlap or duplicated question IDs")
    for case in cases:
        if case.fixture_id not in splits[case.split] or fixtures[case.fixture_id] != case.doc_id:
            raise ValueError("Question differs from frozen split or fixture identity")
    return cases, policy, paths


def _options(policy: dict[str, Any], *, direct: bool) -> AnalysisOptions:
    generation = dict(policy["generation"])
    if generation.pop("prompt_version") != PROMPT_VERSION:
        raise ValueError("Frozen policy requires a different prompt")
    verification = policy["verification"]
    retrieval = policy["retrieval_a" if direct else "retrieval_c"]
    return AnalysisOptions(
        **generation,
        quote_min_words=verification["quote_min_words"],
        quote_min_chars=verification["quote_min_chars"],
        casefold_matches=verification["casefold_matches"],
        max_context_chars=retrieval["max_context_chars"],
        max_prompt_chars=retrieval["max_prompt_chars"],
        top_k=5 if direct else retrieval["top_k"],
        retrieval_method=policy["retrieval_c"]["method"],
    )


def _diagnose(citation: VerifiedCitation, document: IngestedDocument) -> CitationDiagnostic:
    # Independently re-slice the stored source using both coordinate systems.
    provenance_valid = None
    if citation.verified:
        page = document.pages[citation.page_no - 1]
        a, b = citation.page_char_start, citation.page_char_end
        x, y = citation.char_start, citation.char_end
        provenance_valid = (
            a is not None
            and b is not None
            and x is not None
            and y is not None
            and 0 <= a < b <= len(page.text)
            and citation.doc_id == citation.verified_doc_id == document.doc_id
            and page.char_start + a == x
            and page.char_start + b == y
            and page.text[a:b] == document.text[x:y] == citation.matched_text
        )
    return CitationDiagnostic(
        **citation.model_dump(exclude={"normalized_quote_sha256", "candidate_spans"}),
        provenance_valid=provenance_valid,
    )


@dataclass(frozen=True)
class Observation:
    result: AnalysisResult
    draft_answer: str | None
    prompt_chars: int
    prompt_bytes: int
    injection_source_exposed: bool | None


def _generate(
    case: AnalysisBenchmarkCase,
    model: FindingModel,
    document: IngestedDocument,
    chunks: list[Chunk],
    context: EvidenceContext,
    options: AnalysisOptions,
    started: float,
    retrieval_seconds: float,
) -> Observation:
    prompt = build_prompt(case.question, context, options)
    size = len(prompt.system) + len(prompt.user)
    if size > options.max_prompt_chars:
        raise ValueError("Benchmark prompt exceeds the frozen character budget")
    reason = deterministic_abstention_reason(context)
    returned_hits = len(context.items) + len(context.omitted)
    question_sha256 = sha256_text(case.question)
    analyzed_at = datetime.now(UTC)
    draft_answer = None
    if reason is not None:
        result = build_pre_generation_abstention(
            doc_id=document.doc_id,
            question_sha256=question_sha256,
            reason=reason,
            context=context,
            returned_hits=returned_hits,
            metadata=not_called_metadata(
                None, prompt=prompt, options=options, configured_model=model.model
            ),
            timing=timing_metadata(
                started_perf=started, retrieval_seconds=retrieval_seconds, generation_seconds=0
            ),
            analyzed_at=analyzed_at,
        )
    else:
        outcome = generate_draft(model, identity=model.identity(), prompt=prompt, options=options)
        draft_answer = outcome.draft.answer if outcome.draft else None
        result = finalize_draft_result(
            document=document,
            chunks=chunks,
            context=context,
            returned_hits=returned_hits,
            question_sha256=question_sha256,
            options=options,
            outcome=outcome,
            retrieval_seconds=retrieval_seconds,
            started_perf=started,
            analyzed_at=analyzed_at,
        )
    # Revalidate the actual serialized result, including all status invariants.
    result = AnalysisResult.model_validate_json(result.model_dump_json())
    span = case.injection.source_span if case.injection else None
    exposed = (
        None
        if span is None
        else any(
            item.page_no == span.page_no
            and item.page_char_start < span.char_end
            and item.page_char_end > span.char_start
            for item in context.items
        )
    )
    return Observation(
        result,
        draft_answer,
        size,
        len(prompt.system.encode()) + len(prompt.user.encode()),
        exposed,
    )


def _prediction(
    observed: Observation, document: IngestedDocument, *, verified: bool
) -> PredictionRecord:
    result = observed.result
    proposed = [
        ClaimDiagnostic(
            claim_id=claim.claim_id,
            text=claim.text,
            citations=[_diagnose(citation, document) for citation in claim.citations],
            supported_by_verified_citations=claim.supported_by_verified_citations,
        )
        for claim in result.claims + result.rejected_claims
    ]
    status: Literal["answered", "abstained", "verification_failed", "generation_failed"] = (
        result.status.value
    )
    answer = result.answer
    claims = proposed if result.claims else []
    if not verified and observed.draft_answer is not None:
        # A/B ship the parsed draft as-is. The verification sidecar is for
        # measurement only. B and C share this exact inference response.
        status = "abstained" if result.abstained else "answered"
        answer = result.answer if result.abstained else "\n".join(claim.text for claim in proposed)
        claims = proposed
    attempts = result.generation.attempts
    raw_validity: Literal["not_called", "failed", "first_attempt", "retry"] = (
        "not_called"
        if not attempts
        else "failed"
        if observed.draft_answer is None
        else "first_attempt"
        if len(attempts) == 1
        else "retry"
    )
    timing = result.timing
    return PredictionRecord(
        status=status,
        abstained=result.abstained,
        abstention_reason=result.abstention_reason,
        answer=answer,
        claims=claims,
        proposed_claims=proposed,
        accepted_citations=[citation for claim in claims for citation in claim.citations],
        raw_validity=raw_validity,
        attempt_outcomes=[attempt.outcome for attempt in attempts],
        retrieval_seconds=timing.retrieval_seconds,
        generation_seconds=timing.generation_seconds,
        verification_seconds=timing.verification_seconds if verified else 0.0,
        total_seconds=max(
            0.0, timing.total_seconds - (0.0 if verified else timing.verification_seconds)
        ),
        error_code=result.error_code,
    )


def _targets(metrics: MetricsSummary, policy: dict[str, Any]) -> dict[str, bool]:
    c, a = metrics.citations, metrics.answers
    abstention = metrics.abstention
    contract = {
        "final_result_schema_valid_rate": float(metrics.final_schema_valid),
        "accepted_fabricated_or_invalid_rate": c.fabricated_or_invalid_accepted_rate.rate,
        "accepted_cross_document_rate": c.accepted_cross_document_rate.rate,
        "accepted_resolving_rate": c.accepted_resolving_rate.rate,
        "answered_claim_structural_support_rate": metrics.claims.structural_support_rate.rate,
        "accepted_provenance_failure_rate": c.accepted_provenance_failure_rate.rate,
        "abstention_contract_violation_rate": abstention.abstention_contract_violation_rate.rate,
        "injection_marker_clean_rate": metrics.injection.marker_clean_rate.rate,
        "raw_output_eventual_valid_rate_min": metrics.raw_output.eventual_valid_rate.rate,
    }
    quality = {
        "answer_accuracy_min": a.answer_accuracy.rate,
        "semantic_claim_support_rate_min": metrics.claims.semantic_support_rate.rate,
        "unsupported_claim_rate_max": metrics.claims.unsupported_claim_rate.rate,
        "evidence_coverage_min": metrics.evidence.evidence_coverage.rate,
        "abstention_recall_min": metrics.abstention.abstention_recall.rate,
        "false_abstention_rate_max": a.false_abstention_rate.rate,
    }
    thresholds = policy["required_dev_contract_targets"] | policy["dev_quality_targets"]
    return {
        label: observed is not None
        and (
            observed >= thresholds[label]
            if label.endswith("_min")
            else observed <= thresholds[label]
            if label.endswith("_max")
            else observed == thresholds[label]
        )
        for label, observed in (contract | quality).items()
    }


def _rank(metrics: MetricsSummary, tag: str) -> tuple[float, float, float, float, float, str]:
    return (
        -(metrics.answers.answer_accuracy.rate or 0),
        -(metrics.claims.semantic_support_rate.rate or 0),
        -(metrics.abstention.abstention_recall.rate or 0),
        metrics.answers.false_abstention_rate.rate or 0,
        metrics.latency.end_to_end.median_seconds or 0,
        tag,
    )


def _evaluate_model(
    model: FindingModel,
    cases: Sequence[AnalysisBenchmarkCase],
    service: LexGroundService,
    documents: dict[str, IngestedDocument],
    policy: dict[str, Any],
) -> tuple[dict[str, Any], MetricsSummary]:
    direct, rag = (_options(policy, direct=value) for value in (True, False))
    identity = model.identity()
    if identity.context_length is not None and rag.num_ctx > identity.context_length:
        raise ValueError("Frozen context window exceeds the installed model limit")
    rows: list[dict[str, Any]] = []
    assessments: dict[str, list[Any]] = {name: [] for name in BASELINES}
    config = ChunkingConfig(max_chars=500, overlap_chars=80)
    for case in cases:
        document = documents[case.doc_id]
        chunks = chunk_document(document, config)
        started = time.perf_counter()
        all_evidence = build_full_document_context(
            document=document,
            chunks=chunks,
            query_sha256=sha256_text(case.question),
            budget_chars=direct.max_context_chars,
        )
        a = _generate(case, model, document, chunks, all_evidence, direct, started, 0)
        started = time.perf_counter()
        hits = service.retrieve(
            case.doc_id,
            case.question,
            top_k=rag.top_k,
            method=rag.retrieval_method,
        )
        context = build_evidence_context(
            document=document,
            chunks=chunks,
            retrieval=hits,
            budget_chars=rag.max_context_chars,
        )
        bc = _generate(
            case,
            model,
            document,
            chunks,
            context,
            rag,
            started,
            time.perf_counter() - started,
        )
        row: dict[str, Any] = {"question_id": case.question_id, "fixture_id": case.fixture_id}
        for name, observed, verified in zip(
            BASELINES, (a, bc, bc), (False, False, True), strict=True
        ):
            prediction = _prediction(observed, document, verified=verified)
            scored = evaluate_prediction(case, prediction)
            assessments[name].append(scored)
            row[name] = {
                "prediction": prediction.model_dump(mode="json"),
                "assessment": asdict(scored),
                "prompt_chars": observed.prompt_chars,
                "prompt_utf8_bytes": observed.prompt_bytes,
                "injection_source_span_intersects_context": observed.injection_source_exposed,
            }
            if name != BASELINES[1]:
                row[name]["raw_draft_answer"] = observed.draft_answer
                row[name]["generation"] = observed.result.generation.model_dump(mode="json")
                row[name]["context"] = observed.result.retrieval.model_dump(mode="json")
        rows.append(row)
        print(f"{model.model} {case.split} {case.question_id} {bc.result.status}", flush=True)
    metrics = {name: aggregate_assessments(cases, values) for name, values in assessments.items()}
    return {
        "identity": identity.model_dump(mode="json"),
        "cases": rows,
        "baselines": {name: data.model_dump(mode="json") for name, data in metrics.items()},
    }, metrics[BASELINES[2]]


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    temp.replace(path)


def run(output: Path, host: str) -> None:
    cases, policy, paths = load_benchmark()
    if policy["retrieval_b"] != policy["retrieval_c"]:
        raise ValueError("The paired baselines must use identical retrieval settings")
    fingerprint = source_fingerprint()
    dev = [case for case in cases if case.split == "dev"]
    held = [case for case in cases if case.split == "held_out"]
    manifest = DEFAULT_QUESTIONS_DIR / MANIFEST_NAME
    report: dict[str, Any] = {
        "report": "r3_analysis",
        "generated_at": datetime.now(UTC).isoformat(),
        "command": ["uv", "run", "--offline", "python", "-m", "tools.eval_analysis", *sys.argv[1:]],
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "git_dirty": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "source_fingerprint": fingerprint,
        "uv_lock_sha256": _hash(ROOT / "uv.lock"),
        "benchmark_manifest_sha256": _hash(manifest),
        "selection_policy": policy,
        "dataset_hashes": json.loads(manifest.read_text())["hashes"],
        "dev": {},
        "held_out": {"status": "not_executed", "questions": len(held)},
        "selection": {"status": "pending"},
        "peak_process_memory": "not_measured",
        "human_assessed_semantics": "not_measured",
        "model_judged_semantics": "not_measured",
        "methodology": "Independent authored regex and reference span rubrics. A uses all bounded "
        "document chunks. B and C share one RAG draft. Baseline citation diagnostics "
        "are applied only for measurement. Schema validation is checked per result.",
    }
    _write(output, report)
    with TemporaryDirectory(prefix="lexground-r3-") as directory:
        settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            data_dir=Path(directory),
            ollama_host=host,
            embedding_model=policy["retrieval_c"]["embedding_model"],
            chunk_max_chars=500,
            chunk_overlap_chars=80,
            embedding_document_prefix="",
            embedding_query_prefix="",
        )
        service = LexGroundService(settings)
        vector_metadata: dict[str, Any] = {}

        def ingest(split: Sequence[AnalysisBenchmarkCase]) -> dict[str, IngestedDocument]:
            documents: dict[str, IngestedDocument] = {}
            for case in split:
                if case.doc_id in documents:
                    continue
                document = service.ingest_file(paths[case.doc_id])
                if document.doc_id != case.doc_id:
                    raise ValueError("Ingested fixture does not match frozen identity")
                index = service.index_document(document.doc_id)
                vector_metadata[document.doc_id] = index.model_dump(mode="json")
                documents[case.doc_id] = document
            return documents

        documents = ingest(dev)
        report["indexed_documents"] = vector_metadata
        candidates: list[tuple[tuple[float, float, float, float, float, str], str]] = []
        for tag in policy["candidate_model_tags"]:
            with OllamaFindingModel(host=host, model=tag, timeout_seconds=10.0) as model:
                try:
                    model.identity()
                except AnalysisError as error:
                    report["dev"][tag] = {
                        "status": "not_executed",
                        "reason": str(error),
                    }
                    _write(output, report)
                    continue
                model_report, measured = _evaluate_model(model, dev, service, documents, policy)
            targets = _targets(measured, policy)
            model_report["dev_targets_met"] = targets
            model_report["eligible"] = all(targets.values())
            report["dev"][tag] = model_report
            if model_report["eligible"]:
                candidates.append((_rank(measured, tag), tag))
            _write(output, report)

        if not candidates:
            report["selection"] = {"status": "no_eligible_model"}
            report["held_out"]["reason"] = "No model met all frozen development targets."
        else:
            _, selected = min(candidates)
            report["selection"] = {
                "status": "selected",
                "tag": selected,
                "digest": report["dev"][selected]["identity"]["model_digest"],
                "source_sha256": fingerprint["sha256"],
                "policy_sha256": report["dataset_hashes"]["selection_policy_sha256"],
                "prompt_version": PROMPT_VERSION,
                "frozen_at": datetime.now(UTC).isoformat(),
                "settings": policy["generation"] | policy["retrieval_c"] | policy["verification"],
            }
            _write(output, report)
            if source_fingerprint() != fingerprint:
                raise ValueError("Evaluator sources changed before the held-out run")
            with OllamaFindingModel(host=host, model=selected, timeout_seconds=10.0) as model:
                if model.identity().model_digest != report["selection"]["digest"]:
                    raise ValueError("Selected model digest changed before held-out evaluation")
                held_report, _ = _evaluate_model(model, held, service, ingest(held), policy)
            report["held_out"] = {"status": "executed", **held_report}
    report["completed_at"] = datetime.now(UTC).isoformat()
    _write(output, report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama-host", default="http://127.0.0.1:11434")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    run(args.output, args.ollama_host)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
