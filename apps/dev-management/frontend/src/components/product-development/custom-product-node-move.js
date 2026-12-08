import { productDirectoryScopeKey } from "./requirement-product-directory-filter.js";

const MOVABLE_KINDS = new Set(["directory", "product"]);
const TARGET_KINDS = new Set(["domain", "directory"]);

function nodeMap(tree) {
  return new Map((tree?.nodes || []).map((node) => [Number(node.id), node]));
}

export function customProductNodePath(tree, node) {
  if (!node) return [];
  const byId = nodeMap(tree);
  const path = Array.isArray(node.path) && node.path.length
    ? node.path.map((entry) => byId.get(Number(entry.id)) || entry)
    : (() => {
      const result = [];
      const visited = new Set();
      let current = node;
      while (current && !visited.has(Number(current.id))) {
        visited.add(Number(current.id));
        result.unshift(current);
        current = byId.get(Number(current.parentId));
      }
      return result;
    })();
  return [String(tree?.name || "自定义产品目录"), ...path.map((entry) => String(entry.name || "未命名节点"))];
}

export function canMoveCustomProductNodeTo(tree, source, target) {
  if (!tree || tree.active === false || !source || !target) return false;
  if (!MOVABLE_KINDS.has(source.kind) || !TARGET_KINDS.has(target.kind)) return false;
  if (Number(source.treeId || tree.id) !== Number(tree.id)
      || Number(target.treeId || tree.id) !== Number(tree.id)) return false;
  if (target.active === false || target.effectiveActive === false) return false;
  if (Number(source.parentId) === Number(target.id)) return false;
  const sourceId = Number(source.id);
  if (Number(target.id) === sourceId) return false;
  const byId = nodeMap(tree);
  let ancestor = target;
  const visited = new Set();
  while (ancestor && !visited.has(Number(ancestor.id))) {
    const ancestorId = Number(ancestor.id);
    if (ancestorId === sourceId) return false;
    visited.add(ancestorId);
    ancestor = byId.get(Number(ancestor.parentId));
  }
  return true;
}

export function customProductNodeMoveTargetKeys(tree, source) {
  if (!tree || !source) return [];
  return (tree.nodes || [])
    .filter((node) => canMoveCustomProductNodeTo(tree, source, node))
    .map((node) => productDirectoryScopeKey({ source: "custom", treeId: tree.id, nodeId: node.id }));
}

export function customProductNodeMoveTargetPath(tree, source, target) {
  return [...customProductNodePath(tree, target), String(source?.name || "未命名节点")];
}

export function customProductNodeSubtreeSize(tree, node) {
  if (!tree || !node || node.kind !== "directory") return 0;
  const nodeId = Number(node.id);
  return (tree.nodes || []).filter((candidate) => (
    Number(candidate.id) !== nodeId
    && (candidate.path || []).some((entry) => Number(entry.id) === nodeId)
  )).length;
}
