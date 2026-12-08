export const REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE = "archive";
export const REQUIREMENT_MIND_MAP_CUSTOM_SOURCE = "custom";
export const REQUIREMENT_DIRECTORY_VIEWS = Object.freeze([
  "product",
  "priority",
  "month",
  "stage",
  "type",
  "self-made",
]);

function positiveInteger(value) {
  const number = Number(value);
  return Number.isInteger(number) && number > 0 ? number : null;
}

export function parseRequirementMindMapNavigation(search = "") {
  const navigation = parseRequirementDirectoryNavigation(search);
  return {
    view: navigation.view,
    source: navigation.source,
    treeId: navigation.treeId,
    needsNormalization: navigation.needsNormalization,
  };
}

export function parseRequirementDirectoryNavigation(search = "") {
  const params = new URLSearchParams(search);
  const requestedView = params.get("view");
  const requestedSource = params.get("source");
  const legacy = requestedView === "custom";
  const knownView = REQUIREMENT_DIRECTORY_VIEWS.includes(requestedView) ? requestedView : "";
  const custom = legacy || requestedSource === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE;
  const treeId = custom ? positiveInteger(params.get("treeId")) : null;
  const domain = custom ? "" : String(params.get("domain") || "").trim();
  const categoryA = domain ? String(params.get("categoryA") || "").trim() : "";
  const categoryB = categoryA ? String(params.get("categoryB") || "").trim() : "";
  const levelFour = categoryB ? String(params.get("levelFour") || "").trim() : "";
  const productId = !custom && categoryB ? positiveInteger(params.get("productId")) : null;
  const nodeId = custom && treeId ? positiveInteger(params.get("nodeId")) : null;
  const invalidSource = Boolean(requestedSource)
    && ![REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, REQUIREMENT_MIND_MAP_CUSTOM_SOURCE].includes(requestedSource);
  const invalidView = Boolean(requestedView) && !legacy && !knownView;
  const hasInvalidPath = (
    (!custom && (
      (params.has("categoryA") && !domain)
      || (params.has("categoryB") && !categoryA)
      || (params.has("levelFour") && !categoryB)
      || (params.has("productId") && !productId)
      || params.has("nodeId")
      || params.has("treeId")
    ))
    || (custom && (
      !treeId
      || (params.has("nodeId") && !nodeId)
      || params.has("domain")
      || params.has("categoryA")
      || params.has("categoryB")
      || params.has("levelFour")
      || params.has("productId")
    ))
  );

  return {
    view: legacy ? "product" : knownView,
    source: custom ? REQUIREMENT_MIND_MAP_CUSTOM_SOURCE : REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE,
    treeId,
    domain,
    categoryA,
    categoryB,
    ...(levelFour ? { levelFour } : {}),
    productId,
    nodeId,
    needsNormalization: legacy || invalidSource || invalidView || hasInvalidPath,
  };
}

export function buildRequirementMindMapSearch(
  search = "",
  { source = REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, treeId = null } = {},
) {
  return buildRequirementDirectorySearch(search, {
    view: "product",
    source,
    treeId,
  });
}

export function buildRequirementDirectorySearch(
  search = "",
  {
    view = "product",
    source = REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE,
    treeId = null,
    domain = "",
    categoryA = "",
    categoryB = "",
    levelFour = "",
    productId = null,
    nodeId = null,
  } = {},
) {
  const params = new URLSearchParams(search);
  params.set("view", REQUIREMENT_DIRECTORY_VIEWS.includes(view) ? view : "product");
  params.delete("source");
  params.delete("treeId");
  params.delete("domain");
  params.delete("categoryA");
  params.delete("categoryB");
  params.delete("levelFour");
  params.delete("productId");
  params.delete("nodeId");
  if (source === REQUIREMENT_MIND_MAP_CUSTOM_SOURCE) {
    params.set("source", REQUIREMENT_MIND_MAP_CUSTOM_SOURCE);
    const normalizedTreeId = positiveInteger(treeId);
    if (normalizedTreeId) params.set("treeId", String(normalizedTreeId));
    const normalizedNodeId = normalizedTreeId ? positiveInteger(nodeId) : null;
    if (normalizedNodeId) params.set("nodeId", String(normalizedNodeId));
    return params.toString();
  }
  const normalizedDomain = String(domain || "").trim();
  const normalizedCategoryA = normalizedDomain ? String(categoryA || "").trim() : "";
  const normalizedCategoryB = normalizedCategoryA ? String(categoryB || "").trim() : "";
  const normalizedProductId = normalizedCategoryB ? positiveInteger(productId) : null;
  if (normalizedDomain) params.set("domain", normalizedDomain);
  if (normalizedCategoryA) params.set("categoryA", normalizedCategoryA);
  if (normalizedCategoryB) params.set("categoryB", normalizedCategoryB);
  if (normalizedCategoryB && levelFour) params.set("levelFour", levelFour);
  if (normalizedProductId) params.set("productId", String(normalizedProductId));
  return params.toString();
}
