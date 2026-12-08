export function normalizeParameterProductIds(ids = []) {
  const normalized = [];
  (Array.isArray(ids) ? ids : []).forEach(id => {
    const value = String(id ?? "").trim();
    if (value && !normalized.includes(value)) normalized.push(value);
  });
  return normalized;
}

export function parameterHasProduct(parameter, productId) {
  const targetId = String(productId ?? "").trim();
  return Boolean(targetId && normalizeParameterProductIds(parameter?.productIds).includes(targetId));
}

export function parameterProductIdsWithout(parameter, productId) {
  const targetId = String(productId ?? "").trim();
  return normalizeParameterProductIds(parameter?.productIds).filter(id => id !== targetId);
}
