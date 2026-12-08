import { customProductSiblings } from "./custom-product-node-order.js";

const labels = { tree: "产品目录树", domain: "产品域", directory: "目录", product: "产品" };
const action = (id, label, disabled = false) => ({ id, label, disabled });

// Both the list and the existing workspace use the real catalog records, never
// a historical version snapshot, to decide which mutations are available.
export function customCatalogActions(node, trees = [], canManage = false) {
  if (!canManage) return [];
  if (!node) return [action("create-tree", "新建产品目录树")];
  const tree = trees.find(item => Number(item.id) === Number(node.treeId));
  if (!tree || node.isHistorical) return [];
  const raw = node.kind === "tree" ? tree : tree.nodes?.find(item => Number(item.id) === Number(node.rawNodeId));
  if (!raw) return [];
  const kind = node.kind;
  const items = [action(kind === "tree" ? "edit-tree" : "edit-node", `编辑${labels[kind]}`)];
  if (tree.active !== false) {
    if (kind === "tree") items.push(action("create-root-domain", "新增产品域"));
    else if (kind === "domain") items.push(action("create-sibling-domain", "新建同级产品域"));
    else if ((raw.path || []).slice(0, -1).every(part => part.active !== false)) {
      items.push(action("create-sibling-directory", "新建同级目录"), action("create-sibling-product", "新建同级产品"));
    }
    if (["domain", "directory"].includes(kind) && raw.effectiveActive !== false) {
      items.push(action("create-child-directory", "新建下级目录"), action("create-child-product", "新建下级产品"));
    }
    if (["directory", "product"].includes(kind) && raw.effectiveActive !== false) items.push(action("move-node", "移动到…"));
  }
  const siblings = kind === "tree" ? trees : customProductSiblings(tree, raw.parentId);
  const index = siblings.findIndex(item => Number(item.id) === Number(raw.id));
  items.push(action("move-up", "上移", index <= 0), action("move-down", "下移", index < 0 || index === siblings.length - 1));
  items.push(action(kind === "tree" ? "toggle-tree" : "toggle-node", `${raw.active === false ? "恢复" : "停用"}${labels[kind]}`));
  items.push(action(kind === "tree" ? "delete-tree" : "delete-node", `删除${labels[kind]}`));
  return items;
}

// Presentation-independent adapter around the established hardware/software
// workspace dialogs and mutation handlers. All API writes remain in those handlers.
export function catalogMaintenanceRunner(context) {
  return async ({ actionId, nodeId, trigger } = {}) => {
    const { props, tree, loadTree } = context;
    if (!props.active || !props.canManage || !props.maintenanceOnly) return;
    if (actionId === "create-tree") { context.openTreeForm(trigger, true); return; }
    if (!await loadTree(props.treeId)) throw new Error("读取最新产品目录失败，请重试");
    if (!props.active || !props.canManage) return;
    const current = tree.value;
    const raw = current.nodes?.find(item => Number(item.id) === Number(nodeId));
    const projected = nodeId ? { kind: raw?.kind, treeId: current.id, rawNodeId: nodeId } : { kind: "tree", treeId: current.id };
    const valid = customCatalogActions(projected, context.trees?.() || [current], true)
      .find(item => item.id === actionId && !item.disabled);
    if (!valid) throw new Error("当前节点或可用操作已变化，请核对目录后重试");
    trigger?.focus?.({ preventScroll: true });
    if (actionId === "edit-tree") context.openTreeForm(trigger);
    else if (actionId === "delete-tree") context.requestRemoveTree(current);
    else if (actionId === "toggle-tree") await context.toggleTreeActive(current);
    else if (actionId === "toggle-node") await context.toggleNodeActive(raw);
    else if (actionId === "move-node") {
      await context.prepareNodeMove({ sourceId: raw.id, returnFocus: trigger });
      if (context.orderError?.()) throw new Error(context.orderError());
    } else if (["move-up", "move-down"].includes(actionId)) {
      const siblings = customProductSiblings(current, raw.parentId);
      const index = siblings.findIndex(item => Number(item.id) === Number(raw.id));
      const target = siblings[index + (actionId === "move-up" ? -1 : 1)];
      if (target) await context.reorderNode({ sourceId: raw.id, targetId: target.id, placement: actionId === "move-up" ? "before" : "after" });
      if (context.orderError?.()) throw new Error(context.orderError());
    } else {
      context.handleContextAction({ actionId, trigger, node: nodeId
        ? { kind: raw.kind, productSource: "custom", sourceNode: raw }
        : { kind: "root", productSource: "custom" } });
    }
  };
}
