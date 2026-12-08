// Resolve concrete products by stable ID, never by an old name or directory.
// A scoped/failed catalog cannot prove deletion: absent products keep API data.
export function resolveArchiveRequirementProduct(item, products = []) {
  if (item?.productSource === "custom" || (item?.productScopeLevel || "product") !== "product") return item;
  const product = products instanceof Map
    ? products.get(Number(item?.productArchiveId))
    : products.find((row) => Number(row.productArchiveId) === Number(item?.productArchiveId));
  if (!product) return item;
  const result = {
    ...item,
    productDomain: product.productDomain || "",
    productCategoryA: product.categoryA ?? product.productCategoryA ?? "",
    productCategoryB: product.categoryB ?? product.productCategoryB ?? "",
    levelFour: product.levelFour || "",
    product: product.name ?? product.product ?? "",
    productKingdeeCode: product.kingdeeCode || "",
    productIsActive: product.isActive,
    productIsDeleted: false,
  };
  result.productPath = [
    ["productDomain", result.productDomain], ["categoryA", result.productCategoryA],
    ["categoryB", result.productCategoryB], ["levelFour", result.levelFour], ["product", result.product],
  ].filter(([, name]) => name).map(([kind, name]) => ({
    kind, name, ...(kind === "product" ? { id: Number(item.productArchiveId) } : {}),
  }));
  return result;
}

export function resolveArchiveRequirementProducts(items = [], products = []) {
  const byId = new Map(products.map((row) => [Number(row.productArchiveId), row]));
  return items.map((item) => resolveArchiveRequirementProduct(item, byId));
}
