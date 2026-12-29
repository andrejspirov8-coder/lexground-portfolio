# Portfolio snapshot provenance

This repository is a source snapshot of LexGround v0.1.1 at development commit `c5bf21e362c381f5797596f627dfeb97db879a7b`. It has clean independent Git history; its development repository remains private. All application source, tooling, synthetic datasets, dependency lockfiles, and runtime configuration are byte-identical to the pinned source.

The first public-facing README, portfolio-facing contributor guidance, and selected documentation intentionally omit private workstation and development-environment observations. Historical release documentation describes the dates at which checks were originally observed, not the current snapshot's status.

Two report metadata fields are sanitised, without modifying benchmark values, citations, audit outcomes, or original report claims:

| Evidence | Original SHA-256 | Portfolio SHA-256 | Change |
|---|---|---|---|
| `r7_demo.json` | `b088414540a981545eb40cebdefb9b48385b6caac9d5b2e3ae4fe4480fcfc6d8` | `ae803aa7ac4f6ffb17a147ccb58da8b98381559f1e5db76758094f5fd16eb19b` | Replace machine-local output path in the recorded command with a repository-relative output path. |
| `r5_acceptance_candidate.json` | `a8ced1d7e26c31f3d0c57644c226fc10c96f30cae5443c6900102c82d10a33d9` | `605b3c2910632d5783c10f9979a498f3a8ccff133d2b72dbff8b1a6975011cfc` | Set four links to private workflow runs to null; retain run IDs, outcomes and all measurement information. |

`tests/test_report_demo.py` pins the redacted historical report digest; its structural validation and current report fingerprint check are unchanged. The original source reports are retained privately. Historical hashes quoted in earlier documents refer to the unredacted source.

The source development commit passed three GitHub Actions jobs on 29 December 2026: offline quality, network dependency audit, and native Linux x86-64 PDF sandbox verification. This is historical evidence from the source commit, not a claim that the portfolio snapshot has passed CI.

The v0.1.1 candidate's recorded macOS verification included 480 offline tests, a live model check, a Docker boundary and recovery check, and a clean browser demo. The audit is not a guarantee of security: the reduced Debian worker still has previously accepted baseline advisories; see the [security audit](../evals/reports/security/v0_1_1_audits.json) and [release notes](RELEASE_NOTES.md).

Use synthetic documents only. No production deployment or independent safety certification is claimed.
