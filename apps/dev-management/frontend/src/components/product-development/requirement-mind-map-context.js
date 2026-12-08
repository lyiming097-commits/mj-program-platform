const ACTIONS = Object.freeze({
  editTree: Object.freeze({ id: "edit-tree", label: "编辑产品目录树", kind: "edit", placement: "current" }),
  editNode: Object.freeze({ id: "edit-node", label: "编辑节点", kind: "edit", placement: "current" }),
  rootDomain: Object.freeze({ id: "create-root-domain", label: "新增产品域", kind: "domain", placement: "child" }),
  siblingDomain: Object.freeze({ id: "create-sibling-domain", label: "新建同级产品域", kind: "domain", placement: "sibling" }),
  siblingDirectory: Object.freeze({ id: "create-sibling-directory", label: "新建同级目录", kind: "directory", placement: "sibling" }),
  siblingProduct: Object.freeze({ id: "create-sibling-product", label: "新建同级产品", kind: "product", placement: "sibling" }),
  childDirectory: Object.freeze({ id: "create-child-directory", label: "新建下级目录", kind: "directory", placement: "child" }),
  childProduct: Object.freeze({ id: "create-child-product", label: "新建下级产品", kind: "product", placement: "child" }),
  requirement: Object.freeze({ id: "create-requirement", label: "新增硬件需求", kind: "requirement", placement: "current" }),
  comment: Object.freeze({ id: "add-product-comment", label: "查看留言", kind: "comment", placement: "current" }),
  moveNode: Object.freeze({ id: "move-node", label: "移动到…", kind: "move", placement: "current" }),
  deleteNode: Object.freeze({ id: "delete-node", label: "删除节点", kind: "delete", placement: "current" }),
});

const CUSTOM_NODE_EDIT_LABELS = Object.freeze({
  domain: "编辑产品域",
  directory: "编辑目录",
  product: "编辑产品",
});

const CUSTOM_NODE_DELETE_LABELS = Object.freeze({
  domain: "删除产品域",
  directory: "删除目录",
  product: "删除产品",
});

function customParentIsActive(node) {
  if (node?.kind === "domain") return true;
  const path = node?.sourceNode?.path || node?.productPath || [];
  return path.slice(0, -1).every((entry) => entry?.active !== false);
}

export function requirementMindMapContextActions(node, options = {}) {
  if (!node) {
    return [];
  }
  if (node.kind === "root") {
    if (node.productSource !== "custom" || options.canManageCatalog !== true) return [];
    return [
      ACTIONS.editTree,
      ...(options.treeActive !== false ? [ACTIONS.rootDomain] : []),
    ];
  }
  if (!["domain", "directory", "category-a", "category-b", "product"].includes(node.kind)) return [];

  const canCreateRequirement = options.canCreateRequirements === true
    && options.canAssignRequirement === true
    && node.isHistorical !== true
    && (node.productSource !== "custom" || (
      node.effectiveActive !== false && options.treeActive !== false
    ));
  const canComment = options.canComment === true && node.kind === "product";
  if (node.productSource !== "custom") {
    return [
      ...(canCreateRequirement ? [ACTIONS.requirement] : []),
      ...(canComment ? [ACTIONS.comment] : []),
    ];
  }

  const actions = options.canManageCatalog === true
    ? [{ ...ACTIONS.editNode, label: CUSTOM_NODE_EDIT_LABELS[node.kind] || ACTIONS.editNode.label }]
    : [];
  if (options.treeActive !== false && options.canManageCatalog === true) {
    if (node.kind === "domain") {
      actions.push(ACTIONS.siblingDomain);
    } else if (customParentIsActive(node)) {
      actions.push(ACTIONS.siblingDirectory, ACTIONS.siblingProduct);
    }

    if (node.effectiveActive !== false && node.kind !== "product") {
      actions.push(ACTIONS.childDirectory, ACTIONS.childProduct);
    }
  }
  if (canCreateRequirement) actions.push(ACTIONS.requirement);
  if (canComment) actions.push(ACTIONS.comment);
  if (options.canMoveNode === true && ["directory", "product"].includes(node.kind)) {
    actions.push(ACTIONS.moveNode);
  }
  if (options.canManageCatalog === true && ["domain", "directory", "product"].includes(node.kind)) {
    actions.push({
      ...ACTIONS.deleteNode,
      label: CUSTOM_NODE_DELETE_LABELS[node.kind] || ACTIONS.deleteNode.label,
    });
  }
  return actions;
}

export function resolveCustomProductContextTarget(actionId, node) {
  const action = Object.values(ACTIONS).find((candidate) => candidate.id === actionId);
  if (!action || !["domain", "directory", "product"].includes(action.kind) || node?.productSource !== "custom") return null;
  if (action.id === "create-root-domain") {
    return node.kind === "root"
      ? { kind: "domain", parentId: null, expandNodeId: "" }
      : null;
  }
  const rawNode = node.sourceNode || {};
  if (action.placement === "child") {
    const parentId = Number(rawNode.id || node.customScopeNodeId);
    if (!parentId || node.kind === "product") return null;
    return { kind: action.kind, parentId, expandNodeId: node.id };
  }
  if (action.kind === "domain") {
    return node.kind === "domain"
      ? { kind: "domain", parentId: null, expandNodeId: "" }
      : null;
  }
  const parentId = Number(rawNode.parentId);
  if (!parentId || node.kind === "domain") return null;
  return { kind: action.kind, parentId, expandNodeId: `custom:${parentId}` };
}
