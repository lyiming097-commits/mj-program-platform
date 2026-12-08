import { isSoftwareArchiveScope } from "./archive-requirement-classification.js";

export function productTransferSelection(scope, trees = new Map(), softwareScopes = []) {
  if (scope?.source === "custom") {
    const tree = trees.get(Number(scope.treeId));
    const node = tree?.nodes?.find((item) => Number(item.id) === Number(scope.nodeId));
    if (!node || node.effectiveActive === false || tree.active === false) return null;
    return {
      kind: tree.productType,
      payload: { productSource: "custom", customScopeNodeId: Number(node.id),
        productScopeLevel: { domain: "customDomain", directory: "customDirectory", product: "customProduct" }[node.kind] },
    };
  }
  if (!scope?.domain) return null;
  const archiveScope = {
    productSource: "archive",
    productScopeLevel: scope.productId ? "product" : scope.levelFour ? "levelFour" : scope.categoryB ? "categoryB" : scope.categoryA ? "categoryA" : "productDomain",
    productArchiveId: Number(scope.productId) || null,
    productDomain: scope.domain,
    productCategoryA: scope.categoryA || "",
    productCategoryB: scope.categoryB || "",
    ...(scope.levelFour ? { levelFour: scope.levelFour } : {}),
  };
  return { kind: isSoftwareArchiveScope(archiveScope, softwareScopes) ? "software" : "hardware", payload: {
    ...archiveScope,
  } };
}

export function requiresProductTransferStageReset(sourceKind, targetKind, stage) {
  return sourceKind === "hardware" && targetKind === "software" && ["待审核", "已驳回"].includes(stage);
}

// Save ordinary edits against the existing scope before the dedicated,
// transactional product transfer. A regular hardware PATCH rejects software trees.
export function withRequirementProductScope(values, scope) {
  const result = { ...values };
  for (const field of [
    "productSource", "productScopeLevel", "productArchiveId", "customTreeId",
    "customScopeNodeId", "productDomain", "productCategoryA", "productCategoryB",
    "levelFour", "product", "productKingdeeCode", "productPath",
  ]) result[field] = scope[field];
  return result;
}
