function text(value) {
  return String(value ?? "").trim();
}

function normalizedActivity(value) {
  if (value === true) return true;
  if (value === false) return false;
  return null;
}

export function buildRequirementProductPreview(requirement = {}, catalogProducts = []) {
  if (requirement.productSource === "custom") {
    const customProductId = Number(requirement.customScopeNodeId || requirement.customProductId);
    if (
      requirement.productScopeLevel !== "customProduct"
      || !Number.isInteger(customProductId)
      || customProductId <= 0
    ) return null;
    const current = requirement.customProduct || {};
    const effectiveActive = normalizedActivity(
      current.isActive ?? current.effectiveActive ?? requirement.productIsActive,
    );
    return {
      ...current,
      productSource: "custom",
      customProductId,
      customTreeId: Number(requirement.customTreeId || current.customTreeId) || null,
      name: text(current.name) || text(requirement.product),
      abbr: text(current.abbr || current.abbreviation),
      model: text(current.model),
      brand: text(current.brand),
      kingdeeCode: text(current.kingdeeCode || current.internalCode) || text(requirement.productKingdeeCode),
      lifecycle: text(current.lifecycle),
      hasCoverImage: current.hasCoverImage === true || current.hasCover === true,
      coverThumbnailUrl: text(current.coverThumbnailUrl),
      coverPreviewUrl: text(current.coverPreviewUrl),
      isActive: effectiveActive,
      isHistorical: effectiveActive === false,
    };
  }
  const productArchiveId = Number(requirement.productArchiveId);
  if (
    requirement.productScopeLevel !== "product"
    || !Number.isInteger(productArchiveId)
    || productArchiveId <= 0
  ) return null;

  const requirementActivity = normalizedActivity(requirement.productIsActive);
  const catalogProduct = catalogProducts.find(
      (product) => Number(product?.productArchiveId) === productArchiveId,
    ) || null;
  const catalogActivity = normalizedActivity(catalogProduct?.isActive);
  const isHistorical = !catalogProduct && (requirement.productIsDeleted === true
    || (requirement.productIsDeleted === undefined && requirementActivity === null));

  return {
    ...(catalogProduct || {}),
    productArchiveId,
    productDomain: text(catalogProduct?.productDomain ?? requirement.productDomain),
    categoryA: text(catalogProduct?.categoryA ?? requirement.productCategoryA),
    categoryB: text(catalogProduct?.categoryB ?? requirement.productCategoryB),
    name: text(catalogProduct?.name) || text(requirement.product),
    abbr: text(catalogProduct?.abbr),
    model: text(catalogProduct?.model),
    brand: text(catalogProduct?.brand),
    kingdeeCode: text(catalogProduct?.kingdeeCode) || text(requirement.productKingdeeCode),
    lifecycle: text(catalogProduct?.lifecycle),
    hasCoverImage: catalogProduct?.hasCoverImage === true,
    isActive: requirementActivity ?? catalogActivity,
    isHistorical,
  };
}

export function requirementProductPreviewStatus(product) {
  if (!product) return "";
  if (product.isHistorical) return "历史";
  if (product.isActive === false) return "已淘汰";
  return text(product.lifecycle) || "有效";
}
