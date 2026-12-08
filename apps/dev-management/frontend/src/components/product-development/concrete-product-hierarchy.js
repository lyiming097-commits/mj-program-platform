import {
  customProductNodeOptionLabel,
  customProductNodeStructuralLabel,
} from "./custom-product-level.js";

function text(value) {
  return String(value ?? "").trim();
}

function nodeId(value) {
  const id = Number(value);
  return Number.isInteger(id) && id > 0 ? id : null;
}

function sameParent(node, parentId) {
  return (node?.parentId == null ? null : nodeId(node.parentId)) === parentId;
}

function compareNodes(left, right) {
  return Number(left?.sortOrder || 0) - Number(right?.sortOrder || 0)
    || text(left?.name).localeCompare(text(right?.name), "zh-CN")
    || Number(left?.id || 0) - Number(right?.id || 0);
}

function nodePathText(node) {
  return (node?.path || []).map((entry) => text(entry?.name)).filter(Boolean).join(" / ");
}

function directoryLabel(index) {
  return customProductNodeStructuralLabel({
    kind: index === 0 ? "domain" : "directory",
    depth: index,
  });
}

function directoryOption(node, { historical = false, depth = null } = {}) {
  const name = text(node?.name) || "历史目录";
  const path = nodePathText(node) || name;
  const optionNode = depth == null ? node : { ...node, depth };
  const label = customProductNodeOptionLabel(optionNode, node?.path);
  return {
    value: String(nodeId(node?.id) || ""),
    label: historical ? `${label}（历史记录：${path}）` : label,
    selectedLabel: label,
    keywords: path,
    disabled: historical,
  };
}

function normalizedNodes(nodes = []) {
  return nodes
    .filter((node) => nodeId(node?.id))
    .map((node) => ({ ...node, id: nodeId(node.id) }));
}

export function customDirectoryPathIds(value = {}, nodes = []) {
  const productId = nodeId(value?.customProductId);
  const liveProduct = normalizedNodes(nodes).find((node) => (
    node.id === productId && node.kind === "product"
  ));
  const path = liveProduct?.path?.length ? liveProduct.path : value?.productPath;
  const result = [];
  (Array.isArray(path) ? path : []).forEach((entry) => {
    const id = nodeId(entry?.id);
    if (!id || id === productId || entry?.kind === "product" || result.includes(id)) return;
    result.push(id);
  });
  return result;
}

export function buildCustomProductHierarchy(
  nodes = [],
  selectedPathIds = [],
  { snapshotPath = [] } = {},
) {
  const items = normalizedNodes(nodes);
  const byId = new Map(items.map((node) => [node.id, node]));
  const snapshots = new Map(
    (Array.isArray(snapshotPath) ? snapshotPath : [])
      .map((entry) => [nodeId(entry?.id), entry])
      .filter(([id]) => id),
  );
  const requestedPath = selectedPathIds.map(nodeId).filter(Boolean);
  const acceptedPath = [];
  const levels = [];
  let parentId = null;

  for (let index = 0; index <= requestedPath.length; index += 1) {
    const children = items
      .filter((node) => (
        node.kind !== "product"
        && node.effectiveActive !== false
        && sameParent(node, parentId)
      ))
      .sort(compareNodes);
    const requestedId = requestedPath[index] || null;
    if (!requestedId) {
      if (children.length) {
        levels.push({
          index,
          parentId,
          value: "",
          label: directoryLabel(index),
          options: children.map((node) => directoryOption(node, { depth: index })),
        });
      }
      break;
    }

    const liveNode = byId.get(requestedId);
    const snapshotNode = snapshots.get(requestedId);
    const selectedNode = liveNode || snapshotNode;
    const belongsToParent = liveNode ? liveNode.kind !== "product" && sameParent(liveNode, parentId) : Boolean(snapshotNode);
    if (!selectedNode || !belongsToParent) break;

    const options = children.map((node) => directoryOption(node, { depth: index }));
    if (!children.some((node) => node.id === requestedId)) {
      options.unshift(directoryOption(selectedNode, { historical: true, depth: index }));
    }
    levels.push({
      index,
      parentId,
      value: String(requestedId),
      label: directoryLabel(index),
      options,
    });
    acceptedPath.push(requestedId);
    parentId = requestedId;
  }

  const products = items
    .filter((node) => (
      node.kind === "product"
      && node.effectiveActive !== false
      && sameParent(node, parentId)
    ))
    .sort(compareNodes);

  return {
    levels,
    pathIds: acceptedPath,
    currentParentId: parentId,
    products,
  };
}
