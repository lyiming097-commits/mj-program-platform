import assert from "node:assert/strict";
import test from "node:test";

import {
  canMoveCustomProductNodeTo,
  customProductNodeMoveTargetPath,
  customProductNodePath,
  customProductNodeSubtreeSize,
} from "./custom-product-node-move.js";

const tree = {
  id: 7,
  name: "硬件目录",
  active: true,
  nodes: [
    { id: 1, treeId: 7, parentId: null, kind: "domain", name: "来源域", active: true, effectiveActive: true, path: [] },
    { id: 2, treeId: 7, parentId: 1, kind: "directory", name: "来源目录", active: true, effectiveActive: true, path: [{ id: 1, name: "来源域" }] },
    { id: 3, treeId: 7, parentId: 2, kind: "directory", name: "下级目录", active: true, effectiveActive: true, path: [{ id: 1, name: "来源域" }, { id: 2, name: "来源目录" }] },
    { id: 4, treeId: 7, parentId: 3, kind: "product", name: "产品", active: true, effectiveActive: true, path: [{ id: 1, name: "来源域" }, { id: 2, name: "来源目录" }, { id: 3, name: "下级目录" }] },
    { id: 5, treeId: 7, parentId: null, kind: "domain", name: "目标域", active: true, effectiveActive: true, path: [] },
    { id: 6, treeId: 7, parentId: 5, kind: "directory", name: "目标目录", active: true, effectiveActive: true, path: [{ id: 5, name: "目标域" }] },
    { id: 7, treeId: 7, parentId: 5, kind: "product", name: "目标产品", active: true, effectiveActive: true, path: [{ id: 5, name: "目标域" }] },
    { id: 8, treeId: 7, parentId: null, kind: "domain", name: "停用域", active: false, effectiveActive: false, path: [] },
  ],
};

// The catalog API path includes the node itself, including top-level domains.
for (const node of tree.nodes) node.path.push({ id: node.id, name: node.name });

test("cross-parent targets include domains and directories but exclude products, self and descendants", () => {
  const source = tree.nodes.find((node) => node.id === 2);
  assert.equal(canMoveCustomProductNodeTo(tree, source, tree.nodes.find((node) => node.id === 5)), true);
  assert.equal(canMoveCustomProductNodeTo(tree, source, tree.nodes.find((node) => node.id === 6)), true);
  assert.equal(canMoveCustomProductNodeTo(tree, source, tree.nodes.find((node) => node.id === 7)), false);
  assert.equal(canMoveCustomProductNodeTo(tree, source, source), false);
  assert.equal(canMoveCustomProductNodeTo(tree, source, tree.nodes.find((node) => node.id === 3)), false);
  assert.equal(canMoveCustomProductNodeTo(tree, source, tree.nodes.find((node) => node.id === 8)), false);
});

test("move paths and subtree counts describe the resulting destination", () => {
  const source = tree.nodes.find((node) => node.id === 2);
  const target = tree.nodes.find((node) => node.id === 6);
  assert.deepEqual(customProductNodePath(tree, source), ["硬件目录", "来源域", "来源目录"]);
  assert.deepEqual(customProductNodeMoveTargetPath(tree, source, target), [
    "硬件目录", "目标域", "目标目录", "来源目录",
  ]);
  assert.equal(customProductNodeSubtreeSize(tree, source), 2);
});
