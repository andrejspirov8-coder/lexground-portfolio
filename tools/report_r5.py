"""Record the first R5 hardening pass from observed local regression artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from tools.eval_analysis import source_fingerprint

ROOT = Path(__file__).resolve().parents[1]
FROZEN = (
    "evals/reports/ingestion/r1_ingest.json",
    "evals/reports/retrieval/r2_retrieval.json",
    "evals/reports/analysis/r3_analysis.json",
    "evals/reports/analysis/r3_omlx_qwen4_dev.json",
)
BASE = "76a042d"
R5_TESTS = ("tests/test_pdf_worker.py", "tests/test_workflow_process.py")


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(path: Path) -> dict[str, Any]:
    value: dict[str, Any] = json.loads(path.read_bytes())
    return value


def _frozen_hashes() -> dict[str, str]:
    result = {}
    for filename in FROZEN:
        current = (ROOT / filename).read_bytes()
        historical = subprocess.check_output(["git", "show", f"{BASE}:{filename}"], cwd=ROOT)
        if current != historical:
            raise ValueError(f"Frozen report changed: {filename}")
        result[filename] = _hash(current)
    return result


def _test_counts(path: Path) -> tuple[dict[str, int], dict[str, int], float]:
    root = ElementTree.parse(path).getroot()
    counts: Counter[str] = Counter()
    r5: Counter[str] = Counter()
    groups = {Path(p).stem for p in R5_TESTS}
    for case in root.iter("testcase"):
        outcome = next(
            (key for key in ("failure", "error", "skipped") if case.find(key) is not None),
            "passed",
        )
        counts[outcome] += 1
        name = case.attrib.get("classname", "").split(".")[-1]
        if name in groups and outcome == "passed":
            r5[name] += 1
    if counts["failure"] or counts["error"] or counts["skipped"] or set(r5) != groups:
        raise ValueError("The offline run must pass and exercise both R5 test modules")
    return (
        dict(counts),
        dict(r5),
        sum(float(suite.get("time", "0")) for suite in root.iter("testsuite")),
    )


def build(r1_path: Path, r2_path: Path, tests_path: Path) -> dict[str, Any]:
    frozen = _frozen_hashes()
    original_r1, original_r2 = (_json(ROOT / p) for p in FROZEN[:2])
    r1 = _json(r1_path)
    r2 = _json(r2_path)
    counts, r5_counts, elapsed = _test_counts(tests_path)
    if not r1["all_checks_passed"] or any(
        r1[key] != original_r1[key] for key in ("measurements", "database", "datasets")
    ):
        raise ValueError("Ingestion regression differs from the accepted R1 evidence")
    if not r2["all_requested_checks_passed"] or any(
        r2[key] != original_r2[key] for key in ("config", "datasets")
    ):
        raise ValueError("Retrieval regression did not reproduce the accepted configuration")
    security = {}
    for name in ("lexical", "semantic"):
        observed, reference = (r["methods"][name] for r in (r2, original_r2))
        security[name] = observed["combined"]["security"]
        if security[name] != reference["combined"]["security"] or any(
            observed["splits"][split]["answerable"] != reference["splits"][split]["answerable"]
            for split in ("dev", "held_out")
        ):
            raise ValueError(f"{name} retrieval regression differs from R2")
    semantic = r2["methods"]["semantic"]
    verification = semantic["indexing"]["verification"]
    if verification != original_r2["methods"]["semantic"]["indexing"]["verification"]:
        raise ValueError("Indexed vector verification differs from R2")
    fingerprint = source_fingerprint()
    # Store paths as values so public source hashes are not mistaken for keys.
    fingerprint["files"] = [
        {"path": path, "sha256": digest} for path, digest in fingerprint["files"].items()
    ]
    return {
        "report": "r5_hardening_pass",
        "generated_at": datetime.now(UTC).isoformat(),
        "base_commit": subprocess.check_output(
            ["git", "rev-parse", BASE], cwd=ROOT, text=True
        ).strip(),
        "source_fingerprint": fingerprint,
        "test_source_sha256": {name: _hash((ROOT / name).read_bytes()) for name in R5_TESTS},
        "uv_lock_sha256": _hash((ROOT / "uv.lock").read_bytes()),
        "frozen_reports_sha256": frozen,
        "offline_tests": {
            "outcomes": counts,
            "r5_targeted_passes": r5_counts,
            "duration_seconds": elapsed,
            "junit_sha256": _hash(tests_path.read_bytes()),
        },
        "ingestion": {
            "command": r1["command"],
            "source_regression_sha256": _hash(r1_path.read_bytes()),
            "parser_versions": r1["parser_versions"],
            "measurements": r1["measurements"],
            "discrepancies": r1["discrepancies"],
            "issues": r1["issues"],
        },
        "retrieval": {
            "command": r2["command"],
            "source_regression_sha256": _hash(r2_path.read_bytes()),
            "config": r2["config"],
            "security": security,
            "vectors": verification,
            "latency_seconds": {
                name: r2["methods"][name]["combined"]["latency_seconds"]
                for name in ("lexical", "semantic")
            },
            "semantic_indexing_seconds": semantic["indexing"]["total_duration_seconds"],
            "held_out_semantic_recall_at_5": semantic["splits"]["held_out"]["answerable"][
                "recall_at_5"
            ],
        },
        "analysis_semantic_correctness": "not_measured",
        "analysis_live_citation_authenticity": "not_measured",
        "analysis_live_technical_failures": "not_measured",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ingestion", type=Path, required=True)
    parser.add_argument("--retrieval", type=Path, required=True)
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build(args.ingestion, args.retrieval, args.junit)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)
        file.write("\n")
    print("R5 local regression evidence recorded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
