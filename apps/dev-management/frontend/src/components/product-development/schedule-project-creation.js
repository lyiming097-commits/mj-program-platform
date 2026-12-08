// Capture only this visible product group's selection, independently of other groups.
export function scheduleProjectCreationContext(group, selectedIds = [], type = "hardware") {
  if (group?.type !== "product" || !group.product) return null;
  const selected = new Set(selectedIds.map(String));
  const requirements = group.items.filter((item) => selected.has(String(item.id))).map((item) => ({ id: item.id }));
  if (!requirements.length) return null;
  const item = group.items[0];
  const preview = group.product;
  const custom = item.productSource === "custom";
  const productId = Number(custom ? item.customScopeNodeId || item.customProductId : item.productArchiveId);
  const name = String(preview.name || item.product || group.name).trim();
  const product = {
    productSource: custom ? "custom" : "archive",
    productArchiveId: custom ? null : productId,
    customTreeId: custom ? Number(item.customTreeId) || null : null,
    customProductId: custom ? productId : null,
    customProduct: custom ? { ...preview } : null,
    productPath: (item.productPath || []).map((node) => ({ ...node })),
    productDomain: item.productDomain || "",
    productCategoryA: item.productCategoryA || preview.categoryA || "",
    productCategoryB: item.productCategoryB || preview.categoryB || "",
    product: name,
    productKingdeeCode: preview.kingdeeCode || item.productKingdeeCode || "",
    productIsActive: preview.isActive,
  };
  const software = type === "software";
  return {
    type, key: group.key, requirements,
    initialProjectName: `${name}-${software ? "软件" : "硬件"}修复`,
    initialProjectType: software ? "软件优化修复" : "硬件优化修复",
    initialProduct: { products: [product] },
    disabledReason: preview.isActive === false ? "该产品已停用，不能新建关联项目"
      : preview.isHistorical || !Number.isSafeInteger(productId) || productId <= 0
        ? "该产品已失效，不能新建关联项目" : "",
  };
}
