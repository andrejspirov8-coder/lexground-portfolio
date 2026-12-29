import assert from "node:assert/strict";
import test from "node:test";

import {
  formatBytes,
  formatOptionalNumber,
  formatPercent,
  formatScore,
  formatTimestamp,
  isDocumentId,
  isRunId,
} from "../../lib/format.ts";

const DOC_ID = `doc_${"a".repeat(64)}`;
const RUN_ID = `run_${"b".repeat(32)}`;

test("identifier validators enforce exact stable shapes", () => {
  assert.equal(isDocumentId(DOC_ID), true);
  assert.equal(isRunId(RUN_ID), true);
  assert.equal(isDocumentId(`doc_${"A".repeat(64)}`), false);
  assert.equal(isDocumentId(`doc_${"a".repeat(63)}`), false);
  assert.equal(isRunId(`run_${"b".repeat(31)}`), false);
  assert.equal(isRunId(`../${RUN_ID}`), false);
  assert.equal(isDocumentId(`doc_${"a".repeat(64)}\n`), false);
});

test("formatTimestamp renders deterministic UTC or returns invalid input", () => {
  assert.equal(formatTimestamp("2026-12-25T14:03:09.123456Z"), "2026-12-25 14:03:09 UTC");
  assert.equal(formatTimestamp("2026-12-25T16:03:09+02:00"), "2026-12-25 14:03:09 UTC");
  assert.equal(formatTimestamp("not-a-date"), "not-a-date");
});

test("numeric formatters are bounded and deterministic", () => {
  assert.equal(formatBytes(0), "0 B");
  assert.equal(formatBytes(1023), "1023 B");
  assert.equal(formatBytes(1536), "1.5 KB");
  assert.equal(formatBytes(5 * 1024 * 1024), "5.0 MB");
  assert.equal(formatBytes(-1), "—");
  assert.equal(formatBytes(Number.NaN), "—");
  assert.equal(formatScore(0.123456), "0.1235");
  assert.equal(formatScore(Number.POSITIVE_INFINITY), "—");
  assert.equal(formatPercent(0.875), "87.5%");
  assert.equal(formatPercent(1.2), "—");
  assert.equal(formatOptionalNumber(null), "—");
  assert.equal(formatOptionalNumber(3), "3");
  assert.equal(formatOptionalNumber(1.23456), "1.235");
});
