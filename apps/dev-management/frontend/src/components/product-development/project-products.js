import { requirementCoversProduct } from "../../data/product-catalog-selection.js";
import { buildRequirementProductPreview } from "./requirement-product-preview.js";

export function projectProductCard(product = {}, catalogProducts = [], catalogLoaded = false) {
  const custom = product.productSource === "custom";
  const preview = buildRequirementProductPreview({
    ...product,
    productScopeLevel: custom ? "customProduct" : "product",
  }, catalogProducts) || {
    name: product.customProduct?.name || product.product || "历史产品",
    kingdeeCode: product.productKingdeeCode || "",
    isActive: product.productIsActive ?? null,
    isHistorical: true,
  };
  // A missing cache entry only establishes archive history after a successful load.
  if (!custom && Number(product.productArchiveId) > 0 && !catalogLoaded && product.productIsActive !== false) preview.isHistorical = false;
  return preview;
}

export function projectProductCardStatus(product = {}) {
  if (product.isActive === false) return "已停用";
  if (product.isHistorical) return "历史";
  return product.lifecycle || (product.isActive === true ? "有效" : "未确认");
}

export function projectProductKey(product = {}) {
  return product.productSource === "custom"
    ? `custom:${Number(product.customTreeId) || 0}:${Number(product.customProductId) || 0}`
    : `archive:${Number(product.productArchiveId) || 0}`;
}

export function projectProducts(project = {}) {
  const values = Array.isArray(project.products) ? project.products
    : project.productArchiveId || project.customProductId || project.product ? [project] : [];
  const unique = new Map();
  for (const product of values) {
    const normalized = { ...product, productSource: product.productSource === "custom" ? "custom" : "archive" };
    unique.set(projectProductKey(normalized), normalized);
  }
  return [...unique.values()];
}

export function projectProductSelections(products = []) {
  return projectProducts({ products }).map((product) => product.productSource === "custom"
    ? { productSource: "custom", customProductId: Number(product.customProductId) }
    : { productSource: "archive", productArchiveId: Number(product.productArchiveId) });
}

export function projectMatchesRequirementScope(requirement, project, { requireActive = false, allowUnassigned = false } = {}) {
  const products = projectProducts(project);
  return (allowUnassigned && products.length === 0) || products.some((product) => (
    (!requireActive || product.productIsActive !== false)
    && requirementCoversProduct(requirement, product)
  ));
}

export function projectProductPath(product = {}) {
  return (product.productPath?.length ? product.productPath.map((entry) => entry?.name)
    : [product.productDomain, product.productCategoryA, product.productCategoryB, product.product]).filter(Boolean).join(" / ");
}

export function projectProductDescription(project) {
  return projectProducts(project).map((product) => projectProductPath(product) || product.product || "历史产品").join("；") || "未指定产品";
}

export function projectProductSearchValues(project) {
  return projectProducts(project).flatMap((product) => [
    product.productDomain, product.productCategoryA, product.productCategoryB, product.product,
    product.productKingdeeCode, product.customProduct?.name,
    product.productSource === "custom" ? "自定义产品树" : "产品档案",
    ...(product.productPath || []).map((entry) => entry?.name),
  ]);
}
