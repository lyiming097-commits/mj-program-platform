import assert from "node:assert/strict";
import test from "node:test";
import { customCatalogActions, catalogMaintenanceRunner } from "./custom-catalog-maintenance.js";

const trees = [{ id: 7, active: true, nodes: [
  { id: 1, kind: "domain", parentId: null, active: true },
  { id: 2, kind: "directory", parentId: 1, active: true },
  { id: 3, kind: "product", parentId: 1, active: false, effectiveActive: false },
] }];
const node = (kind, rawNodeId) => ({ kind, treeId: 7, rawNodeId });
test("历史节点及无维护权限只读，停用真实产品可以恢复", () => {
  assert.deepEqual(customCatalogActions(node("product", 3), trees), []);
  assert.deepEqual(customCatalogActions(node("product", 999), trees, true), []);
  assert.deepEqual(customCatalogActions({ ...node("product", 3), isHistorical: true }, trees, true), []);
  const actions = customCatalogActions(node("product", 3), trees, true);
  assert.ok(actions.some(item => item.label === "恢复产品"));
  assert.ok(!actions.some(item => item.id.startsWith("create-child")));
  assert.equal(actions.find(item => item.id === "move-down").disabled, true);
  assert.equal(actions.find(item => item.id === "move-up").disabled, false);
});
test("各层级维护遵循根产品域和叶子产品约束", () => {
  const ids = (kind, id) => customCatalogActions(node(kind, id), trees, true).map(item => item.id);
  assert.ok(ids("domain", 1).includes("create-sibling-domain"));
  assert.ok(!ids("domain", 1).includes("move-node"));
  assert.ok(ids("directory", 2).includes("create-child-product"));
  assert.ok(!ids("product", 3).includes("create-child-product"));
  assert.deepEqual(customCatalogActions(null, trees, true).map(item => item.id), ["create-tree"]);
});
test("维护动作必须基于新读取的真实节点和最新权限", async () => {
  let edited = false;
  const props = { active: true, canManage: true, maintenanceOnly: true, treeId: 7 };
  const current = { value: trees[0] };
  const run = catalogMaintenanceRunner({ props, tree: current, loadTree: async () => {
    current.value = { ...trees[0], nodes: [] };
    return true;
  }, handleContextAction: () => { edited = true; } });
  await assert.rejects(run({ actionId: "edit-node", nodeId: 3 }), /已变化/);
  assert.equal(edited, false);
  props.canManage = false;
  await run({ actionId: "edit-node", nodeId: 3 });
  assert.equal(edited, false);
});
