import { requirementDirectoryKeys } from "./filter-counts.js";

export const REQUIREMENT_FILTER_COMMENTS = Symbol("requirement-filter-comments");

const EXCLUDED_PRODUCT_LIFECYCLES = new Set(["淘汰产品", "已淘汰", "淘汰", "停产", "下架"]);
const EXCLUDED_PRODUCT_STATUSES = new Set(["停售", "停产", "已淘汰", "淘汰", "下架", "已下架"]);

export function isCountedArchiveProduct(product) {
  if (!product || product.isHistorical === true || product.isActive === false) return false;
  const lifecycle = String(product.lifecycle || "").trim();
  const status = String(product.status || "").trim();
  return !EXCLUDED_PRODUCT_LIFECYCLES.has(lifecycle) && !EXCLUDED_PRODUCT_STATUSES.has(status);
}

export function maxRequirementResultCount(...values) {
  const counts = values
    .filter((value) => value !== null && value !== undefined && value !== "")
    .map((value) => Number(value))
    .filter((value) => Number.isFinite(value) && value >= 0);
  return counts.length ? Math.max(...counts) : null;
}

export function commentFilterRows(nodes, counts) {
  const targets = new Map();
  function visit(node, ancestors = []) {
    const keys = [...ancestors, node.key];
    if (node.isProduct) {
      const source = node.scope.source;
      const target = `${source}:${source === "custom" ? node.scope.nodeId : node.scope.productId}`;
      if (!targets.has(target)) targets.set(target, { keys: new Set(), count: counts[target]?.count || 0 });
      keys.forEach(key => targets.get(target).keys.add(key));
    }
    (node.children || []).forEach(child => visit(child, keys));
  }
  nodes.forEach(node => visit(node));
  return [...targets.values()];
}

// Count logical requirements once even when a linked record appears below
// several products. Comments are already permission-scoped, per-product sums.
export function countRequirementFilters({ items = [], comments = [], selections, directoryKey,
  content = "all", pendingStage = "待审核", stageFor = item => item.stage,
  matchesSearch = () => true, types = [], stages = [] }) {
  const unique = new Map();
  for (const item of items) {
    const id = item.filterIdentity || `${item.recordKind || (item.isLinkedArchiveRequirement ? "hardware" : "own")}:${item.id}`;
    const keys = item.filterDirectoryKeys || requirementDirectoryKeys(item);
    if (!unique.has(id)) unique.set(id, { item, keys: new Set(), weight: 1,
      kind: item.originApp === "maijie-mall" && stageFor(item) === pendingStage ? "proposal" : "requirement" });
    keys.forEach(key => unique.get(id).keys.add(key));
  }
  const rows = [...unique.values(), ...comments.map(row => ({ ...row, keys: new Set(row.keys), kind: "comment", weight: row.count }))];
  const result = { result: 0, demandResult: 0, breakdown: { proposal: 0, requirement: 0, comment: 0 }, directory: { total: 0, values: Object.create(null) },
    types: { total: 0, values: Object.create(null) }, stages: { total: 0, values: Object.create(null) },
    content: { total: 0, values: { proposal: 0, requirement: 0, comment: 0 } } };
  function matches(row, omit) {
    const item = row.item;
    return (omit === "directory" || row.keys.has(directoryKey))
      && (omit === "content" || content === "all" || row.kind === content)
      && (row.kind === "comment" || (
        (omit === "types" || !selections.types.length || selections.types.includes(item.requirementType))
        && (omit === "stages" || !selections.stages.length || selections.stages.includes(stageFor(item)))));
  }
  const add = (facet, key, count) => { facet.values[key] = (facet.values[key] || 0) + count; };
  for (const row of rows) {
    // Search applies to every facet. Resolve it once per logical record,
    // including creator/directory lookup, instead of once for each dimension.
    if (row.kind !== "comment" && !matchesSearch(row.item)) continue;
    if (matches(row)) { result.result += row.weight; result.breakdown[row.kind] += row.weight; }
    if (row.kind !== "comment" && matches(row, "content")) result.demandResult += row.weight;
    for (const dimension of ["types", "stages", "directory", "content"]) {
      if (!matches(row, dimension)) continue;
      const facet = result[dimension];
      facet.total += row.weight;
      const values = dimension === "directory" ? [...row.keys] : dimension === "content" ? [row.kind]
        : row.kind === "comment" ? dimension === "types" ? types : stages
          : [dimension === "types" ? row.item.requirementType : stageFor(row.item)];
      new Set(values).forEach(value => add(facet, value, row.weight));
    }
  }
  return result;
}
