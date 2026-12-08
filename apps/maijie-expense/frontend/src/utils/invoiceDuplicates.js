// Keep invoice-number matching aligned with the server's submission check.
export function invoiceDuplicateKey(item) {
  return item?.requiresInvoice === false ? "" : String(item?.invoiceNo || "").toUpperCase().replace(/\s/g, "");
}

export function findInvoiceDuplicate(items, candidate) {
  const key = invoiceDuplicateKey(candidate);
  return key ? items.findIndex(item => item !== candidate && invoiceDuplicateKey(item) === key) : -1;
}

export function duplicateInvoicePair(items) {
  const seen = new Map();
  for (const [index, item] of items.entries()) {
    const key = invoiceDuplicateKey(item);
    if (!key) continue;
    if (seen.has(key)) return [seen.get(key), index];
    seen.set(key, index);
  }
  return null;
}

const fingerprints = new WeakMap();
export async function receiptFingerprint(file) {
  if (!file || typeof file.arrayBuffer !== "function" || !globalThis.crypto?.subtle) return "";
  if (!fingerprints.has(file)) {
    fingerprints.set(file, (async () => {
      try {
        const digest = await globalThis.crypto.subtle.digest("SHA-256", await file.arrayBuffer());
        return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
      } catch {
        // OCR/invoice-number matching still runs if a browser cannot read/hash a file.
        return "";
      }
    })());
  }
  return fingerprints.get(file);
}

export function rememberReceiptFingerprint(index, fingerprint, item) {
  if (!fingerprint) return;
  if (!index.has(fingerprint)) index.set(fingerprint, new Set());
  index.get(fingerprint).add(item);
}

export async function receiptFingerprintIndex(items) {
  const index = new Map();
  // Only original receipts count; route/supplement files cannot hide an invoice.
  for (const item of items) {
    for (const entry of item.receiptFiles || []) {
      if (entry.available === false) continue;
      rememberReceiptFingerprint(index, await receiptFingerprint(entry.file), item);
    }
  }
  return index;
}

export function findReceiptDuplicate(index, fingerprint, items) {
  const matches = fingerprint ? index.get(fingerprint) : null;
  return matches ? items.findIndex(item => matches.has(item)) : -1;
}
