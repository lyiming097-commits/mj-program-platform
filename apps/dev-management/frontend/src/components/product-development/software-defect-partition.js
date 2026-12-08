import { archiveRequirementsBySoftwareProduct, softwareRequirementCounts, softwareRequirementKey } from "./software-product-archive.js";
const text = (value) => String(value ?? "").trim();
const normalize = (value) => text(value).toLocaleLowerCase("zh-CN");
export const SOFTWARE_DEFECT_PARTITION_ROOT_TITLE = "产品目录";
export const SOFTWARE_DEFECT_PARTITION_COLORS = Object.freeze(["#2a78d6", "#eb6834", "#1baf7a"]);
export function softwareDefectPartitionColor(rowIndex) {
  const index = Number(rowIndex);
  return SOFTWARE_DEFECT_PARTITION_COLORS[Number.isSafeInteger(index) && index >= 0 ? index % SOFTWARE_DEFECT_PARTITION_COLORS.length : 0];
}
const cardMinWidth = 180;
const rowGap = 14;
const partitionPadding = 12;
const partitionBorderWidth = 1;
const partitionInset = (partitionPadding + partitionBorderWidth) * 2;
const directoryMinWidth = cardMinWidth + partitionInset;
export const SOFTWARE_DEFECT_PARTITION_METRICS = Object.freeze({
  cardMinWidth,
  rowGap,
  partitionPadding,
  partitionBorderWidth,
  directoryMinWidth,
  domainMinWidth: directoryMinWidth * 2 + rowGap + partitionInset,
});

// Mixed rows need enough room for their widest container and its nested cards.
export function softwareDefectPartitionRowMinWidth(nodes = []) {
  const metrics = SOFTWARE_DEFECT_PARTITION_METRICS;
  return nodes.reduce((width, node) => Math.max(width, node.kind !== "partition"
    ? metrics.cardMinWidth
    : node.depth === 1 ? metrics.domainMinWidth : metrics.directoryMinWidth), metrics.cardMinWidth);
}

// Map insertion order preserves the API's order within each shared sortOrder row.
export function softwareDefectPartitionRows(nodes = []) {
  const groups = new Map();
  for (const node of nodes) {
    const order = Number(node.sortOrder) || 0;
    if (!groups.has(order)) groups.set(order, []);
    groups.get(order).push(node);
  }
  return [...groups].sort(([a], [b]) => a - b).map(([sortOrder, items]) => ({
    sortOrder,
    items,
  }));
}

export function buildSoftwareDefectPartitions(tree, requirements = [], options = {}) {
  if (!tree) return null;
  const query = normalize(options.searchQuery);
  const preserveCatalog = options.preserveCatalog === true;
  const scopeId = Number(options.scopeNodeId) || null;
  const nodes = tree.nodes || [];
  const byId = new Map(nodes.map((node) => [Number(node.id), node]));
  const byParent = new Map();
  const directItems = new Map();
  const entries = new Map();
  const archiveByProduct = archiveRequirementsBySoftwareProduct(tree, options.archiveRequirements);
  const directoryEntryIds = new Set((options.catalogRequirements || requirements)
    .filter((item) => item.productSource === "custom" && Number(item.customTreeId) === Number(tree.id))
    .map((item) => Number(item.customScopeNodeId)));
  nodes.forEach((node) => {
    const parent = node.parentId == null ? null : Number(node.parentId);
    if (!byParent.has(parent)) byParent.set(parent, []);
    byParent.get(parent).push(node);
  });
  // Assign colors before filtering so hidden rows do not recolor the remaining ones.
  const rootColors = new Map();
  softwareDefectPartitionRows(byParent.get(null) || []).forEach((row, index) => {
    row.items.forEach((node) => rootColors.set(Number(node.id), softwareDefectPartitionColor(index)));
  });
  requirements.filter((item) => item.productSource === "custom"
    && Number(item.customTreeId) === Number(tree.id)).forEach((item) => {
    const id = Number(item.customScopeNodeId);
    if (!directItems.has(id)) directItems.set(id, []);
    directItems.get(id).push(item);
  });

  function ancestors(node) {
    const result = [];
    const seen = new Set();
    for (let current = node; current && !seen.has(Number(current.id)); current = byId.get(Number(current.parentId))) {
      seen.add(Number(current.id));
      result.unshift(current);
      if (current.parentId == null) break;
    }
    return result;
  }

  function build(node, visiting = new Set()) {
    const id = Number(node.id);
    if (visiting.has(id)) return null;
    const pathNodes = ancestors(node);
    const inScope = !scopeId || pathNodes.some((part) => Number(part.id) === scopeId);
    const isScopeAncestor = scopeId && ancestors(byId.get(scopeId)).some((part) => Number(part.id) === id);
    if (!inScope && !isScopeAncestor) return null;
    const nodeMatches = !query || pathNodes.some((part) => [
      part.name, part.model, part.internalCode, part.abbreviation, part.brand,
    ].some((value) => normalize(value).includes(query)));
    const items = inScope ? [...(directItems.get(id) || []), ...(archiveByProduct.get(id) || [])].filter((item) => nodeMatches || [
      item.id, item.requirementNo, item.title, item.requirementType, item.createdBy,
      item.createdByUserId, item.owner, item.customer, item.product, item.productKingdeeCode,
      item.archivePath,
      ...(item.productPath || []).map((part) => part?.name),
    ].some((value) => normalize(value).includes(query))) : [];
    const nextVisiting = new Set(visiting).add(id);
    const children = (byParent.get(id) || []).map((child) => build(child, nextVisiting)).filter(Boolean);
    if ((options.pruneFiltered || (!preserveCatalog && options.pruneEmpty)) && !items.length && !children.length) return null;
    if (!preserveCatalog && query && !nodeMatches && !items.length && !children.length) return null;
    const isProduct = node.kind === "product";
    const hasEntry = isProduct || items.length > 0 || (preserveCatalog && !options.pruneFiltered && inScope && directoryEntryIds.has(id));
    const key = `${isProduct ? "product" : "directory"}:${id}`;
    const entry = {
      key, nodeId: id, kind: isProduct ? "product" : "directory", name: node.name,
      accentColor: rootColors.get(Number(pathNodes[0]?.id)) || SOFTWARE_DEFECT_PARTITION_COLORS[0],
      model: text(node.model) || text(node.internalCode),
      path: pathNodes.map((part) => part.name).filter(Boolean).join(" / "),
      items, sortOrder: node.sortOrder,
      hasArchiveLinks: isProduct && (Boolean(node.archiveLinks?.length) || archiveByProduct.has(id)),
      ...softwareRequirementCounts(items),
    };
    if (hasEntry) entries.set(key, entry);
    return { ...entry, isDomain: node.kind === "domain", children, entry: hasEntry ? entry : null };
  }

  function flatten(node) {
    if (node.kind === "product") return [node.entry];
    return [...(node.entry ? [node.entry] : []), ...node.children.flatMap(flatten)];
  }

  function partition(node, depth) {
    if (node.kind === "product") return node.entry;
    const children = depth < 2
      ? node.children.map((child) => partition(child, depth + 1))
      : node.children.flatMap(flatten);
    const rows = softwareDefectPartitionRows(children);
    return {
      ...node, kind: "partition", depth, rows,
    };
  }
  const roots = (byParent.get(null) || []).map((node) => build(node)).filter(Boolean);
  // Keep the API's top-level product domains visible as first-level sections.
  // The fixed catalog title is rendered by the view, while domain names remain
  // available for filtering, paths and the visual partition heading.
  if (!roots.length) return { rootTitle: SOFTWARE_DEFECT_PARTITION_ROOT_TITLE, rows: [], entries, items: [], count: 0 };
  const rows = softwareDefectPartitionRows(roots.map((node) => partition(node, 1)));
  const matchingItems = new Map();
  entries.forEach((entry) => entry.items.forEach((item) => matchingItems.set(softwareRequirementKey(item), item)));
  return { rootTitle: SOFTWARE_DEFECT_PARTITION_ROOT_TITLE, rows, entries, items: [...matchingItems.values()], count: matchingItems.size };
}

export function toggleSoftwareDefectListSelection(selectedIds, editableIds) {
  const next = new Set(selectedIds);
  const ids = editableIds.map(Number);
  const allSelected = ids.length > 0 && ids.every((id) => next.has(id));
  ids.forEach((id) => { if (allSelected) next.delete(id); else next.add(id); });
  return next;
}
