// Keep the permission-checked catalog's filters and ordering before paginating markers.
const catalogPageSize = 500;
const markerBatchSize = 100;
const concurrency = 3;

async function mapLimited(items, action) {
  const results = new Array(items.length);
  let next = 0;
  await Promise.all(Array.from({ length: Math.min(concurrency, items.length) }, async () => {
    while (next < items.length) {
      const index = next++;
      results[index] = await action(items[index]);
    }
  }));
  return results;
}

async function readCatalog(params, loadProducts) {
  const first = await loadProducts({ ...params, page: 1, pageSize: catalogPageSize });
  const pages = Array.from({ length: Math.max(1, Number(first.totalPages || 1)) - 1 }, (_, index) => index + 2);
  const rest = await mapLimited(pages, page => loadProducts({ ...params, page, pageSize: catalogPageSize }));
  return [first, ...rest].flatMap(response => response.items || []);
}

// Catalog rows have a short cache; priority membership lasts for this workspace.
// Current selection markers and draft revisions are always read from the queue.
export function createSubmittedPriceCatalogLoader({ now = Date.now, ttl = 30000 } = {}) {
  const entries = new Map();
  const prioritySnapshots = new Map();
  return {
    clear: () => entries.clear(),
    load(options) {
      const { page, pageSize, ...filters } = options.params;
      const key = JSON.stringify(filters);
      if (options.refresh) entries.delete(key);
      return loadSubmittedPriceCatalog({ ...options,
        prioritySnapshot: marked => {
          if (!prioritySnapshots.has(options.stage)) prioritySnapshots.set(options.stage, marked
            .filter(item => item.source === "upstream")
            .map(({ productId, productDomain }) => ({ productId, productDomain })));
          return prioritySnapshots.get(options.stage);
        },
        loadCatalog: () => {
        let entry = entries.get(key);
        if (!entry || now() - entry.createdAt >= ttl) {
          if (entries.size >= 4) entries.delete(entries.keys().next().value);
          entry = { createdAt: now() };
          entry.promise = readCatalog(filters, options.loadProducts).catch(error => {
            if (entries.get(key) === entry) entries.delete(key);
            throw error;
          });
          entries.set(key, entry);
        }
        return entry.promise;
      } });
    },
  };
}

export async function loadSubmittedPriceCatalog({ params, stage, loadProducts, loadModifications, loadQueue, normalizeRows, isCurrent, loadCatalog, knownMarkedIds, onlySubmitted = true, prioritizeUpstream = false, prioritySnapshot }) {
  const modifications = new Map();
  let markedIds = knownMarkedIds ? new Set(knownMarkedIds.map(String)) : null;
  let priorityIds = new Set();
  if (stage !== "modification") {
    const queue = await loadQueue(stage, null, prioritizeUpstream && !onlySubmitted ? "upstream" : null);
    if (!isCurrent()) return null;
    const marked = (queue.items || []).filter(item => item.reviewReady);
    markedIds = new Set(marked.map(item => String(item.productId)));
    const prioritized = prioritizeUpstream ? (prioritySnapshot ? prioritySnapshot(marked) : marked.filter(item => item.source === "upstream")) : [];
    priorityIds = new Set(prioritized
      .filter(item => !params.productDomain || item.productDomain === params.productDomain)
      .map(item => String(item.productId)));
  }
  if (!onlySubmitted && priorityIds.size === 0) {
    const response = await loadProducts(params);
    return isCurrent() ? response : null;
  }
  if (onlySubmitted && markedIds?.size === 0) return { items: [], total: 0, totalPages: 1, ...(stage === "modification" ? { modifications: [] } : {}) };
  const rawRows = await (loadCatalog ? loadCatalog() : readCatalog(params, loadProducts));
  if (!isCurrent()) return null;
  const rows = normalizeRows(structuredClone(rawRows));
  if (stage === "modification") {
    const candidates = markedIds ? rows.filter(row => markedIds.has(String(row.id))) : rows;
    const batches = Array.from({ length: Math.ceil(candidates.length / markerBatchSize) }, (_, index) => candidates.slice(index * markerBatchSize, (index + 1) * markerBatchSize));
    const responses = await mapLimited(batches, products => isCurrent() ? loadModifications(products) : { items: [] });
    if (!isCurrent()) return null;
    markedIds = new Set();
    for (const response of responses) for (const item of response.items || []) {
      if (!Object.hasOwn(item, "reviewReady")) throw new Error("当前接口缺少提交标记，请重新加载核对");
      if (item.reviewReady) { markedIds.add(String(item.productId)); modifications.set(String(item.productId), item); }
    }
  }
  const selected = [...new Map(rows.filter(row => !onlySubmitted || markedIds.has(String(row.id))).map(row => [String(row.id), row])).values()];
  const ordered = priorityIds.size ? [
    ...selected.filter(row => priorityIds.has(String(row.id))),
    ...selected.filter(row => !priorityIds.has(String(row.id))),
  ] : selected;
  const offset = (params.page - 1) * params.pageSize;
  const items = ordered.slice(offset, offset + params.pageSize);
  return {
    items, total: selected.length, totalPages: Math.max(1, Math.ceil(selected.length / params.pageSize)),
    ...(stage === "modification" ? { modifications: items.map(row => modifications.get(String(row.id))) } : {}),
  };
}
