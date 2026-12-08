import { customProductNodeLevelLabel } from "./custom-product-level.js";
import { sortCustomProductNodesByApiOrder } from "./custom-product-node-sort.js";
import { archiveRequirementsBySoftwareProduct, summarizeSoftwareRequirementTree } from "./software-product-archive.js";

function text(value) {
  return String(value ?? "").trim();
}

function requirementNode(item) {
  return {
    id: item.viewKey || `requirement:${encodeURIComponent(text(item?.id))}`,
    kind: "requirement",
    title: item?.title || "未命名软件需求",
    requirementCount: 1,
    item,
    children: [],
  };
}

function nodeSearchValues(node) {
  return [
    node.name,
    node.levelLabel,
    node.abbreviation,
    node.model,
    node.internalCode,
    node.brand,
    node.lifecycle,
    ...(node.path || []).map((entry) => entry.name),
  ];
}

export function requirementSearchValues(item) {
  return [
    item.id,
    item.requirementNo,
    item.title,
    item.requirementType,
    item.createdBy,
    item.createdByUserId,
    item.owner,
    item.customer,
    item.product,
    item.productKingdeeCode,
    item.archivePath,
    ...(item.productPath || []).map((entry) => entry?.name),
  ];
}

function normalizedBuildOptions(options) {
  if (typeof options === "string") return { searchQuery: options, pruneEmpty: false, scopeNodeId: null };
  return {
    searchQuery: options?.searchQuery || "",
    pruneEmpty: options?.pruneEmpty === true,
    preserveCatalog: options?.preserveCatalog === true,
    preserveApiOrder: options?.preserveApiOrder === true,
    scopeNodeId: Number(options?.scopeNodeId) || null,
  };
}

function restrictCatalogChildrenToScope(children, scopeNodeId) {
  if (!scopeNodeId) return children;
  for (const child of children) {
    if (Number(child.rawNodeId) === Number(scopeNodeId)) return [child];
    const scopedChildren = restrictCatalogChildrenToScope(child.catalogChildren || [], scopeNodeId);
    if (!scopedChildren.length) continue;
    const scopedChild = scopedChildren[0];
    return [{
      ...child,
      productCount: scopedChild.productCount,
      requirementCount: scopedChild.requirementCount,
      directRequirementCount: 0,
      catalogChildCount: 1,
      requirementChildren: [],
      catalogChildren: [scopedChild],
      children: [scopedChild],
    }];
  }
  return [];
}

export function buildCustomSoftwareDefectSourceTree(tree, requirements = [], options = {}) {
  if (!tree) return null;
  const { searchQuery, pruneEmpty, preserveCatalog, preserveApiOrder, scopeNodeId } = normalizedBuildOptions(options);
  const query = text(searchQuery).toLocaleLowerCase("zh-CN");
  const directRequirements = new Map();
  const archiveByProduct = archiveRequirementsBySoftwareProduct(tree, options.archiveRequirements);
  requirements
    .filter((item) => item.productSource === "custom" && Number(item.customTreeId) === Number(tree.id))
    .forEach((item) => {
      const key = Number(item.customScopeNodeId);
      if (!directRequirements.has(key)) directRequirements.set(key, []);
      directRequirements.get(key).push(item);
    });
  const nodesByParent = new Map();
  (tree.nodes || []).forEach((node) => {
    const key = node.parentId == null ? "root" : Number(node.parentId);
    if (!nodesByParent.has(key)) nodesByParent.set(key, []);
    nodesByParent.get(key).push(node);
  });
  nodesByParent.forEach((nodes, key) => nodesByParent.set(key, preserveApiOrder
    ? sortCustomProductNodesByApiOrder(nodes)
    : nodes.sort((left, right) => (
      Number(left.sortOrder || 0) - Number(right.sortOrder || 0)
      || text(left.name).localeCompare(text(right.name), "zh-CN")
      || Number(left.id) - Number(right.id)
    ))));

  function buildBase(node) {
    const directItems = [...(directRequirements.get(Number(node.id)) || []), ...(archiveByProduct.get(Number(node.id)) || [])];
    const catalogChildren = (nodesByParent.get(Number(node.id)) || [])
      .map(buildBase)
      .filter(Boolean);
    if (!preserveCatalog && pruneEmpty && !directItems.length && !catalogChildren.length) return null;
    const requirementChildren = directItems.map(requirementNode);
    const isProduct = node.kind === "product";
    const product = isProduct ? {
      productSource: "custom",
      customTreeId: Number(tree.id),
      customProductId: Number(node.id),
      name: node.name,
      abbr: node.abbreviation,
      model: node.model,
      kingdeeCode: node.internalCode,
      brand: node.brand,
      lifecycle: node.lifecycle,
      isActive: node.effectiveActive,
      isHistorical: !node.active,
      hasCoverImage: node.hasCover,
      coverThumbnailUrl: node.coverThumbnailUrl,
      coverPreviewUrl: node.coverPreviewUrl,
    } : null;
    return {
      id: `custom:${node.id}`,
      rawNodeId: Number(node.id),
      kind: isProduct ? "product" : node.kind,
      title: node.name,
      levelLabel: customProductNodeLevelLabel(node),
      productCount: (isProduct ? 1 : 0)
        + catalogChildren.reduce((total, child) => total + child.productCount, 0),
      requirementCount: requirementChildren.length
        + catalogChildren.reduce((total, child) => total + child.requirementCount, 0),
      directRequirementCount: requirementChildren.length,
      catalogChildCount: catalogChildren.length,
      product,
      productSource: "custom",
      customTreeId: Number(tree.id),
      customScopeNodeId: Number(node.id),
      productScopeLevel: node.kind === "domain"
        ? "customDomain"
        : node.kind === "product" ? "customProduct" : "customDirectory",
      productPath: node.path || [],
      effectiveActive: node.effectiveActive,
      isHistorical: !node.active,
      sourceNode: node,
      hasArchiveLinks: isProduct && (Boolean(node.archiveLinks?.length) || archiveByProduct.has(Number(node.id))),
      requirementChildren,
      catalogChildren,
      children: [...requirementChildren, ...catalogChildren],
    };
  }

  function searchBuiltNode(source) {
    if (!query) return source;
    const node = source.sourceNode;
    const requirementChildren = (source.requirementChildren || []).filter((requirement) => (
      requirementSearchValues(requirement.item)
        .some((value) => text(value).toLocaleLowerCase("zh-CN").includes(query))
    ));
    const catalogChildren = (source.catalogChildren || []).map(searchBuiltNode).filter(Boolean);
    const selfMatches = nodeSearchValues(node)
      .some((value) => text(value).toLocaleLowerCase("zh-CN").includes(query));
    if (!preserveCatalog && !selfMatches && !requirementChildren.length && !catalogChildren.length) return null;
    return {
      ...source,
      productCount: (source.kind === "product" ? 1 : 0)
        + catalogChildren.reduce((total, child) => total + child.productCount, 0),
      requirementCount: requirementChildren.length
        + catalogChildren.reduce((total, child) => total + child.requirementCount, 0),
      directRequirementCount: requirementChildren.length,
      catalogChildCount: catalogChildren.length,
      requirementChildren,
      catalogChildren,
      children: [...requirementChildren, ...catalogChildren],
    };
  }

  const baseChildren = (nodesByParent.get("root") || []).map(buildBase).filter(Boolean);
  const scopedChildren = restrictCatalogChildrenToScope(baseChildren, scopeNodeId);
  const children = query ? scopedChildren.map(searchBuiltNode).filter(Boolean) : scopedChildren;
  return summarizeSoftwareRequirementTree({
    id: `custom-tree:${tree.id}`,
    kind: "root",
    title: tree.name,
    productCount: children.reduce((total, child) => total + child.productCount, 0),
    requirementCount: children.reduce((total, child) => total + child.requirementCount, 0),
    productSource: "custom",
    customTreeId: Number(tree.id),
    requirementChildren: [],
    catalogChildren: children,
    children,
  });
}

export function collectCustomExpandedIds(sourceTree) {
  const result = new Set();
  function visit(node) {
    if (!node) return;
    if (node.kind !== "root" && node.children?.length) result.add(node.id);
    (node.catalogChildren || []).forEach(visit);
  }
  visit(sourceTree);
  return result;
}

export function customScopeFromNode(data) {
  return {
    id: data.id,
    kind: data.kind,
    productSource: "custom",
    customTreeId: Number(data.customTreeId),
    customScopeNodeId: Number(data.customScopeNodeId),
    productScopeLevel: data.productScopeLevel,
    productArchiveId: null,
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
    product: data.kind === "product" ? data.product?.name || "" : "",
    productKingdeeCode: data.kind === "product" ? data.product?.kingdeeCode || "" : "",
    productPath: data.productPath || [],
    path: (data.productPath || []).map((entry) => entry.name),
  };
}
