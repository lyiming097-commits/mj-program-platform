import { reactive, ref } from "vue";

function text(value) {
  return String(value ?? "").trim();
}

function pathKey(item = {}) {
  return JSON.stringify([
    text(item.productDomain),
    text(item.categoryA ?? item.productCategoryA),
    text(item.categoryB ?? item.productCategoryB),
  ]);
}

function errorMessage(error) {
  return error instanceof Error ? error.message : "产品档案加载失败";
}

export function activeProductCatalogSnapshot(catalog = {}) {
  const allItems = Array.isArray(catalog.items) ? catalog.items : [];
  const allTaxonomy = Array.isArray(catalog.taxonomy) ? catalog.taxonomy : [];
  const items = allItems
    .filter((item) => item?.isActive === true);
  const counts = new Map();
  items.forEach((item) => counts.set(pathKey(item), (counts.get(pathKey(item)) || 0) + 1));

  const taxonomy = [];
  const taxonomyPaths = new Set();
  allTaxonomy.forEach((item) => {
    const key = pathKey(item);
    if (!counts.has(key) || taxonomyPaths.has(key)) return;
    taxonomyPaths.add(key);
    taxonomy.push({ ...item, productCount: counts.get(key) });
  });
  items.forEach((item) => {
    const key = pathKey(item);
    if (taxonomyPaths.has(key)) return;
    taxonomyPaths.add(key);
    taxonomy.push({
      productDomain: text(item.productDomain),
      categoryA: text(item.categoryA),
      categoryB: text(item.categoryB),
      productDomainSortOrder: item.productDomainSortOrder,
      categoryASortOrder: item.categoryASortOrder,
      categoryBSortOrder: item.categoryBSortOrder,
      productCount: counts.get(key) || 0,
    });
  });

  return {
    items,
    taxonomy,
    allItems,
    allTaxonomy,
    total: items.length,
    source: catalog.source || "product-archive",
    fetchedAt: catalog.fetchedAt || "",
    generation: catalog.generation || "",
    classificationRevision: catalog.classificationRevision || "",
    softwareRequirementScopes: catalog.softwareRequirementScopes || [],
    refreshStatus: catalog.refreshStatus && typeof catalog.refreshStatus === "object"
      ? { ...catalog.refreshStatus }
      : {},
  };
}

export function createProductCatalogSnapshotLoader(fetchCatalog) {
  if (typeof fetchCatalog !== "function") throw new TypeError("fetchCatalog must be a function");

  const items = ref([]);
  const taxonomy = ref([]);
  // Existing selectors keep the active-only contract. Business ownership needs
  // the complete map, including inactive products, from the very same response.
  const allItems = ref([]);
  const allTaxonomy = ref([]);
  const loading = ref(false);
  const refreshing = ref(false);
  const loaded = ref(false);
  const error = ref("");
  const refreshError = ref("");
  const meta = reactive({
    source: "product-archive",
    fetchedAt: "",
    generation: "",
    classificationRevision: "",
    softwareRequirementScopes: [],
    total: 0,
    refreshStatus: {},
  });
  let currentRequest = null;
  let generationRequest = null;
  let revision = 0;

  function snapshot() {
    return {
      items: items.value,
      taxonomy: taxonomy.value,
      allItems: allItems.value,
      allTaxonomy: allTaxonomy.value,
      ...meta,
    };
  }

  function request({ force = false, beforeLoad = null } = {}) {
    if (!force && currentRequest) return currentRequest;
    if (!force && loaded.value) return Promise.resolve(snapshot());

    const requestRevision = ++revision;
    const replacing = loaded.value;
    if (replacing) {
      refreshing.value = true;
      refreshError.value = "";
    } else {
      loading.value = true;
      error.value = "";
    }

    const pending = Promise.resolve()
      .then(() => typeof beforeLoad === "function" ? beforeLoad() : null)
      .then(() => fetchCatalog())
      .then((catalog) => {
        if (requestRevision !== revision) return snapshot();
        const next = activeProductCatalogSnapshot(catalog);
        items.value = next.items;
        taxonomy.value = next.taxonomy;
        allItems.value = next.allItems;
        allTaxonomy.value = next.allTaxonomy;
        Object.assign(meta, {
          source: next.source,
          fetchedAt: next.fetchedAt,
          generation: next.generation,
          classificationRevision: next.classificationRevision,
          softwareRequirementScopes: next.softwareRequirementScopes,
          total: next.total,
          refreshStatus: next.refreshStatus,
        });
        loaded.value = true;
        error.value = "";
        refreshError.value = "";
        return next;
      })
      .catch((reason) => {
        if (requestRevision === revision) {
          if (replacing) refreshError.value = errorMessage(reason);
          else error.value = errorMessage(reason);
        }
        throw reason;
      })
      .finally(() => {
        if (requestRevision !== revision) return;
        loading.value = false;
        refreshing.value = false;
        if (currentRequest === pending) currentRequest = null;
      });
    currentRequest = pending;
    return pending;
  }

  function applyMatchingMeta(catalogMeta) {
    if (!catalogMeta || text(catalogMeta.generation) !== meta.generation) return;
    Object.assign(meta, {
      source: catalogMeta.source || meta.source,
      fetchedAt: catalogMeta.fetchedAt || meta.fetchedAt,
      refreshStatus: catalogMeta.refreshStatus && typeof catalogMeta.refreshStatus === "object"
        ? { ...catalogMeta.refreshStatus }
        : meta.refreshStatus,
    });
  }

  function ensureGeneration(value, catalogMeta = null) {
    const generation = text(value);
    const classificationChanged = catalogMeta && text(catalogMeta.classificationRevision) !== meta.classificationRevision;
    if (!classificationChanged && (!generation || (loaded.value && meta.generation === generation))) {
      applyMatchingMeta(catalogMeta);
      return Promise.resolve(snapshot());
    }
    if (!loaded.value) {
      if (!currentRequest) return request();
      return currentRequest.then(() => ensureGeneration(generation, catalogMeta));
    }
    const version = `${generation}:${catalogMeta?.classificationRevision || ""}`;
    if (generationRequest?.generation === version) return generationRequest.promise;
    if (currentRequest) return currentRequest.then(() => ensureGeneration(generation, catalogMeta));

    const pending = request({ force: true }).finally(() => {
      if (generationRequest?.promise === pending) generationRequest = null;
    });
    generationRequest = { generation: version, promise: pending };
    return pending;
  }

  return {
    items,
    taxonomy,
    allItems,
    allTaxonomy,
    loading,
    refreshing,
    loaded,
    error,
    refreshError,
    meta,
    ensureGeneration,
    load: () => request(),
    reload: () => request({ force: true }),
    refresh: (refreshCatalog) => request({ force: true, beforeLoad: refreshCatalog }),
  };
}
