export const SOFTWARE_DEFECT_MIND_MAP_CUSTOM_SOURCE = "custom";

const VIEWS = new Set(["product", "archive", "partition", "priority", "month", "stage", "type", "self-made"]);

function positiveInteger(value) {
  const number = Number(value);
  return Number.isInteger(number) && number > 0 ? number : null;
}

export function parseSoftwareDefectDirectoryNavigation(search = "") {
  const params = new URLSearchParams(search);
  const requestedView = params.get("view");
  const view = VIEWS.has(requestedView) ? requestedView : "product";
  const treeId = positiveInteger(params.get("treeId"));
  const nodeId = treeId ? positiveInteger(params.get("nodeId")) : null;
  const archiveView = view === "archive";
  return {
    view,
    source: archiveView ? "archive" : SOFTWARE_DEFECT_MIND_MAP_CUSTOM_SOURCE,
    treeId: archiveView ? null : treeId,
    nodeId: archiveView ? null : nodeId,
    domain: "",
    categoryA: "",
    categoryB: "",
    productId: null,
    needsNormalization: archiveView
      ? params.get("source") !== "archive"
      : params.get("source") !== SOFTWARE_DEFECT_MIND_MAP_CUSTOM_SOURCE,
  };
}

export function buildSoftwareDefectDirectorySearch(search = "", values = {}) {
  const params = new URLSearchParams(search);
  const view = VIEWS.has(values.view) ? values.view : "product";
  params.set("view", view);
  params.set("source", view === "archive" ? "archive" : SOFTWARE_DEFECT_MIND_MAP_CUSTOM_SOURCE);
  ["domain", "categoryA", "categoryB", "productId"].forEach((key) => params.delete(key));
  const treeId = view === "archive" ? null : positiveInteger(values.treeId);
  const nodeId = treeId ? positiveInteger(values.nodeId) : null;
  if (treeId) params.set("treeId", String(treeId));
  else params.delete("treeId");
  if (nodeId) params.set("nodeId", String(nodeId));
  else params.delete("nodeId");
  return params.toString();
}
