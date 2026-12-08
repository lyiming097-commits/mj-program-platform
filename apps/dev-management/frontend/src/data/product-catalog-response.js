export function normalizeProductCatalogResponse(data = {}) {
  const items = Array.isArray(data?.items) ? data.items : Array.isArray(data) ? data : [];
  return {
    source: data?.source || "product-archive",
    fetchedAt: data?.fetchedAt || "",
    total: Number(data?.total || 0),
    generation: String(data?.generation || ""),
    classificationRevision: String(data?.classificationRevision || ""),
    softwareRequirementScopes: Array.isArray(data?.softwareRequirementScopes) ? data.softwareRequirementScopes : [],
    refreshStatus: data?.refreshStatus && typeof data.refreshStatus === "object"
      ? { ...data.refreshStatus }
      : {},
    taxonomy: (Array.isArray(data?.taxonomy) ? data.taxonomy : []).map((item) => ({
      ...item,
      productCount: Number(item?.productCount || 0),
    })),
    items: items.map((item) => ({
      ...item,
      productArchiveId: Number(item.productArchiveId),
      kingdeeCode: String(item.kingdeeCode || "").trim(),
      name: String(item.name || "").trim(),
      abbr: String(item.abbr || "").trim(),
      model: String(item.model || "").trim(),
      brand: String(item.brand || "").trim(),
      hasCoverImage: item.hasCoverImage === true,
      productDomain: String(item.productDomain || "").trim(),
      categoryA: String(item.categoryA || "").trim(),
      categoryB: String(item.categoryB || "").trim(),
      isActive: Boolean(item.isActive),
    })),
    ...(Object.prototype.hasOwnProperty.call(data || {}, "page") ? {
      page: Number(data?.page || 1),
      pageSize: Number(data?.pageSize || 50),
      totalPages: Number(data?.totalPages || 0),
    } : {}),
  };
}
