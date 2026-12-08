export const ARCHIVE_REQUIREMENT_LABEL = "关联产品档案需求";
export const ARCHIVE_REQUIREMENT_STAGES = Object.freeze(["待审核", "未排期", "待讨论", "排期中", "开发中", "暂停", "已完成", "已驳回"]);

export function archiveLinkKey(link) {
  return JSON.stringify(link.productScopeLevel === "product"
    ? ["product", Number(link.productArchiveId)]
    : [link.productScopeLevel, link.productDomain || "", link.productCategoryA || "", link.productCategoryB || ""]);
}

export function archiveLinkPath(link) {
  return link.pathText || [link.productDomain, link.productCategoryA, link.productCategoryB, link.product].filter(Boolean).join(" / ");
}

export function archiveLinkProduct(link, products = [], { loaded = false } = {}) {
  if (link.productScopeLevel !== "product") return null;
  const productArchiveId = Number(link.productArchiveId);
  const current = products.find((item) => Number(item.productArchiveId) === productArchiveId);
  return {
    ...current,
    productArchiveId,
    name: current?.name || link.product || "未命名产品",
    productDomain: current?.productDomain ?? link.productDomain ?? "",
    categoryA: current?.categoryA ?? link.productCategoryA ?? "",
    categoryB: current?.categoryB ?? link.productCategoryB ?? "",
    isActive: link.available === false ? false : current?.isActive,
    isHistorical: link.available === false || (loaded && !current),
  };
}

export function archiveLinkFromSelection(scope, products = []) {
  if (scope.source === "custom" || !scope.domain) return null;
  const product = products.find((item) => Number(item.productArchiveId) === Number(scope.productId));
  if (scope.productId && (!product || product.isActive === false)) return null;
  return {
    productScopeLevel: scope.productId ? "product" : scope.categoryB ? "categoryB" : scope.categoryA ? "categoryA" : "productDomain",
    productArchiveId: scope.productId ? Number(scope.productId) : null,
    productDomain: scope.domain,
    productCategoryA: scope.categoryA || "",
    productCategoryB: scope.categoryB || "",
    product: product?.name || "",
  };
}

export function softwareRequirementKey(item) {
  return `${isLinkedHardwareRequirement(item) ? "hardware" : "software"}:${item.id}`;
}

export function isLinkedHardwareRequirement(item) {
  return item.isLinkedArchiveRequirement && item.recordKind !== "software";
}

export function archiveRequirementsBySoftwareProduct(tree, requirements = []) {
  const productIds = new Set((tree?.nodes || []).filter((node) => node.kind === "product").map((node) => Number(node.id)));
  const byProduct = new Map();
  for (const item of requirements) {
    for (const productId of new Set((item.softwareProductIds || []).map(Number))) {
      if (!productIds.has(productId)) continue;
      if (!byProduct.has(productId)) byProduct.set(productId, new Map());
      byProduct.get(productId).set(softwareRequirementKey({ ...item, isLinkedArchiveRequirement: true }), {
        ...item, isLinkedArchiveRequirement: true, softwareProductId: productId,
        viewKey: `archive-requirement:${item.recordKind || "hardware"}:${productId}:${item.id}`,
        archivePath: archiveLinkPath(item),
      });
    }
  }
  return new Map([...byProduct].map(([id, items]) => [id, [...items.values()]]));
}

export function softwareRequirementCounts(items = []) {
  const software = new Set();
  const archive = new Set();
  for (const item of items) (isLinkedHardwareRequirement(item) ? archive : software).add(String(item.id));
  return { softwareRequirementCount: software.size, archiveRequirementCount: archive.size, requirementCount: software.size + archive.size };
}

export function summarizeSoftwareRequirementTree(node) {
  function visit(current) {
    const items = (current.requirementChildren || []).map((child) => child.item);
    for (const child of current.catalogChildren || []) items.push(...visit(child));
    Object.assign(current, softwareRequirementCounts(items));
    return items;
  }
  if (node) visit(node);
  return node;
}
