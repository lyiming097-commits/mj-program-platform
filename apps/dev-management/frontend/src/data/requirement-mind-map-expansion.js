const PATH_LENGTHS = Object.freeze({
  domain: 1,
  "category-a": 2,
  "category-b": 3,
  "level-four": 4,
  product: 4,
});

function text(value) {
  return String(value ?? "").trim();
}

export function requirementMindMapBranchKey(kind, path) {
  if (!PATH_LENGTHS[kind] || path.length !== PATH_LENGTHS[kind]) return "";
  return `${kind}:${path.map((part) => encodeURIComponent(text(part))).join("/")}`;
}

export function parseRequirementMindMapBranchKey(value) {
  const key = text(value);
  const separator = key.indexOf(":");
  if (separator < 1) return null;
  const kind = key.slice(0, separator);
  const expectedLength = PATH_LENGTHS[kind];
  if (!expectedLength) return null;
  try {
    const path = key.slice(separator + 1).split("/").map(decodeURIComponent);
    if (path.length !== expectedLength || path.some((part) => !text(part))) return null;
    return { key, kind, path };
  } catch {
    return null;
  }
}

export function normalizeRequirementMindMapExpansion(values) {
  if (!Array.isArray(values)) return [];
  const normalized = new Set();
  for (const value of values) {
    const parsed = parseRequirementMindMapBranchKey(value);
    if (parsed) normalized.add(parsed.key);
    if (normalized.size >= 2000) break;
  }
  return [...normalized];
}

export function requirementMindMapArchiveScopeAncestorIds(scope = {}) {
  if (scope?.source && scope.source !== "archive") return [];
  const productDomain = text(scope?.domain);
  const categoryA = text(scope?.categoryA);
  const categoryB = text(scope?.categoryB);
  if (!productDomain || !categoryA) return [];

  const ancestors = [requirementMindMapBranchKey("domain", [productDomain])];
  if (categoryB) {
    ancestors.push(requirementMindMapBranchKey("category-a", [productDomain, categoryA]));
  }
  if (categoryB && (scope?.levelFour || Number(scope?.productId) > 0)) {
    ancestors.push(requirementMindMapBranchKey("category-b", [productDomain, categoryA, categoryB]));
  }
  if (scope?.levelFour && Number(scope?.productId) > 0) ancestors.push(requirementMindMapBranchKey("level-four", [productDomain, categoryA, categoryB, scope.levelFour]));
  return ancestors;
}

export function requirementMindMapCustomScopeAncestorIds(nodes = [], scopeNodeId = null) {
  const selectedId = Number(scopeNodeId);
  if (!Number.isInteger(selectedId) || selectedId <= 0) return [];

  const nodesById = new Map((Array.isArray(nodes) ? nodes : [])
    .map((node) => [Number(node?.id), node])
    .filter(([id]) => Number.isInteger(id) && id > 0));
  const selectedNode = nodesById.get(selectedId);
  if (!selectedNode) return [];

  const ancestors = [];
  const visited = new Set([selectedId]);
  let parentId = Number(selectedNode.parentId);
  while (Number.isInteger(parentId) && parentId > 0 && !visited.has(parentId)) {
    visited.add(parentId);
    const parent = nodesById.get(parentId);
    if (!parent) break;
    if (parent.kind !== "product") ancestors.push(`custom:${parentId}`);
    parentId = Number(parent.parentId);
  }
  return ancestors.reverse();
}

function expansionSet(values) {
  return Array.isArray(values) || values instanceof Set
    ? new Set(values)
    : new Set();
}

export function resolveRequirementMindMapExpandedIds(
  manualExpandedIds,
  automaticExpandedIds,
  collapsedAutomaticIds,
) {
  const automatic = expansionSet(automaticExpandedIds);
  const collapsed = expansionSet(collapsedAutomaticIds);
  const expanded = expansionSet(manualExpandedIds);
  automatic.forEach((nodeId) => expanded.add(nodeId));
  return [...expanded].filter((nodeId) => !(
    automatic.has(nodeId) && collapsed.has(nodeId)
  ));
}

export function toggleRequirementMindMapExpandedId(
  nodeId,
  manualExpandedIds,
  automaticExpandedIds,
  collapsedAutomaticIds,
) {
  const key = text(nodeId);
  const manual = expansionSet(manualExpandedIds);
  const automatic = expansionSet(automaticExpandedIds);
  const collapsed = expansionSet(collapsedAutomaticIds);
  if (!key) return { manualExpandedIds: manual, collapsedAutomaticIds: collapsed };

  if (automatic.has(key)) {
    if (collapsed.has(key)) collapsed.delete(key);
    else collapsed.add(key);
  } else if (manual.has(key)) {
    manual.delete(key);
  } else {
    manual.add(key);
  }
  return { manualExpandedIds: manual, collapsedAutomaticIds: collapsed };
}

export function expandedCatalogBranches(values) {
  const expanded = new Set(normalizeRequirementMindMapExpansion([...values]));
  const categoryA = new Map();
  const categoryB = new Map();

  for (const key of expanded) {
    const parsed = parseRequirementMindMapBranchKey(key);
    if (!parsed || parsed.kind === "domain" || ["product", "level-four"].includes(parsed.kind)) continue;
    const [productDomain, categoryAName, categoryBName] = parsed.path;
    const domainKey = requirementMindMapBranchKey("domain", [productDomain]);
    if (!expanded.has(domainKey)) continue;

    const categoryAKey = requirementMindMapBranchKey("category-a", [productDomain, categoryAName]);
    if (parsed.kind === "category-a") {
      categoryA.set(categoryAKey, { productDomain, categoryA: categoryAName });
      continue;
    }
    if (!expanded.has(categoryAKey)) continue;
    categoryA.set(categoryAKey, { productDomain, categoryA: categoryAName });
    categoryB.set(parsed.key, {
      productDomain,
      categoryA: categoryAName,
      categoryB: categoryBName,
    });
  }

  return { categoryA: [...categoryA.values()], categoryB: [...categoryB.values()] };
}
