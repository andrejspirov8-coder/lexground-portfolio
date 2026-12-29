"""Compare one installed oMLX model on the frozen R3 development questions."""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from lexground.analyze.context import build_evidence_context
from lexground.analyze.models import sha256_json
from lexground.analyze.omlx import OmlxFindingModel
from lexground.analyze.prompt import build_prompt
from lexground.chunking import chunk_document
from lexground.config import Settings
from lexground.models import IngestedDocument
from lexground.retrieval_models import ChunkingConfig
from lexground.service import LexGroundService
from tools.analysis_metrics import aggregate_predictions, evaluate_prediction
from tools.eval_analysis import (
    BASELINES,
    DEFAULT_OUTPUT,
    _generate,
    _hash,
    _options,
    _prediction,
    _targets,
    _write,
    load_benchmark,
    source_fingerprint,
)
from tools.fingerprint_omlx_model import ALGORITHM
from tools.gen_analysis_questions import ROOT

BASELINE_SHA256 = "d7e9dd6d4b8a3ecc8f14bc1bfeaca3b9a90dea64acd4ce9769e0f6f8d0cde0f1"
GATE_REPORT = ROOT / "evals/reports/analysis/r3_omlx_qwen4_dev.json"


def run(*, model_tag: str, host: str, manifest_path: Path, output: Path, ollama_host: str) -> None:
    if output.exists():
        raise ValueError("Choose a new report path to preserve prior evidence")
    cases, policy, fixture_paths = load_benchmark()
    dev = [case for case in cases if case.split == "dev"]
    if _hash(DEFAULT_OUTPUT) != BASELINE_SHA256:
        raise ValueError("The original R3 analysis report differs from the frozen baseline")
    baseline = json.loads(DEFAULT_OUTPUT.read_bytes())
    original = baseline["dev"]["gpt-oss:20b"]
    original_cases = {case["question_id"]: case[BASELINES[2]] for case in original["cases"]}
    if list(original_cases) != [case.question_id for case in dev]:
        raise ValueError("Development cases differ from the frozen R3 baseline")
    manifest = json.loads(manifest_path.read_bytes())
    if (
        manifest["model"] != model_tag
        or manifest["algorithm"] != ALGORITHM
        or not manifest["files"]
        or sha256_json(manifest["files"]) != manifest["model_sha256"]
    ):
        raise ValueError("Artifact manifest does not match the selected oMLX model")
    options = _options(policy, direct=False)
    report: dict[str, Any] = {
        "report": "r3_omlx_dev_comparison",
        "started_at": datetime.now(UTC).isoformat(),
        "command": ["uv", "run", "--offline", "python", "-m", "tools.eval_omlx", *sys.argv[1:]],
        "source_fingerprint": source_fingerprint(),
        "uv_lock_sha256": _hash(ROOT / "uv.lock"),
        "original_report_sha256": BASELINE_SHA256,
        "datasets": baseline["dataset_hashes"],
        "split": "dev",
        "model_artifact_manifest": manifest,
        "held_out": "not_executed",
        "reference_model": original["identity"],
        "reference_verified_metrics": original["baselines"][BASELINES[2]],
        "case_results": [],
    }
    settings = Settings(
        data_dir=ROOT,
        ollama_host=ollama_host,
        omlx_host=host,
        embedding_model=policy["retrieval_c"]["embedding_model"],
        embedding_document_prefix="",
        embedding_query_prefix="",
        chunk_max_chars=500,
        chunk_overlap_chars=80,
    )
    config = ChunkingConfig(max_chars=500, overlap_chars=80)
    predictions = []
    unverified_predictions = []
    with (
        TemporaryDirectory(prefix="lexground-omlx-eval-") as directory,
        OmlxFindingModel(
            host=settings.omlx_host,
            model=model_tag,
            model_sha256=manifest["model_sha256"],
            timeout_seconds=10,
        ) as model,
    ):
        service = LexGroundService(settings.model_copy(update={"data_dir": Path(directory)}))
        report["identity"] = model.identity().model_dump(mode="json")
        documents: dict[str, IngestedDocument] = {}
        for case in dev:
            if case.doc_id in documents:
                continue
            doc = service.ingest_file(fixture_paths[case.doc_id])
            if doc.doc_id != case.doc_id:
                raise ValueError("Fixture content differs from its frozen identity")
            index = service.index_document(doc.doc_id)
            expected = baseline["indexed_documents"][doc.doc_id]
            if index.embedding_config_fingerprint != expected["embedding_config_fingerprint"]:
                raise ValueError("The embedding model or settings differ from the R3 baseline")
            documents[doc.doc_id] = doc
        _write(output, report)
        for case in dev:
            document = documents[case.doc_id]
            chunks = chunk_document(document, config)
            started = time.perf_counter()
            hits = service.retrieve(case.doc_id, case.question, top_k=options.top_k)
            context = build_evidence_context(
                document=document,
                chunks=chunks,
                retrieval=hits,
                budget_chars=options.max_context_chars,
            )
            retrieval_seconds = time.perf_counter() - started
            prompt = build_prompt(case.question, context, options)
            prior = original_cases[case.question_id]["generation"]
            if (
                prompt.sha256 != prior["prompt_sha256"]
                or prompt.schema_sha256 != prior["schema_sha256"]
            ):
                raise ValueError(
                    f"{case.question_id}: live prompt differs from the frozen R3 baseline"
                )
            observed = _generate(
                case,
                model,
                document,
                chunks,
                context,
                options,
                started,
                retrieval_seconds,
            )
            accepted = _prediction(observed, document, verified=True)
            unverified = _prediction(observed, document, verified=False)
            predictions.append(accepted)
            unverified_predictions.append(unverified)
            report["case_results"].append(
                {
                    "question_id": case.question_id,
                    "generation": observed.result.generation.model_dump(mode="json"),
                    "context": observed.result.retrieval.model_dump(mode="json"),
                    "verified_prediction": accepted.model_dump(mode="json"),
                    "unverified_prediction": unverified.model_dump(mode="json"),
                    "assessment": asdict(evaluate_prediction(case, accepted)),
                    "injection_source_span_intersects_context": observed.injection_source_exposed,
                }
            )
            print(case.question_id, accepted.status, flush=True)
            _write(output, report)
    verified, _ = aggregate_predictions(dev, predictions)
    raw, _ = aggregate_predictions(dev, unverified_predictions)
    report["metrics"] = {
        "verified": verified.model_dump(mode="json"),
        "unverified": raw.model_dump(mode="json"),
    }
    report["dev_targets_met"] = _targets(verified, policy)
    report["completed_at"] = datetime.now(UTC).isoformat()
    _write(output, report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--artifact-manifest", required=True, type=Path)
    parser.add_argument("--omlx-host", default="http://127.0.0.1:8000")
    parser.add_argument("--ollama-host", default="http://127.0.0.1:11434")
    parser.add_argument("--output", default=GATE_REPORT, type=Path)
    args = parser.parse_args(argv)
    run(
        model_tag=args.model,
        host=args.omlx_host,
        manifest_path=args.artifact_manifest,
        output=args.output,
        ollama_host=args.ollama_host,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
