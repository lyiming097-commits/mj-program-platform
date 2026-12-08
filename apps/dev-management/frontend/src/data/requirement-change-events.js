let revision = 0;
const listeners = new Set();
export const requirementDataRevision = () => revision;
export function publishRequirementProductChange(event) {
  revision += 1;
  for (const listener of listeners) listener(event);
}
export function subscribeRequirementProductChange(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

// Refresh live location metadata without replacing drafts, attachments or name snapshots.
export function withCustomProductLocation(record, product) {
  if (!record) return record;
  let next = record;
  const matchesProduct = Number(record.customProductId) === Number(product.id);
  const matchesScope = Number(record.customScopeNodeId) === Number(product.id);
  if (matchesProduct || matchesScope) {
    next = { ...record, customTreeId: Number(product.treeId), productPath: product.path.map((part) => ({ ...part })) };
    if (matchesProduct) {
      next.productIsActive = product.effectiveActive;
      next.customProduct = { ...record.customProduct, ...product, customTreeId: Number(product.treeId), customProductId: Number(product.id) };
    }
  }
  if (Array.isArray(record.products)) next = { ...next, products: record.products.map((entry) => withCustomProductLocation(entry, product)) };
  return next;
}
