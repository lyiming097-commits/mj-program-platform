import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { customProductSiblings, reorderCustomNodes } from "./custom-product-node-order.js";
import { sortCustomProductNodesByApiOrder } from "./custom-product-node-sort.js";
import { buildCustomRequirementSourceTree } from "./custom-product-tree.js";
import { buildCustomSoftwareDefectSourceTree } from "./software-defect-product-tree.js";

const canvas = readFileSync(new URL("./RequirementMindMapCanvas.vue", import.meta.url), "utf8");
const softwareCanvas = readFileSync(new URL("./SoftwareDefectMindMapCanvas.vue", import.meta.url), "utf8");
const workspace = readFileSync(new URL("./CustomProductTreesWorkspace.vue", import.meta.url), "utf8");
const softwareWorkspace = readFileSync(new URL("./SoftwareDefectCustomTreesWorkspace.vue", import.meta.url), "utf8");
const api = readFileSync(new URL("../../api/dev-management.js", import.meta.url), "utf8");

const tree = {
  id: 7,
  nodes: [
    { id: 1, parentId: null, kind: "domain", name: "甲", sortOrder: 0 },
    { id: 2, parentId: null, kind: "domain", name: "乙", sortOrder: 1 },
    { id: 3, parentId: 1, kind: "directory", name: "系列A", sortOrder: 0 },
    { id: 4, parentId: 1, kind: "product", name: "产品A", sortOrder: 1 },
    { id: 5, parentId: 1, kind: "directory", name: "系列B", sortOrder: 2, active: false },
    { id: 6, parentId: 1, kind: "product", name: "产品B", sortOrder: 3 },
    { id: 7, parentId: 2, kind: "directory", name: "别的分支", sortOrder: 0 },
    { id: 8, parentId: 3, kind: "directory", name: "下级A", sortOrder: 0 },
    { id: 9, parentId: 3, kind: "directory", name: "下级B", sortOrder: 1 },
  ],
};

const tiedTree = {
  id: 5,
  nodes: [
    { id: 12, parentId: null, kind: "domain", name: "平台", sortOrder: 0 },
    { id: 37, parentId: 12, kind: "directory", name: "云监控平台", sortOrder: 0 },
    { id: 33, parentId: 12, kind: "directory", name: "录播平台", sortOrder: 0 },
    { id: 39, parentId: 12, kind: "directory", name: "授权码平台", sortOrder: 0, active: false },
    { id: 18, parentId: 12, kind: "directory", name: "融合平台", sortOrder: 0 },
    { id: 48, parentId: 18, kind: "product", name: "信息发布", sortOrder: 0 },
    { id: 30, parentId: 18, kind: "directory", name: "同名", sortOrder: 0 },
    { id: 20, parentId: 18, kind: "directory", name: "同名", sortOrder: 0 },
    { id: 44, parentId: 18, kind: "product", name: "在线巡课", sortOrder: 0 },
  ],
};

test("API order wins name and ID tie-breakers without mutating input", () => {
  const input = [
    { id: 99, name: "后项", sortOrder: "2" },
    { id: 37, name: "云监控平台", sortOrder: 0 },
    { id: 33, name: "录播平台", sortOrder: 0 },
    { id: 30, name: "同名", sortOrder: 0 },
    { id: 20, name: "同名", sortOrder: 0 },
    { id: 1, name: "首项", sortOrder: -1 },
  ];
  const original = structuredClone(input);
  assert.deepEqual(sortCustomProductNodesByApiOrder(input).map((node) => node.id), [1, 37, 33, 30, 20, 99]);
  assert.deepEqual(input, original);
});

test("equal-order Chinese siblings submit the exact server snapshot, including inactive nodes", () => {
  const change = reorderCustomNodes(tiedTree, 37, 18, "after");
  assert.deepEqual(change.expectedNodeIds, [37, 33, 39, 18]);
  assert.deepEqual(change.nodeIds, [33, 39, 18, 37]);
  assert.deepEqual(customProductSiblings(change.tree, 12).map((node) => node.id), change.nodeIds);
  const next = reorderCustomNodes(change.tree, 33, 39, "after");
  assert.deepEqual(next.expectedNodeIds, change.nodeIds);
  assert.deepEqual(next.nodeIds, [39, 33, 18, 37]);
  assert.deepEqual(tiedTree.nodes.slice(1, 5).map((node) => node.sortOrder), [0, 0, 0, 0]);

  const productChange = reorderCustomNodes(tiedTree, 44, 48, "before");
  assert.deepEqual(productChange.expectedNodeIds, [48, 30, 20, 44]);
  assert.deepEqual(productChange.nodeIds, [44, 48, 30, 20]);
});

test("desktop builders match reorder snapshots at every depth while legacy consumers keep name sorting", () => {
  for (const build of [buildCustomRequirementSourceTree, buildCustomSoftwareDefectSourceTree]) {
    const desktop = build(tiedTree, [], { preserveApiOrder: true });
    const domain = desktop.catalogChildren[0];
    assert.deepEqual(domain.catalogChildren.map((node) => node.rawNodeId), [37, 33, 39, 18]);
    const nested = domain.catalogChildren.find((node) => node.rawNodeId === 18);
    assert.deepEqual(nested.catalogChildren.map((node) => node.rawNodeId), [48, 30, 20, 44]);
    const repeated = build(tiedTree);
    assert.deepEqual(repeated.catalogChildren[0].catalogChildren.map((node) => node.rawNodeId), [33, 18, 39, 37]);
  }
});

test("domains and nested directories reorder only their complete sibling lists", () => {
  const root = reorderCustomNodes(tree, 2, 1, "before");
  assert.deepEqual(root.expectedNodeIds, [1, 2]);
  assert.deepEqual(root.nodeIds, [2, 1]);
  assert.equal(root.parentId, null);
  assert.deepEqual(customProductSiblings(root.tree, null).map((node) => node.id), [2, 1]);

  const nested = reorderCustomNodes(tree, 9, 8, "before");
  assert.equal(nested.parentId, 3);
  assert.deepEqual(customProductSiblings(nested.tree, 3).map((node) => node.id), [9, 8]);
  assert.deepEqual(customProductSiblings(nested.tree, 1).map((node) => node.id), [3, 4, 5, 6]);
  assert.deepEqual(customProductSiblings(tree, 3).map((node) => node.id), [8, 9]);
});

test("inactive directory can move past products without reordering products", () => {
  const change = reorderCustomNodes(tree, 5, 3, "before");
  assert.deepEqual(change.expectedNodeIds, [3, 4, 5, 6]);
  assert.deepEqual(change.nodeIds, [5, 3, 4, 6]);
  assert.deepEqual(customProductSiblings(change.tree, 1).map((node) => node.id), [5, 3, 4, 6]);
  assert.deepEqual(customProductSiblings(change.tree, 1).filter((node) => node.kind === "product").map((node) => node.id), [4, 6]);
  assert.equal(change.tree.nodes.find((node) => node.id === 5).active, false);
});

test("products move through all sibling slots without swapping other products", () => {
  const productChange = reorderCustomNodes(tree, 6, 4, "before");
  assert.deepEqual(productChange.expectedNodeIds, [3, 4, 5, 6]);
  assert.deepEqual(productChange.nodeIds, [3, 6, 4, 5]);
  assert.deepEqual(customProductSiblings(productChange.tree, 1).map((node) => node.id), [3, 6, 4, 5]);
  assert.deepEqual(
    customProductSiblings(productChange.tree, 1).filter((node) => node.kind !== "product").map((node) => node.id),
    [3, 5],
  );
});

test("products and directories can move before and after each other, including inactive siblings", () => {
  const original = structuredClone(tree);
  for (const [source, target, placement, expected] of [
    [6, 3, "before", [6, 3, 4, 5]],
    [4, 5, "after", [3, 5, 4, 6]],
    [3, 6, "after", [4, 5, 6, 3]],
    [5, 4, "before", [3, 5, 4, 6]],
  ]) {
    const change = reorderCustomNodes(tree, source, target, placement);
    assert.deepEqual(change.expectedNodeIds, [3, 4, 5, 6]);
    assert.deepEqual(change.nodeIds, expected);
    assert.deepEqual(change.nodeIds.filter((id) => id !== source), [3, 4, 5, 6].filter((id) => id !== source));
    assert.deepEqual(customProductSiblings(change.tree, 1).map((node) => node.id), expected);
    assert.deepEqual(change.tree.nodes.map(({ sortOrder, ...node }) => node), tree.nodes.map(({ sortOrder, ...node }) => node));
  }
  assert.deepEqual(tree, original);
});

test("one directory and one product can reorder in either direction", () => {
  const pair = { nodes: tree.nodes.filter((node) => [1, 3, 4].includes(node.id)) };
  assert.deepEqual(reorderCustomNodes(pair, 4, 3, "before").nodeIds, [4, 3]);
  assert.deepEqual(reorderCustomNodes(pair, 3, 4, "after").nodeIds, [4, 3]);
});

test("cross-parent, invalid and unchanged moves do not produce requests", () => {
  for (const [source, target, placement] of [
    [4, 7, "before"], [3, 7, "before"],
    [1, 3, "before"], [3, 3, "before"], [2, 1, "after"],
    [99, 3, "before"], [3, 99, "before"], [3, 4, "inside"],
  ]) {
    assert.equal(reorderCustomNodes(tree, source, target, placement), null);
  }
  const unsupported = { nodes: [{ id: 1, kind: "root" }, { id: 2, kind: "domain" }] };
  assert.equal(reorderCustomNodes(unsupported, 1, 2, "after"), null);
});

test("both canvases use direct node-card drag and keyboard sorting, never a separate handle", () => {
  assert.match(canvas, /:draggable="canDragNode\(data\)"/);
  assert.match(canvas, /@dragstart\.stop="startNodeDrag\(data, \$event\)"/);
  assert.match(canvas, /@dragover="dragNodeOver\(data, \$event\)"/);
  assert.match(canvas, /@drop\.stop="dropNode\(data, \$event\)"/);
  assert.match(canvas, /@click\.capture="suppressClickAfterNodeDrag"/);
  assert.match(canvas, /@keydown="handleNodeOrderKeydown\(data, \$event\)"/);
  assert.match(canvas, /class="requirement-map-node requirement-map-product"[\s\S]*:draggable="canDragNode\(data\)"/);
  assert.match(canvas, /:data-node-order-id="canReorderNode\(data\) \? Number\(data\.rawNodeId\) : undefined"/);
  assert.match(canvas, /:aria-keyshortcuts="canReorderNode\(data\) \? 'ArrowUp ArrowDown' : undefined"/);
  assert.match(canvas, /:nodes-draggable="false"/);
  assert.match(canvas, /nopan: canDragNode\(data\)/);
  assert.match(softwareCanvas, /class="requirement-map-node requirement-map-product"[\s\S]*:draggable="canDragNode\(data\)"/);
  for (const source of [canvas, softwareCanvas]) {
    assert.match(source, /return canReorderNode\(data\) \|\| canMoveSource\(data\)/);
    assert.match(source, /canDropInto\(data\)/);
  }
  assert.match(softwareCanvas, /@reorder-node|reorder-node/);
  assert.doesNotMatch(canvas, /GripVertical|drag-handle/);
});

test("editing and a full desktop catalog are required; requirement filters can retain that catalog", () => {
  for (const source of [workspace, softwareWorkspace]) {
    assert.match(source, /props\.active && props\.canManage/);
    assert.match(source, /\(props\.preserveCatalog \|\| !props\.filterSignature\) && !props\.scopeNodeId/);
    assert.match(source, /!loading\.value && !saving\.value && !orderSaving\.value/);
  }

  assert.match(workspace, /selectedTree\.value = optimisticTree/);
  assert.match(workspace, /selectedTree\.value = previousTree/);
  assert.match(workspace, /Number\(requestError\?\.status\) === 409[\s\S]*await loadTree\(previousTree\.id\)/);
  assert.match(workspace, /role="alert"[\s\S]*刷新目录/);
  assert.match(workspace, /reorderCustomNodes/);
  assert.match(workspace, /@reorder-node="reorderNode"/);
  assert.match(softwareWorkspace, /reorderCustomNodes/);
  assert.match(softwareWorkspace, /@reorder-node="reorderNode"/);
  assert.match(api, /function reorderCustomProductNodes\(treeId, values\)[\s\S]*custom-product-trees\/\$\{treeId\}\/nodes\/reorder/);
});
