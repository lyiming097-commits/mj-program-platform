export function versionProductIdentity(product = {}) {
  if (product.productSource === "custom") {
    const id = Number(product.customProductId);
    const treeId = Number(product.customTreeId);
    return id > 0 && treeId > 0 ? `custom:${treeId}:${id}` : "";
  }
  const id = Number(product.productArchiveId);
  return id > 0 ? `archive:${id}` : "";
}

export function versionProductFilters(product) {
  return product.productSource === "custom"
    ? { productSource: "custom", customTreeId: product.customTreeId, customProductId: product.customProductId, includeInactive: "true", ...(product.materialArea ? { materialArea: product.materialArea } : {}) }
    : { productSource: "archive", productArchiveId: product.productArchiveId, includeInactive: "true", ...(product.materialArea ? { materialArea: product.materialArea } : {}) };
}

export function createVersionProductCache(fetchProduct) {
  const entries = new Map();
  function entry(product) {
    const productKey = versionProductIdentity(product);
    const key = `${productKey}:${product.materialArea || "all"}`;
    if (!productKey) throw new Error("请选择有效产品");
    if (!entries.has(key)) entries.set(key, { data: null, stale: true, request: null, revision: 0 });
    return entries.get(key);
  }
  function peek(product) {
    return entries.get(`${versionProductIdentity(product)}:${product.materialArea || "all"}`)?.data || null;
  }
  function read(product, { force = false } = {}) {
    const state = entry(product);
    if (!force && state.request) return state.request;
    if (!force && !state.stale && state.data) return Promise.resolve(state.data);
    const revision = ++state.revision;
    const request = Promise.resolve().then(() => fetchProduct(versionProductFilters(product))).then((data) => {
      if (revision === state.revision) {
        state.data = data;
        state.stale = false;
      }
      return state.data;
    }).finally(() => {
      if (state.request === request) state.request = null;
    });
    state.request = request;
    return request;
  }
  function write(product, data) {
    const state = entry(product);
    state.revision += 1;
    state.data = data;
    state.stale = false;
    state.request = null;
  }
  function invalidateAll() {
    entries.forEach((state) => {
      state.revision += 1;
      state.stale = true;
      state.request = null;
    });
  }
  return { peek, read, write, invalidateAll };
}
