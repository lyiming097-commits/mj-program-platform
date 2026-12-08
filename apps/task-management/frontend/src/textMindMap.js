export const newId = () => crypto.randomUUID();
export const clone = (value) => JSON.parse(JSON.stringify(value));

export function nextTextMindMapTitle(maps) {
  let maximum = 0n;
  for (const map of maps) {
    if (map.deleted) continue;
    const match = /^脑图([0-9]+)$/.exec(map.title || "");
    if (match && BigInt(match[1]) > maximum) maximum = BigInt(match[1]);
  }
  return `脑图${maximum + 1n}`;
}

export function newTextDocument(text = "") {
  const id = newId();
  return { schemaVersion: 1, rootId: id, nodes: [{ id, parentId: "", text }] };
}

export function textTreeIndex(document) {
  const byId = new Map(document.nodes.map((node) => [node.id, node]));
  const children = new Map(document.nodes.map((node) => [node.id, []]));
  for (const node of document.nodes) children.get(node.parentId)?.push(node.id);
  return { byId, children };
}

export function textNodeSide(document, id, byId = textTreeIndex(document).byId) {
  let node = byId.get(id);
  while (node?.parentId && node.parentId !== document.rootId) node = byId.get(node.parentId);
  return node?.side === "left" ? "left" : "right";
}

export function selectedRoots(document, ids, { includeRoot = false } = {}) {
  const { byId, children } = textTreeIndex(document);
  const wanted = new Set(ids), result = [];
  const visit = (id) => {
    if (wanted.has(id) && (includeRoot || id !== document.rootId)) result.push(id);
    else (children.get(id) || []).forEach(visit);
  };
  if (byId.has(document.rootId)) visit(document.rootId);
  return result;
}

export function branchIds(document, ids) {
  const { children } = textTreeIndex(document), result = new Set();
  const visit = (id) => {
    if (result.has(id)) return;
    result.add(id);
    (children.get(id) || []).forEach(visit);
  };
  ids.forEach(visit);
  return result;
}

export function canvasTextTree(document, mapId) {
  const nodes = new Map(document.nodes.map((node) => [node.id, {
    id: node.id, entityId: node.id, sourceId: node.id, title: node.text, kind: "category", textDocumentNode: true,
    canManage: true, canCreateNode: true, canMoveNode: node.id !== document.rootId,
    canCreateCategory: true, canAcceptDrop: true, treeNamespaceKey: `text:${mapId}`,
    side: node.side === "left" ? "left" : "right", children: [],
  }]));
  for (const node of document.nodes) nodes.get(node.parentId)?.children.push(nodes.get(node.id));
  const root = nodes.get(document.rootId);
  if (root) Object.assign(root, { fixedRoot: true, textRoot: true, canRenameRoot: true, renameViewId: mapId });
  return root;
}

export function addTextNode(document, targetId, relation = "child") {
  const next = clone(document), target = next.nodes.find((node) => node.id === targetId);
  if (!target) throw new Error("请先选择一个节点");
  if (relation === "parent" && targetId === next.rootId) throw new Error("根节点不能新增父级");
  const node = { id: newId(), text: "", parentId: relation === "child" || targetId === next.rootId ? targetId : target.parentId };
  if (node.parentId === next.rootId && targetId !== next.rootId && target.side) node.side = target.side;
  if (relation === "parent") target.parentId = node.id;
  next.nodes.splice(next.nodes.indexOf(target) + (relation === "parent" ? 0 : 1), 0, node);
  return { document: next, id: node.id, parentId: node.parentId };
}

export function moveTextNodes(document, ids, targetId, placement = "inside", side) {
  const roots = selectedRoots(document, ids), all = branchIds(document, roots);
  const { byId } = textTreeIndex(document), target = byId.get(targetId);
  if (!roots.length || !target) throw new Error("请选择可移动的节点");
  if (all.has(targetId)) throw new Error("不能移动到自己或自己的下级");
  if (targetId === document.rootId && placement !== "inside") throw new Error("根节点不能参与同级排序");
  const parentId = placement === "inside" ? targetId : target.parentId;
  const next = clone(document), block = [];
  if (side !== undefined && !["left", "right"].includes(side)) throw new Error("分支方向无效");
  if (side || document.schemaVersion === 2) next.schemaVersion = 2;
  for (const id of roots) {
    const branch = branchIds(document, [id]);
    block.push(...next.nodes.filter((node) => branch.has(node.id)).map((node) => {
      if (node.id !== id) return node;
      const moved = { ...node, parentId };
      if (parentId === document.rootId && next.schemaVersion === 2) {
        moved.side = placement === "inside" ? side || textNodeSide(document, id, byId) : textNodeSide(document, targetId, byId);
      }
      return moved;
    }));
  }
  next.nodes = next.nodes.filter((node) => !all.has(node.id));
  const index = placement === "inside" ? next.nodes.length
    : next.nodes.findIndex((node) => node.id === targetId) + (placement === "after" ? 1 : 0);
  next.nodes.splice(index, 0, ...block);
  return { document: next, parentId, ids: roots };
}

export function copyTextBranches(document, ids) {
  const roots = selectedRoots(document, ids, { includeRoot: true });
  const rootSet = new Set(roots);
  const all = branchIds(document, roots);
  const { byId } = textTreeIndex(document);
  return { schemaVersion: document.schemaVersion, roots,
    nodes: clone(document.nodes.filter((node) => all.has(node.id))).map((node) =>
      document.schemaVersion === 2 && rootSet.has(node.id) && node.id !== document.rootId
        ? { ...node, side: textNodeSide(document, node.id, byId) } : node) };
}

export function pasteTextBranches(document, clipboard, targetId) {
  if (!document.nodes.some((node) => node.id === targetId)) throw new Error("粘贴目标不存在");
  const mapping = new Map(clipboard.nodes.map((node) => [node.id, newId()]));
  const roots = new Set(clipboard.roots);
  const nodes = clipboard.nodes.map((node) => ({ ...node, id: mapping.get(node.id),
    parentId: roots.has(node.id) ? targetId : mapping.get(node.parentId) }));
  return { document: { ...clone(document), schemaVersion: Math.max(document.schemaVersion, clipboard.schemaVersion || 1),
    nodes: [...clone(document.nodes), ...nodes] },
    ids: clipboard.roots.map((id) => mapping.get(id)), parentId: targetId };
}

export function deleteTextNodes(document, ids) {
  const all = branchIds(document, selectedRoots(document, ids));
  return { ...clone(document), nodes: clone(document.nodes.filter((node) => !all.has(node.id))) };
}

export function textDocumentDepth(document) {
  const { children } = textTreeIndex(document);
  let max = 0;
  const stack = [[document.rootId, 0]];
  while (stack.length) {
    const [id, depth] = stack.pop();
    max = Math.max(max, depth);
    stack.push(...(children.get(id) || []).map((child) => [child, depth + 1]));
  }
  return max;
}
