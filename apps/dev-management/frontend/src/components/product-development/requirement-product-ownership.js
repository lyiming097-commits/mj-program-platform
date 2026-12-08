import { buildRequirementProductPreview } from "./requirement-product-preview.js";

function customProductCard(node, treeId) {
  return buildRequirementProductPreview({
    productSource: "custom",
    productScopeLevel: "customProduct",
    customTreeId: treeId,
    customScopeNodeId: node.id,
    customProduct: node,
  });
}

function compareNodes(left, right) {
  return Number(left.sortOrder || 0) - Number(right.sortOrder || 0)
    || String(left.name || "").localeCompare(String(right.name || ""), "zh-CN")
    || Number(left.id) - Number(right.id);
}

export function customOwnershipCardContext(scope, tree, initialRequirement = null) {
  if (scope?.source !== "custom" || !Number(scope.treeId) || !Number(scope.nodeId)) return null;
  const treeId = Number(scope.treeId);
  // Never project a response for a different tree into the current selection.
  const currentTree = Number(tree?.id) === treeId ? tree : null;
  const nodes = currentTree?.nodes || [];
  const node = nodes.find((item) => Number(item.id) === Number(scope.nodeId));
  const matchesSnapshot = initialRequirement?.productSource === "custom"
    && Number(initialRequirement.customTreeId) === treeId
    && Number(initialRequirement.customScopeNodeId) === Number(scope.nodeId);
  const snapshotPath = matchesSnapshot ? initialRequirement.productPath || [] : [];
  const path = node?.path?.length ? node.path : snapshotPath;
  const isProduct = node ? node.kind === "product"
    : matchesSnapshot && initialRequirement.productScopeLevel === "customProduct";
  const parentId = isProduct ? Number(node?.parentId || path.at(-2)?.id) || null : Number(scope.nodeId);
  const directory = nodes.find((item) => Number(item.id) === parentId && ["domain", "directory"].includes(item.kind));
  const directoryPath = directory?.path?.length ? directory.path : isProduct ? path.slice(0, -1) : path;
  const activeTree = currentTree && currentTree.active !== false;
  const products = activeTree && directory && directory.effectiveActive !== false && directory.active !== false
    ? nodes.filter((item) => item.kind === "product"
      && Number(item.parentId) === parentId && item.effectiveActive !== false && item.active !== false)
      .sort(compareNodes).map((item) => customProductCard(item, treeId)) : [];
  const activeProduct = products.find((item) => Number(item.customProductId) === Number(scope.nodeId));
  const snapshotProduct = matchesSnapshot ? buildRequirementProductPreview(initialRequirement) : null;
  const selectedProduct = isProduct ? activeProduct || ((node || snapshotProduct) ? {
    ...(node ? customProductCard(node, treeId) : snapshotProduct),
    isHistorical: true,
    isActive: false,
    disabled: true,
  } : null) : null;
  return {
    contextKey: `custom:${treeId}:${parentId || "unresolved"}`,
    pathLabel: [currentTree?.name, ...directoryPath.map((entry) => entry.name)].filter(Boolean).join(" / "),
    directoryScope: activeTree && directory && directory.effectiveActive !== false && directory.active !== false
      ? { source: "custom", treeId, nodeId: parentId } : null,
    products,
    selectedProduct,
    selectedProductId: isProduct ? Number(scope.nodeId) : null,
  };
}
