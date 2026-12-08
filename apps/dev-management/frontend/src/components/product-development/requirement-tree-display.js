import { productCommentTargetForNode } from "../../data/product-comments.js";

export function normalizeRequirementTreeSettings(value) {
  return {
    pruneAfterFilter: value?.pruneAfterFilter !== false,
    expandAfterFilter: value?.expandAfterFilter !== false,
    selectDefaultStages: value?.selectDefaultStages === true,
  };
}

// Prune only after matching content has been projected. Product metadata, order,
// historical identities and demand matching must not depend on this preference.
export function pruneRequirementSourceTree(source, { showComments = false, commentsReady = false, commentCounts = {} } = {}) {
  if (!source) return null;
  function visit(node) {
    const catalogChildren = (node.catalogChildren || []).map(visit).filter(Boolean);
    const requirementChildren = node.requirementChildren || [];
    const target = showComments ? productCommentTargetForNode(node) : null;
    const keepForComments = target && (!commentsReady || Number(commentCounts[target.key]?.count) > 0);
    if (node.kind !== "root" && !requirementChildren.length && !catalogChildren.length && !keepForComments) return null;
    return {
      ...node,
      catalogChildren,
      children: [...requirementChildren, ...catalogChildren],
      catalogChildCount: catalogChildren.length,
      productCount: (node.kind === "product" ? 1 : 0) + catalogChildren.reduce((sum, child) => sum + (child.productCount || 0), 0),
      hasChildren: Boolean(requirementChildren.length || catalogChildren.length),
    };
  }
  return visit(source);
}

export function requirementSourceCatalogIds(source, expandableOnly = false) {
  const result = [];
  function visit(node) {
    if (!node) return;
    if (node.kind !== "root" && (!expandableOnly || node.children?.length)) result.push(node.id);
    (node.catalogChildren || []).forEach(visit);
  }
  visit(source);
  return result;
}

// Remember encountered nodes per filter epoch so background refreshes never
// reopen a node the user collapsed. Newly loaded branches still expand once.
export function nextRequirementTreeExpansion(state, source, signature, enabled) {
  const epoch = JSON.stringify([signature, enabled]);
  if (state.epoch !== epoch) {
    state.epoch = epoch;
    state.seen = [];
  }
  if (!enabled || !signature || !source) return [];
  const seen = new Set(state.seen || []);
  const added = requirementSourceCatalogIds(source, true).filter((id) => !seen.has(id));
  if (added.length) state.seen = [...seen, ...added];
  return added;
}
