import { reorderCustomProductTrees } from "../tree-order.js";
import { sortCustomProductNodesByApiOrder } from "./custom-product-node-sort.js";

export function customProductSiblings(tree, parentId) {
  return sortCustomProductNodesByApiOrder((tree?.nodes || []).filter((node) => (
    parentId == null ? node.parentId == null : Number(node.parentId) === Number(parentId)
  )));
}

const REORDERABLE_KINDS = new Set(["domain", "directory", "product"]);

function sameParent(left, right) {
  if (left == null || right == null) return left == null && right == null;
  return Number(left) === Number(right);
}

export function reorderCustomNodes(tree, sourceId, targetId, placement) {
  const source = tree?.nodes?.find((node) => Number(node.id) === Number(sourceId));
  const target = tree?.nodes?.find((node) => Number(node.id) === Number(targetId));
  if (!source || !target || Number(source.id) === Number(target.id)
    || !sameParent(source.parentId, target.parentId)
    || !REORDERABLE_KINDS.has(source.kind) || !REORDERABLE_KINDS.has(target.kind)
    || !["before", "after"].includes(placement)) return null;
  const siblings = customProductSiblings(tree, source.parentId);
  const reordered = reorderCustomProductTrees(siblings, source.id, target.id, placement);
  const expectedNodeIds = siblings.map((node) => Number(node.id));
  const nodeIds = reordered.map((node) => Number(node.id));
  if (nodeIds.every((id, index) => id === expectedNodeIds[index])) return null;
  const sortOrders = new Map(nodeIds.map((id, index) => [id, index]));
  return {
    parentId: source.parentId == null ? null : Number(source.parentId),
    movedNodeId: Number(source.id),
    nodeIds,
    expectedNodeIds,
    index: nodeIds.indexOf(Number(source.id)),
    tree: {
      ...tree,
      nodes: tree.nodes.map((node) => sortOrders.has(Number(node.id))
        ? { ...node, sortOrder: sortOrders.get(Number(node.id)) }
        : node),
    },
  };
}
