// Resolve rows merged later in the same OCR batch before retaining review evidence.
// This evidence stays in the editor only; it is never part of a claim payload.
export function duplicateReviewEvidence(problem, items, mergedInto = new Map()) {
  let retained = problem.retainedItem;
  const seen = new Set();
  while (mergedInto.has(retained) && !seen.has(retained)) {
    seen.add(retained);
    retained = mergedInto.get(retained);
  }
  const snapshot = item => Object.fromEntries(["invoiceNo", "invoiceDate", "invoiceAmount", "category"]
    .map(key => [key, item?.[key] ?? ""]));
  const originals = (retained?.receiptFiles || []).map(file => ({ ...file }));
  const matchedIndex = originals.findIndex(file => file.file === problem.matchedFile?.file);
  if (matchedIndex > 0) originals.unshift(...originals.splice(matchedIndex, 1));
  const index = items.indexOf(retained);
  return {
    incoming: { ...problem.incoming },
    incomingFields: snapshot(problem.incomingFields || retained),
    retainedFields: snapshot(retained),
    originals,
    retainedLabel: index >= 0 ? `第 ${index + 1} 条费用` : "已保留费用",
    basis: problem.basis,
    action: problem.action || "skipped",
    viaMergedReceipt: seen.size > 0,
  };
}

export function duplicateReviewDifferences(record) {
  if (record?.basis !== "invoice") return [];
  const left = record.incomingFields || {}, right = record.retainedFields || {};
  return ["invoiceDate", "invoiceAmount"].filter(key => {
    if ([left[key], right[key]].some(value => value === "" || value == null)) return false;
    return key === "invoiceAmount" ? Math.abs(Number(left[key]) - Number(right[key])) > .005 : left[key] !== right[key];
  });
}
