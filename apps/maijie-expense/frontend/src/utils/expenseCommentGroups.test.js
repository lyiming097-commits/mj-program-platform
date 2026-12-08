import assert from "node:assert/strict";
import test from "node:test";
import { groupExpenseComments } from "./expenseCommentGroups.js";

function edit(id, author = "刘毅明", itemId = "one", extra = {}) {
  return { id, author, role: "财务初审", nodeId: "finance", submissionRound: 2,
    action: "edit_item", type: "修改费用", time: `2026-11-23T11:00:0${id}Z`, text: `修改第 ${itemId === "one" ? 1 : 3} 条费用，已恢复未阅`,
    changes: { itemId, actorId: author, actorName: author, fields: [{ field: "amount", label: "金额", before: id, after: id + 1 }] }, ...extra };
}

test("interleaved edits become one record per person, preserving each original value and latest order", () => {
  const input = [edit(1), edit(2, "谢佳文"), edit(3), edit(4, "刘毅明", "three")], before = structuredClone(input);
  const output = groupExpenseComments(input);
  assert.deepEqual(output.map(row => row.author), ["谢佳文", "刘毅明"]);
  const person = output[1];
  assert.equal(person.text, "累计修改 2 条费用");
  assert.deepEqual(person.changeEntries.map(row => row.changes.fields), [input[0], input[2], input[3]].map(row => row.changes.fields));
  assert.equal(person.time, input[3].time);
  assert.equal(person.changeEntries[2].label, "第 3 条费用");
  assert.deepEqual(input, before);
});

test("basic and expense edits share one person record, while approval and return opinions stay separate", () => {
  const basic = edit(2, "刘毅明", "one", { action: "edit_basic", type: "修改基本信息", text: "修改报销基本信息", changes: { actorId: "刘毅明", fields: [{ field: "reason", before: "旧", after: "新" }] } });
  const approve = { ...edit(3), action: "approve", type: "通过", text: "同意" };
  const returned = { ...edit(4), action: "return", type: "退回", text: "补充票据", returnTarget: { name: "部门审核" } };
  const output = groupExpenseComments([edit(1), basic, approve, returned]);
  assert.equal(output.length, 3);
  assert.equal(output[0].type, "修改报销");
  assert.equal(output[0].text, "累计修改 1 条费用及报销基础信息");
  assert.equal(output[0].changeEntries[1].label, "报销基础信息");
  assert.equal(output[1].text, "同意");
  assert.deepEqual(output[2].returnTarget, returned.returnTarget);
});

test("rounds, nodes, same-named employees and proxy identities are separate", () => {
  const first = edit(1), changes = (id) => ({ ...first.changes, actorId: id });
  const input = [first, edit(2, "刘毅明", "one", { submissionRound: 1 }),
    edit(3, "刘毅明", "one", { nodeId: "review" }), edit(4, "刘毅明", "one", { changes: changes("another-person") }),
    edit(5, "王某", "one", { changes: { ...changes("刘毅明"), actorName: "刘毅明" } })];
  assert.equal(groupExpenseComments(input).length, 5);
});

test("stable people and expense IDs survive renamed people and reordered rows", () => {
  const first = edit(1);
  first.changes = { ...first.changes, actorId: "person-1", stableId: "expense-1" };
  const last = edit(2, "刘先生", "three", { changes: { ...first.changes, actorName: "刘先生", itemId: "new-row-id" } });
  const output = groupExpenseComments([first, last]);
  assert.equal(output.length, 1);
  assert.equal(output[0].author, "刘先生");
  assert.equal(output[0].text, "累计修改 1 条费用");
});

test("legacy records without field details retain their notes and do not invent item counts", () => {
  const input = [edit(1, "刘毅明", "one", { changes: null }), edit(2, "刘毅明", "one", { changes: null }),
    edit(3, "刘毅明", "one", { changes: null, text: "旧费用调整" })];
  const output = groupExpenseComments(input);
  assert.equal(output.length, 1);
  assert.equal(output[0].text, "已修改费用明细");
  assert.deepEqual(output[0].changeEntries.map(row => row.text), input.map(row => row.text));
  assert.deepEqual(groupExpenseComments([]), []);
});
