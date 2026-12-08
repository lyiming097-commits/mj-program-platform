import assert from "node:assert/strict";
import test from "node:test";
import { File } from "node:buffer";
import { duplicateReviewDifferences, duplicateReviewEvidence } from "./duplicateReview.js";

test("a skipped copy follows OCR merges to the final retained original", () => {
  const incoming = new File(["scan A"], "copy.pdf");
  const firstScan = { invoiceNo: "INV-001", receiptFiles: [{ file: incoming, name: "first.pdf" }] };
  const retained = { invoiceNo: "INV-001", invoiceAmount: 80, receiptFiles: [{ name: "saved.pdf", url: "/authorized/original" }] };
  const result = duplicateReviewEvidence({ incoming: { file: incoming, name: incoming.name }, retainedItem: firstScan, basis: "content" }, [retained], new Map([[firstScan, retained]]));
  assert.equal(result.incoming.file, incoming);
  assert.equal(result.originals[0].url, "/authorized/original");
  assert.equal(result.retainedLabel, "第 1 条费用");
  assert.equal(result.viaMergedReceipt, true);
  retained.invoiceAmount = 100;
  retained.receiptFiles[0].url = "/changed";
  assert.equal(result.retainedFields.invoiceAmount, 80, "review retains the import-time record");
  assert.equal(result.originals[0].url, "/authorized/original");
});

test("comparison keeps distinct scans/amounts and prioritizes the exact matching original", () => {
  const original = new File(["original"], "original.pdf");
  const matchedFile = { file: original, name: original.name };
  const retained = { invoiceNo: "001", invoiceAmount: 80, receiptFiles: [{ name: "supplement.pdf" }, matchedFile] };
  const result = duplicateReviewEvidence({ incoming: { name: "other-scan.pdf" }, incomingFields: { invoiceNo: "001", invoiceAmount: 81 }, retainedItem: retained, matchedFile, basis: "invoice" }, [retained]);
  assert.equal(result.incomingFields.invoiceAmount, 81);
  assert.equal(result.retainedFields.invoiceAmount, 80);
  assert.equal(result.originals[0].file, original);
  assert.equal(result.originals.length, 2);
  assert.equal(result.action, "skipped");
  assert.deepEqual(duplicateReviewDifferences(result), ["invoiceAmount"]);
  assert.deepEqual(duplicateReviewDifferences({ basis: "invoice", incomingFields: { invoiceAmount: "80.00" }, retainedFields: { invoiceAmount: 80, invoiceDate: "2026-10-13" } }), [], "formatting and missing OCR dates are not conflicts");
});
