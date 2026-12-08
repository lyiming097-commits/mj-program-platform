import assert from "node:assert/strict";
import test from "node:test";
import { bomDraftSnapshot, bomDraftTotals, bomQuantityError, bomTotalText, copyBomTree, indexBomTree, newBomNode, serializeBomNodes } from "./material-bom-draft.js";

test("the full BOM write keeps hidden descendants, revisions and legacy fields", () => {
  const original = [{ id: 5, materialId: 11, materialRevision: "part-11", nodeType: "component", quantity: "2", children: [
    { id: 6, materialId: 20, materialRevision: "part-20", nodeType: "material", quantity: "0.2",
      remark: "节点备注", sourceFields: { "备注1": "历史备注", "旧物料代码": "OLD", "本级数量": "0.2", "合计数量": "0.4" } },
  ] }];
  const draft = copyBomTree(original);
  const index = indexBomTree(draft);
  const initial = bomDraftSnapshot(index);
  index.get("6").node.quantity = "0.123456";
  assert.notEqual(bomDraftSnapshot(index), initial);
  assert.deepEqual(serializeBomNodes(index), [
    { clientId: "5", parentClientId: "", materialId: 11, materialRevision: "part-11", nodeType: "component",
      quantity: "2", sortOrder: 1, remark: "", sourceFields: {} },
    { clientId: "6", parentClientId: "5", materialId: 20, materialRevision: "part-20", nodeType: "material",
      quantity: "0.123456", sortOrder: 1, remark: "节点备注",
      sourceFields: { "备注1": "历史备注", "旧物料代码": "OLD", "基本数量": "0.123456" } },
  ]);
  assert.equal(original[0].children[0].quantity, "0.2");
  assert.equal(original[0].children[0].sourceFields["本级数量"], "0.2");
});

test("BOM order is serialized from the full sibling list", () => {
  const material = { id: 22, revision: "material-22", materialCategory: "原材料", remark: "物料备注" };
  const nodes = [newBomNode(material, "new-1"), newBomNode(material, "new-2")];
  const initial = bomDraftSnapshot(indexBomTree(nodes));
  nodes.reverse();
  const changed = indexBomTree(nodes);
  assert.notEqual(bomDraftSnapshot(changed), initial);
  assert.deepEqual(serializeBomNodes(changed).map(node => [node.clientId, node.sortOrder, node.materialId, node.nodeType, node.remark]), [
    ["new-2", 1, 22, "material", ""], ["new-1", 2, 22, "material", ""],
  ]);
});

test("BOM quantity validation preserves decimal strings and rejects invalid input", () => {
  for (const value of ["0.000001", "1.25", ".25", "9999999999"]) assert.equal(bomQuantityError(value), "");
  for (const value of ["", "0", "-1", "数量", "Infinity"]) assert.equal(bomQuantityError(value), "数量须大于 0");
  assert.equal(bomQuantityError("1.1111111"), "最多 6 位小数");
  assert.equal(bomQuantityError("9999999999.000001"), "数量超出上限");
});

test("draft totals include ancestors and retain significant decimal places", () => {
  const index = indexBomTree([
    { id: "a", quantity: ".000001", children: [{ id: "a1", quantity: "0.000001" }] },
    { id: "b", quantity: "9999999999", children: [{ id: "b1", quantity: "9999999999.000000" }] },
    { id: "c", quantity: "", children: [{ id: "c1", quantity: "1" }] },
  ]);
  const totals = bomDraftTotals(index, new Map([["c", "数量须大于 0"]]));
  assert.equal(bomTotalText(totals.get("a1")), "0.000000000001");
  assert.equal(bomTotalText(totals.get("b1")), "99999999980000000001");
  assert.equal(bomTotalText(totals.get("c1")), "-");
});
